"""Génère le jeu de données synthétique de maisons de plain-pied.

    python -m scripts.make_synthetic_dataset --n 400 --seed 0
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from thermal.synthetic import generate_dataset

OUT = Path(__file__).resolve().parent.parent / "data" / "synthetic" / "houses_synthetic.csv"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    t0 = time.time()
    df = generate_dataset(args.n, args.seed, log=lambda m: print(m, flush=True))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    print(f"{len(df)} maisons -> {args.out} en {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
