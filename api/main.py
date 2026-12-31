"""API FastAPI : thermique + intégration des modules. Lancer : uvicorn api.main:app --reload"""
from __future__ import annotations

import json
import logging
import mimetypes
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from architectural_compliance import Context, Finding, Status, evaluate
from architectural_compliance.pdf_report import ReportRequest, render_pdf
from architectural_compliance.workflow import (
    ECONOMIC_SCOPE, GenerationContext, Regulation, RegulatoryInfeasible, Selection, economic_context,
)
from common.geometry_validation import validate_geometry
from common.schema import Plan
from plan_import import import_plan as import_cubicasa
from plan_import.corrections import MAX_EDITS, CorrectionError, Corrections
from plan_import.preprocess import MAX_BYTES as MAX_IMAGE_BYTES
from plan_import.worker import WorkerError
from thermal import predict as thermal
from thermal.data import FEATURES
from thermal.features import features_from_plan
from thermal.train import METRICS_PATH

from . import modules

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_PLAN = ROOT / "data" / "example_plan.json"

log = logging.getLogger("archigen")

# Sous Windows, le registre peut déclarer .js en text/plain : le navigateur refuse alors les modules ES.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

app = FastAPI(title="ArchiGen AI", version="0.1.0",
              description="API d'intégration : thermique (UCI), génération, import de plan.")


def error(status: int, code: str, message: str, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, **extra}})


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError):
    details = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return error(422, "invalid_request", "Requête invalide.", details=details)


@app.exception_handler(modules.ModuleUnavailable)
async def _module_unavailable(_: Request, exc: modules.ModuleUnavailable):
    return error(503, "module_unavailable", str(exc),
                 fallback="Saisissez ou collez un plan JSON pour utiliser les autres fonctions.")


@app.exception_handler(modules.PlanImportError)
async def _plan_import_error(_: Request, exc: modules.PlanImportError):
    return error(422, "invalid_image", str(exc))


@app.exception_handler(thermal.ModelUnavailable)
async def _model_unavailable(_: Request, exc: thermal.ModelUnavailable):
    return error(503, "thermal_model_unavailable", str(exc),
                 fallback="Lancez : python -m thermal.train")


@app.exception_handler(Exception)
async def _unexpected(_: Request, exc: Exception):
    log.exception("Erreur inattendue")
    return error(500, "internal_error", "Erreur interne du serveur.")


# ---------- santé / état ----------

@app.get("/api/health")
def health():
    return {"status": "ok", "thermal_model_trained": thermal.MODEL_PATH.exists(),
            "modules": modules.status()}


# ---------- thermique ----------

class ThermalFeatures(BaseModel):
    Relative_Compactness: float = Field(gt=0, le=1)
    Surface_Area: float = Field(gt=0)
    Wall_Area: float = Field(gt=0)
    Roof_Area: float = Field(gt=0)
    Overall_Height: float = Field(gt=0)
    Orientation: int = Field(ge=2, le=5, description="2=N 3=E 4=S 5=O")
    Glazing_Area: float = Field(ge=0, le=1, description="Vitrage / surface au sol")
    Glazing_Area_Distribution: int = Field(ge=0, le=5, description="0 aucun, 1 uniforme, 2-5 = N/E/S/O")


@app.post("/api/thermal/predict")
def thermal_predict(f: ThermalFeatures):
    """Prédiction depuis les 8 variables UCI saisies à la main."""
    return thermal.predict(f.model_dump())


@app.post("/api/thermal/predict-plan")
def thermal_predict_plan(plan: Plan):
    """Prédiction depuis le JSON commun : les 8 variables sont calculées depuis le plan."""
    report = validate_geometry(plan)
    if report.errors:
        return geometry_error(report.errors)
    feats, details = features_from_plan(plan)
    res = thermal.predict(feats)
    res["computed_from_plan"] = details
    return res


@app.get("/api/thermal/metrics")
def thermal_metrics():
    if not METRICS_PATH.exists():
        thermal.get_bundle()  # entraîne si nécessaire
    return json.loads(METRICS_PATH.read_text(encoding="utf-8"))


@app.get("/api/thermal/domain")
def thermal_domain():
    return {"features": FEATURES, "domain": thermal.get_bundle()["domain"]}


# ---------- plans ----------

@app.get("/api/plan/example")
def plan_example():
    return json.loads(EXAMPLE_PLAN.read_text(encoding="utf-8"))


def geometry_error(messages: list[str], *, module_output: bool = False):
    return error(502 if module_output else 422,
                 "invalid_module_output" if module_output else "invalid_geometry",
                 "Géométrie du plan incohérente.",
                 details=[{"message": message} for message in messages])


@app.post("/api/plan/export/ifc")
def plan_export_ifc(plan: Plan):
    """Plan commun -> fichier IFC4 téléchargeable (murs, baies, portes, fenêtres, pièces, sols)."""
    from bim import IfcUnavailable, plan_to_ifc

    report = validate_geometry(plan)
    if report.errors:
        return geometry_error(report.errors)
    try:
        data = plan_to_ifc(plan)
    except IfcUnavailable as exc:
        return error(503, "ifc_unavailable", str(exc))
    name = "".join(c if c.isalnum() or c in "-_" else "-" for c in (plan.plan_id or "plan"))[:80] or "plan"
    return Response(data, media_type="application/x-step",
                    headers={"Content-Disposition": f'attachment; filename="{name}.ifc"'})


@app.post("/api/plan/validate")
def plan_validate(plan: Plan, completed: bool = False, normalized: bool = False):
    """Vérifie la géométrie. Le profil terminé vérifie aussi les faces et les accès."""
    report = validate_geometry(plan, completed=completed)
    if report.errors:
        return geometry_error(report.errors)
    result = {"valid": True, "rooms": len(plan.rooms), "walls": len(plan.walls),
              "openings": len(plan.openings)}
    if completed or report.warnings:
        result["warnings"] = report.warnings
    if normalized:
        result["plan"] = plan.model_dump(mode="json")
    return result


def module_result(fn, source: str, *args, **kwargs):
    started = time.perf_counter()
    try:
        payload = fn(*args, **kwargs)
        if not isinstance(payload, dict):
            return error(502, "invalid_module_output", "Le module doit renvoyer un dictionnaire de plan.")
        if payload.get("source", source) != source:
            return error(502, "invalid_module_output", f"La sortie du module exige source={source}.")
        sidecars = {"warnings", "analysis", "review"} if kwargs.get("include_analysis") else {"warnings"}
        document = {key: value for key, value in payload.items() if key not in sidecars}
        plan = Plan.model_validate({**document, "source": source})
    except ValidationError as exc:
        return error(502, "invalid_module_output", "Le module a renvoyé un plan non conforme.",
                     details=exc.errors(include_input=False, include_context=False))
    report = validate_geometry(plan)
    if report.errors:
        return geometry_error(report.errors, module_output=True)
    result = {"plan": plan.model_dump(mode="json"), "seconds": round(time.perf_counter() - started, 3)}
    # Avertissements facultatifs du producteur (contraintes non respectées, valeurs corrigées).
    warnings = payload.get("warnings")
    if isinstance(warnings, list) and warnings:
        result["warnings"] = [str(w) for w in warnings][:20]
    if kwargs.get("include_analysis") and "analysis" in payload:
        result["analysis"] = payload["analysis"]
        if "review" in payload:
            result["review"] = payload["review"]
    return result


class GenerateRequest(BaseModel):
    text: str = Field(min_length=3, max_length=4000)
    regulatory_profile: Selection | None = None
    regulatory_context: GenerationContext | None = None
    site: dict | None = None


@app.post("/api/plan/generate")
def plan_generate(req: GenerateRequest):
    """Texte -> plan 2D (module Personne 1)."""
    if req.site is not None:
        fn = modules.load("planner", entrypoint="generate_site_plan")
        try:
            return module_result(fn, "generated", req.text, req.site)
        except (ValueError, KeyError, TypeError) as exc:
            return error(422, "invalid_site", str(exc))
    if req.regulatory_profile == Selection.ECONOMIC:
        context = req.regulatory_context or GenerationContext()
        if not context.applicability_reference:
            return error(422, "regulatory_context_required",
                         "Indiquez la référence de l’acte désignant la zone d’habitat économique.",
                         regulation=Regulation(scope_limits=[ECONOMIC_SCOPE]).model_dump(mode="json"))
        fn = modules.load("planner", entrypoint="generate_regulated_plan")
        started = time.perf_counter()
        try:
            draft = fn(req.text, context)
        except RegulatoryInfeasible as exc:
            return error(422, exc.code, str(exc), alternatives=exc.alternatives,
                         regulation=exc.regulation.model_dump(mode="json"))
        result = module_result(lambda: draft.plan, "generated")
        if isinstance(result, dict):
            result["seconds"] = round(time.perf_counter() - started, 3)
            result["regulation"] = draft.regulation.model_dump(mode="json")
        return result
    fn = modules.load("planner")
    return _selected_profile(module_result(fn, "generated", req.text), req.regulatory_profile)


def _selected_profile(result, profile: Selection | None, context: Context | None = None):
    if not isinstance(result, dict) or profile is None:
        return result
    regulation = Regulation(profile=profile)
    if profile == Selection.ECONOMIC:
        context = economic_context(context)
        regulation.applicability_reference = context.applicability_reference
        regulation.principal_space_id = context.principal_space_id
        regulation.scope_limits = [ECONOMIC_SCOPE]
        # Un aperçu n'offre pas encore de géométrie canonique à contrôler.
        if "plan" in result or result.get("status") == "calibration_required":
            regulation.record(evaluate(result.get("plan", result), context))
        else:
            regulation.missing_information.append(Finding(
                rule_id="PLAN-IMPORT-PREVIEW", status=Status.NOT_VERIFIABLE,
                element_id="plan", element_kind="plan",
                explanation="L’aperçu ne contient pas encore de plan canonique exploitable.",
                recommended_correction="Terminer la calibration et traiter les diagnostics du parcours d’import.",
            ))
    result["regulation"] = regulation.model_dump(mode="json")
    return result


def _import_module_result(fn, data, length, profile, context, **kwargs):
    return _selected_profile(module_result(fn, "imported", data, length, **kwargs), profile, context)


@app.post("/api/plan/import")
async def plan_import(
    image: UploadFile = File(...),
    known_dimension_m: float | None = Form(None, gt=0, allow_inf_nan=False),
    x1: float | None = Form(None, ge=0, allow_inf_nan=False),
    y1: float | None = Form(None, ge=0, allow_inf_nan=False),
    x2: float | None = Form(None, ge=0, allow_inf_nan=False),
    y2: float | None = Form(None, ge=0, allow_inf_nan=False),
    corrections: str | None = Form(None, max_length=MAX_EDITS * 256),
    mode: Literal["auto", "bands", "cnn", "trace"] = Form("auto"),
    regulatory_profile: Selection | None = Form(None),
    regulatory_context: str | None = Form(None, max_length=100_000),
):
    """Image de plan -> JSON commun (module Personne 2)."""
    if image.content_type not in {"image/png", "image/jpeg"}:
        raise HTTPException(415, "Format non supporté : PNG ou JPEG attendu.")
    data = await image.read(MAX_IMAGE_BYTES + 1)
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image vide ou supérieure à 15 Mo.")
    try:
        context = (Context.model_validate_json(regulatory_context)
                   if regulatory_profile == Selection.ECONOMIC and regulatory_context is not None else None)
    except ValidationError as exc:
        return error(422, "invalid_regulatory_context", "Contexte réglementaire de l’import invalide.",
                     details=exc.errors(include_input=False, include_context=False))
    fn = modules.load("plan_import")
    coordinates = (x1, y1, x2, y2)
    if any(p is not None for p in coordinates) and (
        any(p is None for p in coordinates) or known_dimension_m is None
    ):
        return error(422, "incomplete_calibration", "Indiquez les deux points et la distance en mètres.")
    points = ((x1, y1), (x2, y2)) if x1 is not None else None
    if fn is not import_cubicasa:
        if corrections is not None:
            return error(422, "unsupported_correction", "Ce producteur ne prend pas en charge les corrections.")
        if points is not None:
            return error(422, "unsupported_calibration", "Ce producteur externe accepte uniquement la longueur de référence.")
        return await run_in_threadpool(_import_module_result, fn, data, known_dimension_m, regulatory_profile, context)

    from plan_import.conversion import Preview

    started = time.perf_counter()
    try:
        edits = Corrections.model_validate_json(corrections) if corrections is not None else None
    except ValidationError:
        return error(422, "invalid_correction", f"Corrections d’image invalides ({MAX_EDITS} au maximum).")
    try:
        return await run_in_threadpool(_import_module_result, fn, data, known_dimension_m, regulatory_profile, context,
                                       points=points, include_analysis=True, corrections=edits, mode=mode)
    except Preview as exc:
        result = {"status": exc.status, "analysis": exc.analysis.model_dump(mode="json"), "review": exc.review,
                  "seconds": round(time.perf_counter() - started, 3)}
        return _selected_profile(result, regulatory_profile, context)
    except CorrectionError as exc:
        return error(422, "invalid_correction", str(exc))
    except WorkerError as exc:
        status = 422 if exc.code == "invalid_image" else 503
        return error(status, exc.code, str(exc))


class EvaluateImportRequest(BaseModel):
    plan: Plan
    regulatory_profile: Selection
    regulatory_context: Context | None = None


@app.post("/api/plan/compliance")
def plan_compliance(req: EvaluateImportRequest):
    """Réévalue un plan importé et calibré à partir des preuves révisées."""
    if req.plan.source != "imported":
        return error(422, "imported_plan_required", "Utilisez un plan importé et calibré pour cette évaluation.")
    geometry = validate_geometry(req.plan)
    if geometry.errors:
        return geometry_error(geometry.errors)
    evaluated = _selected_profile({"plan": req.plan}, req.regulatory_profile, req.regulatory_context)
    return {"regulation": evaluated["regulation"]}


@app.post("/api/plan/compliance/report")
def compliance_report(req: ReportRequest):
    if req.regulation.profile == Selection.NONE:
        return error(422, "regulatory_report_required", "Choisissez un profil réglementaire avant d’exporter un rapport.")
    return Response(render_pdf(req), media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="archigen-rapport-conformite.pdf"',
        "Cache-Control": "no-store",
    })


# Doit rester en dernier pour ne pas masquer /api.
app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
