"""Entraîne les modèles thermiques sur les maisons de plain-pied synthétiques.

    python -m scripts.make_synthetic_dataset      # génère data/synthetic/houses_synthetic.csv
    python -m thermal.train_synthetic             # entraîne et enregistre models/thermal_synthetic.joblib

Même format de bundle et de rapport que `thermal.train` (clés `cv_by_shape`,
`test_unseen_shapes`, `test_random_split`), pour que l'API et l'interface les affichent
sans cas particulier. Ici chaque ligne est une maison différente : la validation croisée
est donc « par maison », et `test_unseen_shapes` mesure l'extrapolation aux maisons plus
grandes (30 % des plus grandes écartées de l'entraînement).
"""
from __future__ import annotations

import json
import time

import joblib
import pandas as pd
from sklearn.model_selection import KFold, cross_val_predict

from .data import FEATURES, ROOT, TARGETS, feature_domain
from .train import MODEL_DIR, SEED, _metrics, candidates

SYNTH_CSV = ROOT / "data" / "synthetic" / "houses_synthetic.csv"
SYNTH_MODEL_PATH = MODEL_DIR / "thermal_synthetic.joblib"
SYNTH_METRICS_PATH = MODEL_DIR / "metrics_synthetic.json"

NOTE = ("Maisons de plain-pied générées par le solveur d'ArchiGen ; charges calculées par un bilan "
        "thermique mensuel simplifié (ISO 13790, climat de type Kénitra, construction non isolée "
        "supposée), pas par des mesures. Un R² élevé indique que le modèle reproduit ce calcul, "
        "pas qu'il est exact : estimation indicative, non certifiée.")


def train_synthetic(csv_path=None, save: bool = True, model_path=None, metrics_path=None) -> dict:
    t0 = time.time()
    path = csv_path or SYNTH_CSV
    if not path.exists():
        raise FileNotFoundError(f"Maisons synthétiques introuvables : {path} (python -m scripts.make_synthetic_dataset)")
    df = pd.read_csv(path).dropna(subset=FEATURES + TARGETS).drop_duplicates(subset=FEATURES).reset_index(drop=True)
    if len(df) < 50:
        raise ValueError(f"Trop peu de maisons synthétiques ({len(df)}).")
    X = df[FEATURES]

    kfold = KFold(n_splits=5, shuffle=True, random_state=SEED)
    rand_tr, rand_te = next(KFold(n_splits=4, shuffle=True, random_state=SEED).split(X))
    cut = df["Roof_Area"].quantile(0.7)
    small, big = (df["Roof_Area"] <= cut).to_numpy(), (df["Roof_Area"] > cut).to_numpy()

    report: dict = {"source": "synthetic", "dataset": {"rows_in": len(df), "duplicates": 0, "missing_values": 0,
                                                       "rows_out": len(df)},
                    "domain": feature_domain(df), "targets": {},
                    "split": {"train_rows": int(small.sum()), "test_rows": int(big.sum()),
                              "test_shapes": int(big.sum())}}
    models, chosen = {}, {}
    for target in TARGETS:
        y = df[target]
        rows = {}
        for name, make in candidates().items():
            cv_pred = cross_val_predict(make(), X, y, cv=kfold)
            extra = make().fit(X[small], y[small])
            rand = make().fit(X.iloc[rand_tr], y.iloc[rand_tr])
            rows[name] = {"cv_by_shape": _metrics(y, cv_pred),
                          "test_unseen_shapes": _metrics(y[big], extra.predict(X[big])),
                          "test_random_split": _metrics(y.iloc[rand_te], rand.predict(X.iloc[rand_te]))}
        best = min(rows, key=lambda n: rows[n]["cv_by_shape"]["mae"])
        chosen[target] = best
        final = candidates()[best]().fit(X, y)
        models[target] = final
        imp = dict(zip(FEATURES, map(float, final.feature_importances_))) if hasattr(final, "feature_importances_") else {}
        report["targets"][target] = {"candidates": rows, "selected": best, "feature_importances": imp}
    report["train_seconds"] = round(time.time() - t0, 2)
    report["note"] = NOTE
    if save:
        mp, xp = model_path or SYNTH_MODEL_PATH, metrics_path or SYNTH_METRICS_PATH
        mp.parent.mkdir(exist_ok=True)
        joblib.dump({"models": models, "domain": report["domain"], "selected": chosen,
                     "features": FEATURES, "source": "synthetic"}, mp)
        xp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = train_synthetic()
    for t, d in rep["targets"].items():
        print(f"== {t} -> {d['selected']}")
        for n, r in d["candidates"].items():
            print(f"  {n:18s} CV MAE={r['cv_by_shape']['mae']:.2f} R2={r['cv_by_shape']['r2']:.3f} | "
                  f"grandes maisons MAE={r['test_unseen_shapes']['mae']:.2f} R2={r['test_unseen_shapes']['r2']:.3f}")
