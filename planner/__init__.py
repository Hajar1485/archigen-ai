"""Module Personne 1 : texte -> Requirements (LLM local) -> solveur CP-SAT -> Plan."""
from __future__ import annotations

import logging

from api.modules import ModuleUnavailable
from common.requirements_schema import Requirements

from .builder import build_plan
from .extract import ExtractionError, extract_with_notes
from .report import layout_warnings
from .solver import Layout, PlanningError, solve

log = logging.getLogger("archigen.planner")


def plan_from_requirements(requirements: Requirements, notes: list[str] | None = None) -> dict:
    """Programme validé (ex. formulaire manuel) -> Plan JSON commun, sans LLM.

    Le dictionnaire renvoyé peut contenir une clé `warnings` (liste de textes) qui
    n'appartient pas au Plan : l'API la recopie dans sa réponse (voir docs/integration.md).
    """
    layout: Layout = solve(requirements)
    plan = build_plan(layout)
    warnings = [*(notes or []), *layout_warnings(layout, requirements, plan)]
    for warning in warnings:
        log.warning(warning)
    log.info("Solveur %s en %.2f s", layout.status, layout.seconds)
    if warnings:
        plan["warnings"] = warnings
    return plan


def generate_plan(text: str) -> dict:
    """Description en langage naturel -> Plan JSON commun (voir common/schema.py)."""
    try:
        requirements, notes = extract_with_notes(text)
    except ExtractionError as e:
        raise ModuleUnavailable(f"Extraction NLP indisponible : {e}") from e
    try:
        return plan_from_requirements(requirements, notes)
    except PlanningError as e:
        raise ModuleUnavailable(f"Génération impossible : {e}") from e


def generate_regulated_plan(text, context):
    """Point d'entrée opt-in partageant le producteur de programme existant."""
    from .regulatory import plan_economic

    try:
        requirements, notes = extract_with_notes(text, regulatory=True)
    except ExtractionError as exc:
        raise ModuleUnavailable(f"Extraction NLP indisponible : {exc}") from exc
    return plan_economic(requirements, context, notes)


def generate_site_plan(text: str, site: dict) -> dict:
    """Même extraction NLP et même solveur, contraints par le terrain dessiné."""
    from .terrain import plan_on_site

    try:
        requirements, notes = extract_with_notes(text)
    except ExtractionError as exc:
        raise ModuleUnavailable(f"Extraction NLP indisponible : {exc}") from exc
    return plan_on_site(requirements, site, notes)
