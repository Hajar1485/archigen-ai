import json
from pathlib import Path

import pytest

from common.requirements_schema import Requirements
from planner import extract

EXAMPLE = Path(__file__).resolve().parents[1] / "data/examples/example_requirements.json"


def test_clean_removes_fences():
    assert extract._clean('```json\n{"a": 1}\n```') == '{"a": 1}'


def test_example_requirements_valid():
    Requirements.model_validate(json.loads(EXAMPLE.read_text(encoding="utf-8")))


def fake_llm(monkeypatch, *replies):
    """Remplace l'appel au LLM par des réponses fixes ; renvoie la liste des appels."""
    calls = []

    def chat(messages):
        calls.append(messages)
        return replies[min(len(calls), len(replies)) - 1]

    monkeypatch.setattr(extract, "_chat", chat)
    return calls


def program_json(**changes):
    data = {"target_total_area": 90,
            "rooms": [{"id": "living", "type": "living"}, {"id": "bed1", "type": "bedroom"},
                      {"id": "bed2", "type": "bedroom"}, {"id": "bath", "type": "bathroom"}],
            "relationships": []}
    return json.dumps({**data, **changes})


def test_relation_with_four_rooms_is_dropped_without_retry(monkeypatch):
    # Cas réel observé avec qwen2.5:7b : une seule relation listant 4 pièces.
    calls = fake_llm(monkeypatch, program_json(relationships=[
        {"room_ids": ["living", "bed1", "bed2", "bath"], "kind": "adjacent", "strength": "mandatory"},
        {"room_ids": ["bed1", "bed2"], "kind": "adjacent", "strength": "preferred"}]))
    req, notes = extract.extract_with_notes("maison")
    assert len(calls) == 1
    assert [tuple(r.room_ids) for r in req.relationships] == [("bed1", "bed2")]
    assert len(notes) == 1 and "exactement deux" in notes[0]


def test_unknown_room_and_unknown_kind_are_dropped(monkeypatch):
    fake_llm(monkeypatch, program_json(relationships=[
        {"room_ids": ["living", "garage"], "kind": "adjacent"},
        {"room_ids": ["living", "bed1"], "kind": "mitoyen"}]))
    req, notes = extract.extract_with_notes("maison")
    assert req.relationships == [] and len(notes) == 2


def test_inconsistent_area_bounds_are_repaired(monkeypatch):
    calls = fake_llm(monkeypatch, program_json(rooms=[
        {"id": "living", "type": "living", "target_area": 25, "min_area": 30, "max_area": 20},
        {"id": "bed1", "type": "bedroom"}]))
    req, notes = extract.extract_with_notes("maison")
    living = req.rooms[0]
    assert len(calls) == 1 and living.min_area == 25 == living.max_area
    assert len(notes) == 2


def test_unknown_orientation_is_ignored(monkeypatch):
    fake_llm(monkeypatch, program_json(rooms=[
        {"id": "living", "type": "living", "orientation_preference": "Sud"},
        {"id": "bed1", "type": "bedroom"}]))
    req, notes = extract.extract_with_notes("maison")
    assert req.rooms[0].orientation_preference is None and "Sud" in notes[0]


def test_valid_program_has_no_notes(monkeypatch):
    fake_llm(monkeypatch, program_json())
    req, notes = extract.extract_with_notes("maison")
    assert notes == [] and len(req.rooms) == 4


def test_invalid_json_still_triggers_one_retry(monkeypatch):
    calls = fake_llm(monkeypatch, "pas du json", program_json())
    req, _ = extract.extract_with_notes("maison")
    assert len(calls) == 2 and len(req.rooms) == 4
    assert "JSON invalide" in calls[1][-1]["content"]


def test_extraction_fails_after_retry(monkeypatch):
    fake_llm(monkeypatch, '{"rooms": []}')
    with pytest.raises(extract.ExtractionError):
        extract.extract_with_notes("maison")


def test_prompt_demands_pairs_and_forbids_inventing():
    assert "EXACTEMENT 2 ids" in extract.SYSTEM and "N'invente rien" in extract.SYSTEM


def test_ollama_down_raises(monkeypatch):
    monkeypatch.setattr(extract, "OLLAMA_URL", "http://127.0.0.1:1")
    with pytest.raises(extract.ExtractionError):
        extract.extract_requirements("maison de 3 chambres")