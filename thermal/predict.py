"""Prédiction chauffage / refroidissement avec garde-fous sur le domaine du dataset.

Deux sources de modèles : `uci` (dataset UCI, 12 formes) et `synthetic` (maisons de plain-pied
générées par le solveur, voir thermal/train_synthetic.py). `uci` reste la valeur par défaut.
"""
from __future__ import annotations

import threading

import joblib
import pandas as pd

from .data import FEATURES, TARGETS
from .train import MODEL_PATH, train
from .train_synthetic import SYNTH_MODEL_PATH, train_synthetic

SOURCES = ("uci", "synthetic")
LABELS = {"uci": "Données UCI (12 formes, 3,5 m ou 7 m)",
          "synthetic": "Maisons de plain-pied synthétiques (bilan ISO 13790 simplifié)"}
UNITS = {"uci": "kWh/m²·an (charge UCI, indicatif)",
         "synthetic": "kWh/m²·an (bilan simplifié, indicatif)"}
DISCLAIMERS = {"uci": "Estimation indicative issue de données simulées ; non certifiée.",
               "synthetic": "Estimation indicative issue d'un bilan thermique simplifié (climat de type Kénitra, "
                            "construction non isolée supposée) ; non certifiée."}

_lock = threading.Lock()
_bundle: dict | None = None                 # modèle UCI (nom conservé : utilisé par les tests)
_synthetic_bundle: dict | None = None


class ModelUnavailable(RuntimeError):
    pass


def check_source(source: str) -> str:
    if source not in SOURCES:
        raise ValueError(f"Source de modèle inconnue : {source!r} (attendu : {', '.join(SOURCES)})")
    return source


def model_path(source: str = "uci"):
    return SYNTH_MODEL_PATH if check_source(source) == "synthetic" else MODEL_PATH


def get_bundle(autotrain: bool = True, source: str = "uci") -> dict:
    global _bundle, _synthetic_bundle
    check_source(source)
    with _lock:
        cached = _synthetic_bundle if source == "synthetic" else _bundle
        if cached is None:
            path = model_path(source)
            if not path.exists():
                if not autotrain:
                    raise ModelUnavailable("Modèle thermique non entraîné.")
                try:
                    train_synthetic() if source == "synthetic" else train()
                except Exception as e:  # dataset absent, etc.
                    hint = " (python -m scripts.make_synthetic_dataset)" if source == "synthetic" else ""
                    raise ModelUnavailable(f"Entraînement impossible : {e}{hint}") from e
            cached = joblib.load(path)
            if source == "synthetic":
                _synthetic_bundle = cached
            else:
                _bundle = cached
        return cached


def reset_cache() -> None:
    global _bundle, _synthetic_bundle
    with _lock:
        _bundle = _synthetic_bundle = None


def domain_warnings(features: dict[str, float], domain: dict) -> list[str]:
    out = []
    for name, v in features.items():
        lo, hi = domain[name]["min"], domain[name]["max"]
        if not lo <= v <= hi:
            out.append(f"{name}={v} hors du domaine d'entraînement [{lo}, {hi}] : prédiction peu fiable.")
    return out


def predict(features: dict[str, float], source: str = "uci") -> dict:
    b = get_bundle(source=source)
    missing = [f for f in FEATURES if f not in features]
    if missing:
        raise ValueError(f"Variables manquantes : {missing}")
    X = pd.DataFrame([[features[f] for f in FEATURES]], columns=FEATURES)
    warnings = domain_warnings({f: features[f] for f in FEATURES}, b["domain"])
    result = {}
    for t in TARGETS:
        raw = float(b["models"][t].predict(X)[0])
        result[t] = round(max(raw, 0.0), 2)
        if raw < 0:
            warnings.append(f"{t} négatif ({raw:.1f}) ramené à 0 : extrapolation hors domaine.")
    return {"heating_load": result["Heating_Load"], "cooling_load": result["Cooling_Load"],
            "unit": UNITS[source],
            "source": source, "source_label": LABELS[source],
            "features": {f: features[f] for f in FEATURES},
            "models": b["selected"], "warnings": warnings,
            "disclaimer": DISCLAIMERS[source]}
