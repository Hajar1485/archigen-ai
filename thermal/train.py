"""Entraînement et évaluation des modèles thermiques (chauffage et refroidissement séparés)."""
from __future__ import annotations

import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .data import FEATURES, TARGETS, ROOT, clean_dataset, feature_domain, load_dataset

MODEL_DIR = ROOT / "models"
MODEL_PATH = MODEL_DIR / "thermal_models.joblib"
METRICS_PATH = MODEL_DIR / "metrics.json"
SEED = 42
N_FOLDS = 5


def candidates() -> dict:
    return {
        "ridge": lambda: make_pipeline(StandardScaler(), Ridge(alpha=1.0)),
        "random_forest": lambda: RandomForestRegressor(n_estimators=300, random_state=SEED, n_jobs=-1),
        "gradient_boosting": lambda: GradientBoostingRegressor(n_estimators=300, max_depth=3,
                                                                learning_rate=0.05, random_state=SEED),
    }


def _metrics(y, pred) -> dict:
    return {"mae": float(mean_absolute_error(y, pred)),
            "rmse": float(np.sqrt(mean_squared_error(y, pred))),
            "r2": float(r2_score(y, pred))}


def cross_validate(make, X, y, folds) -> dict:
    """Validation croisée : erreurs calculées pli par pli, puis moyenne et écart-type sur les plis."""
    per_fold = []
    for tr, te in folds:
        model = make().fit(X.iloc[tr], y.iloc[tr])
        per_fold.append(_metrics(y.iloc[te], model.predict(X.iloc[te])))
    out = {"folds": per_fold}
    for key in ("mae", "rmse", "r2"):
        values = np.array([f[key] for f in per_fold])
        out[key] = {"mean": float(values.mean()), "std": float(values.std(ddof=1))}
    return out


def train(csv_path=None, save: bool = True) -> dict:
    t0 = time.time()
    raw = load_dataset(csv_path)
    df, quality = clean_dataset(raw)
    X = df[FEATURES]

    # Validation croisée normale : 5 plis tirés au hasard, chaque ligne testée exactement une fois.
    folds = list(KFold(n_splits=N_FOLDS, shuffle=True, random_state=SEED).split(X))

    report: dict = {"dataset": quality, "domain": feature_domain(df), "targets": {},
                    "validation": {"method": "KFold", "n_splits": N_FOLDS, "shuffle": True, "seed": SEED,
                                   "rows": len(df)}}
    final_models, chosen = {}, {}

    for target in TARGETS:
        y = df[target]
        rows = {}
        for name, make in candidates().items():
            rows[name] = {"cv5": cross_validate(make, X, y, folds)}
        # Sélection sur la MAE moyenne des 5 plis.
        best = min(rows, key=lambda n: rows[n]["cv5"]["mae"]["mean"])
        chosen[target] = best
        final = candidates()[best]().fit(X, y)
        final_models[target] = final
        if hasattr(final, "feature_importances_"):
            imp = dict(zip(FEATURES, map(float, final.feature_importances_)))
        else:
            imp = {}
        report["targets"][target] = {"candidates": rows, "selected": best,
                                     "feature_importances": imp}

    report["train_seconds"] = round(time.time() - t0, 2)
    report["note"] = ("Données simulées (12 formes de bâtiments) : prédictions indicatives, "
                      "non certifiées. Les plis aléatoires partagent les mêmes 12 formes : l'erreur est "
                      "optimiste pour une forme jamais vue et pour une maison de plain-pied, hors du "
                      "domaine du dataset.")
    if save:
        MODEL_DIR.mkdir(exist_ok=True)
        joblib.dump({"models": final_models, "domain": report["domain"], "selected": chosen,
                     "features": FEATURES}, MODEL_PATH)
        METRICS_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    import sys
    rep = train(sys.argv[1] if len(sys.argv) > 1 else None)
    for t, d in rep["targets"].items():
        print(f"== {t} -> {d['selected']}")
        for n, r in d["candidates"].items():
            c = r["cv5"]
            print(f"  {n:18s} 5-fold MAE={c['mae']['mean']:.2f}±{c['mae']['std']:.2f} "
                  f"RMSE={c['rmse']['mean']:.2f} R2={c['r2']['mean']:.3f}")
