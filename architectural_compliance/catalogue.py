"""Chargement de la base versionnée et exposition des règles aux appelants."""

import json
from pathlib import Path

from .models import Profile


def load_catalogue() -> dict:
    """Rend une copie indépendante du catalogue, sources comprises."""
    return json.loads(Path(__file__).with_name("regulations.ma.json").read_text(encoding="utf-8"))


def rules_for(profile: Profile | str) -> list[dict]:
    """Règles candidates. Le dossier détermine leur applicabilité effective."""
    profile = Profile(profile)
    catalogue = load_catalogue()
    return [
        {**rule, "source": catalogue["sources"][rule["source"]]}
        for rule in catalogue["rules"]
        if profile in rule["profiles"]
    ]
