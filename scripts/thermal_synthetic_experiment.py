"""Compare le modèle entraîné sur UCI et des modèles entraînés sur les maisons synthétiques.

    python -m scripts.thermal_synthetic_experiment
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import KFold, cross_val_predict

from thermal.data import FEATURES, TARGETS, clean_dataset, feature_domain, load_dataset
from thermal.train import candidates

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data" / "synthetic" / "houses_synthetic.csv"
OUT = ROOT / "data" / "synthetic" / "metrics_synthetic.json"


def scores(y, pred) -> dict:
    return {"mae": round(float(mean_absolute_error(y, pred)), 2), "r2": round(float(r2_score(y, pred)), 3),
            "spearman": round(float(spearmanr(y, pred)[0]), 3)}


def main() -> None:
    syn = pd.read_csv(CSV)
    uci, _ = clean_dataset(load_dataset())
    X, report = syn[FEATURES], {"houses": len(syn)}

    dom = feature_domain(uci)
    inside = np.ones(len(syn), bool)
    for c in FEATURES:
        inside &= syn[c].between(dom[c]["min"], dom[c]["max"]).to_numpy()
    report["share_inside_uci_domain"] = round(float(inside.mean()), 3)
    report["synthetic_ranges"] = {c: [round(float(syn[c].min()), 2), round(float(syn[c].max()), 2)] for c in FEATURES}
    report["synthetic_targets"] = {t: {"mean": round(float(syn[t].mean()), 1), "min": round(float(syn[t].min()), 1),
                                       "max": round(float(syn[t].max()), 1)} for t in TARGETS}

    # 1. modèle UCI appliqué aux maisons de plain-pied
    report["uci_model_on_synthetic"] = {}
    for t in TARGETS:
        m = candidates()["gradient_boosting"]().fit(uci[FEATURES], uci[t])
        report["uci_model_on_synthetic"][t] = scores(syn[t], m.predict(X))

    # 2. modèles entraînés sur les maisons synthétiques (validation croisée à 5 plis)
    report["trained_on_synthetic_cv5"] = {}
    for t in TARGETS:
        report["trained_on_synthetic_cv5"][t] = {}
        for name, make in candidates().items():
            pred = cross_val_predict(make(), X, syn[t], cv=KFold(5, shuffle=True, random_state=42))
            report["trained_on_synthetic_cv5"][t][name] = scores(syn[t], pred)

    # 3. extrapolation : entraînement sur les petites maisons, test sur les grandes
    cut = syn["Roof_Area"].quantile(0.7)
    tr, te = syn["Roof_Area"] <= cut, syn["Roof_Area"] > cut
    report["extrapolation_big_houses"] = {"train_roof_max": round(float(cut), 1), "test_rows": int(te.sum())}
    for t in TARGETS:
        report["extrapolation_big_houses"][t] = {}
        for name, make in candidates().items():
            m = make().fit(X[tr], syn.loc[tr, t])
            report["extrapolation_big_houses"][t][name] = scores(syn.loc[te, t], m.predict(X[te]))

    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
