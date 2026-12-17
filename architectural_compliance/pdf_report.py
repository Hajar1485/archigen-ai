"""Export en français des résultats de conformité d'un projet."""

from collections import Counter
from io import BytesIO
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from xml.sax.saxutils import escape, quoteattr

from pydantic import Field
import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table

from common.schema import ContractModel, Plan

from .models import Reference, Status
from .workflow import Regulation, Selection


class ReportRequest(ContractModel):
    regulation: Regulation
    source: Literal["generated", "imported"]
    description: str = Field(default="", max_length=4000)
    plan: Plan | None = None
    outcome: str | None = Field(default=None, max_length=1000)
    alternatives: list[str] = Field(default_factory=list)


STATUSES = {
    Status.COMPLIANT: ("Conforme", "#14633D", "#EAF5EE"),
    Status.NON_COMPLIANT: ("Non conforme", "#A12721", "#FCEDEB"),
    Status.NOT_VERIFIABLE: ("Non vérifiable", "#805300", "#FEF5DB"),
    Status.NOT_APPLICABLE: ("Non applicable", "#485467", "#EEF0F4"),
}
INK = "#172437"
MUTED = "#45566D"
ACCENT = "#174A99"
DISCLAIMER = (
    "Ce rapport porte sur les contrôles disponibles pour le projet. "
    "Il ne constitue ni une approbation architecturale officielle ni une autorisation de construire."
)
FIELD_LABELS = {
    "target_area": "Surface visée", "min_area": "Surface minimale", "max_area": "Surface maximale",
    "min_width": "Largeur minimale", "min_depth": "Profondeur minimale", "ceiling_height": "Hauteur libre",
    "relationships.kind": "Relation entre les pièces", "width": "largeur", "height": "hauteur", "sill": "allège",
}
ROOM_NAMES = {"living": "Séjour", "bedroom": "Chambre", "bathroom": "Salle d’eau",
              "kitchen": "Cuisine", "wc": "WC", "toilet": "WC", "corridor": "Dégagement"}
FONT = "ReportSans"
FONTS = Path(reportlab.__file__).with_name("fonts")
pdfmetrics.registerFont(TTFont(FONT, str(FONTS / "Vera.ttf")))
pdfmetrics.registerFont(TTFont(FONT + "-Bold", str(FONTS / "VeraBd.ttf")))
pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=FONT + "-Bold")


def _text(value) -> str:
    return escape(str(value).replace("\r", "").replace("\n", " "))


def _number(value, unit="") -> str:
    if value is None:
        return "Non renseigné"
    return f"{value:.6g}".replace(".", ",") + (f" {unit}" if unit else "")


def _adjusted(value, field: str) -> str:
    if isinstance(value, dict):
        if field == "relationships.kind":
            kind = {"adjacent": "Adjacence", "open_space": "Ouverture directe"}.get(value.get("kind"), "")
            return kind + " (" + ", ".join(value.get("room_ids", [])) + ")"
        return ", ".join(f"{FIELD_LABELS.get(key, key)} {_number(val, 'm')}" for key, val in value.items()
                         if key in {"width", "height", "sill"} and isinstance(val, (float, int)))
    unit = "m²" if field.endswith("_area") else "m" if field in {"min_width", "min_depth", "ceiling_height"} else ""
    return _number(value, unit) if isinstance(value, (float, int)) or value is None else str(value)


def _reference(ref: Reference | None) -> str:
    if not ref:
        return ""
    label = _text(f"{ref.title}, {ref.article}")
    try:
        url = urlsplit(ref.url)
    except ValueError:
        return label
    if url.scheme in {"https", "http"} and url.netloc:
        return f'<link href={quoteattr(ref.url)} color="{ACCENT}">{label}</link>'
    return label


def _labels(plan: Plan | None) -> dict:
    if not plan:
        return {}
    names = {("space", room.id): room.name or ROOM_NAMES.get(room.type, room.id) for room in plan.rooms}
    if plan.import_metadata:
        names.update({("space", space.id): space.name or f"Espace {i}"
                      for i, space in enumerate(plan.import_metadata.spaces, 1)})
    return names


def _element_name(names: dict, kind: str, identifier: str) -> str:
    name = names.get((kind, identifier))
    if name and name != identifier:
        return f"{name} ({identifier})"
    return {"plan": "Projet", "dwelling": "Logement", "site": "Parcelle"}.get(kind, identifier)


def render_pdf(request: ReportRequest) -> bytes:
    """Met en page le rapport exporté par l'interface, sans modifier le Plan."""
    report = request.regulation
    names = _labels(request.plan)
    stream = BytesIO()
    document = SimpleDocTemplate(stream, pagesize=A4, leftMargin=43, rightMargin=43, topMargin=53,
                                 bottomMargin=45, title="Rapport de conformité - ArchiGen AI")
    styles = {
        "title": ParagraphStyle("ReportTitle", fontName=FONT + "-Bold", fontSize=26, leading=30,
                                spaceAfter=12, textColor=colors.HexColor(INK)),
        "section": ParagraphStyle("ReportSection", fontName=FONT + "-Bold", fontSize=15, leading=19,
                                  spaceBefore=14, spaceAfter=7, keepWithNext=True, textColor=colors.HexColor(INK)),
        "body": ParagraphStyle("ReportBody", fontName=FONT, fontSize=10, leading=13, spaceAfter=4,
                               textColor=colors.HexColor(INK)),
        "small": ParagraphStyle("ReportSmall", fontName=FONT, fontSize=9, leading=11.5, spaceAfter=3,
                                textColor=colors.HexColor(MUTED)),
        "card": ParagraphStyle("ReportCard", fontName=FONT + "-Bold", fontSize=10, leading=13,
                               alignment=TA_LEFT, spaceAfter=3, textColor=colors.HexColor(INK)),
    }

    def p(markup, style="body"):
        return Paragraph(markup, styles[style])

    def frame(canvas, doc):
        width, height = A4
        canvas.setFillColor(colors.HexColor(ACCENT))
        canvas.rect(43, height - 39, 20, 3, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.setFont(FONT, 9)
        canvas.drawString(70, height - 40, "ARCHIGEN AI")
        canvas.setStrokeColor(colors.HexColor("#DDE4EE"))
        canvas.line(43, 38, width - 43, 38)
        canvas.drawString(43, 24, "Rapport de conformité du projet")
        canvas.drawRightString(width - 43, 24, f"Page {doc.page}")

    profile = "Habitat économique - Maroc" if report.profile == Selection.ECONOMIC else "Sans adaptation réglementaire"
    source = "Plan généré" if request.source == "generated" else "Plan importé"
    flow = [p("Rapport de conformité", "title"),
            p(f"<b>{_text(profile)}</b> · Catalogue {_text(report.catalogue_version)} · {_text(source)}"),
            p(DISCLAIMER, "small")]
    flow.append(p("Projet", "section"))
    if request.plan:
        plan_id = request.plan.plan_id or source
        room_count = len(request.plan.import_metadata.spaces) if request.plan.import_metadata else 0
        flow.append(p(f"{_text(plan_id)} · {room_count or len(request.plan.rooms)} espaces"))
    if request.description:
        flow.append(p(_text(request.description)))
    if report.applicability_reference:
        flow.append(p(f"<b>Désignation de zone</b> {_text(report.applicability_reference)}"))
    if report.envelope:
        env = report.envelope
        flow.append(p(f"<b>Emprise proposée</b> {_number(env.get('width'), 'm')} × "
                      f"{_number(env.get('depth'), 'm')} · {_number(env.get('gross_area'), 'm²')}"))
    if request.outcome:
        flow.extend([p("Suite de la demande", "section"), p(_text(request.outcome))])
        flow.extend(p("• " + _text(item)) for item in request.alternatives)

    findings = report.compliance.findings if report.compliance else report.missing_information
    counts = Counter(item.status for item in findings)
    flow.append(p("Synthèse des contrôles", "section"))
    cells = [p(f'<font color="{color}" size="15"><b>{counts[status]}</b></font><br/>{label}', "small")
             for status, (label, color, _) in STATUSES.items()]
    table = Table([cells], colWidths=[document.width / 4] * 4, style=[
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        *(("BACKGROUND", (i, 0), (i, 0), colors.HexColor(bg))
          for i, (_, _, bg) in enumerate(STATUSES.values())),
    ])
    flow.append(table)
    if not findings:
        flow.extend([Spacer(1, 5), p("Aucun contrôle spatial disponible pour cette demande.", "small")])
    if report.automatic_adjustments:
        flow.append(p("Corrections automatiques", "section"))
        for item in report.automatic_adjustments:
            element = _element_name(names, "plan" if item.field == "ceiling_height" else "space", item.element_id)
            label = FIELD_LABELS.get(item.field, "Dimension de baie" if item.field.startswith("openings.") else item.field)
            before = _text(_adjusted(item.original_value, item.field))
            after = _text(_adjusted(item.corrected_value, item.field))
            flow.append(KeepTogether([
                p(f"{_text(element)} · {_text(label)}", "card"),
                p(f"<b>Avant</b> {before} · <b>Après</b> {after}"),
                p(_text(item.explanation)),
                p(f"{_text(item.rule_id)} · {_reference(item.reference)}", "small"), Spacer(1, 4),
            ]))

    titles = {
        Status.NON_COMPLIANT: "Écarts et corrections recommandées",
        Status.NOT_VERIFIABLE: "Informations manquantes et vérifications à poursuivre",
        Status.COMPLIANT: "Contrôles conformes",
    }
    for status, title in titles.items():
        selected = [finding for finding in findings if finding.status == status]
        if not selected:
            continue
        flow.append(p(title, "section"))
        for finding in selected:
            label = _element_name(names, finding.element_kind, finding.element_id)
            comparator = {"min": "≥ ", "max": "≤ "}.get(finding.comparison, "") if finding.required_value is not None else ""
            items = [p(f"{_text(label)} · {_text(finding.rule_id)}", "card"), p(_text(finding.explanation))]
            if finding.measured_value is not None or finding.required_value is not None or finding.unit:
                actual = _text(_number(finding.measured_value, finding.unit or ""))
                required = _text(comparator + _number(finding.required_value, finding.unit or ""))
                items.append(p(f"<b>Mesuré</b> {actual} · <b>Exigé</b> {required}", "small"))
            if status != Status.COMPLIANT:
                items.append(p(_text(finding.recommended_correction)))
            if finding.reference:
                items.append(p(_reference(finding.reference), "small"))
            flow.append(KeepTogether([*items, Spacer(1, 3)]))
    if report.scope_limits:
        flow.append(p("Limites de la vérification", "section"))
        flow.extend(p("• " + _text(item)) for item in report.scope_limits)
    document.build(flow, onFirstPage=frame, onLaterPages=frame)
    return stream.getvalue()
