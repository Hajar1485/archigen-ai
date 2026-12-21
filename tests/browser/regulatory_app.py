"""Serveur de test Phase 3 avec le solveur et la reconstruction d'origine."""

from pathlib import Path

import planner
from api.main import app
from common.requirements_schema import Requirements
from plan_import import worker
from tests.test_plan_import import analysis
from tests.test_regulatory_workflows import request_program


def structured_program(text, *, regulatory=False):
    if not regulatory:
        example = Path(__file__).resolve().parents[2] / "data/examples/example_requirements.json"
        return Requirements.model_validate_json(example.read_bytes()), []
    program = request_program().model_dump()
    program["ceiling_height"] = 2.4
    program["rooms"][1].update(target_area=6, min_width=1.8)
    program["rooms"][2].update(target_area=3, min_depth=1.4)
    if "impossible" in text:
        program.update(max_building_width=4, max_building_depth=4)
    return Requirements.model_validate(program), []


planner.extract_with_notes = structured_program
worker.ask = lambda data: analysis.__wrapped__()
