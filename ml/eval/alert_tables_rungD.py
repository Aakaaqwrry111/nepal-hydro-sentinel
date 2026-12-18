"""Step 5: alert-level precision/recall and reliability bins from rung D Platt-CV scores (ml/eval/oof_rung_D.parquet).
Levels as inference.risk_level: CRITICAL >= 0.75, HIGH >= 0.50, MODERATE >= 0.25.
"At or above" = an alert fires when the score reaches that level or higher (how an operator threshold works).
"Band only" = scores inside that level's band. Writes ml/eval/alert_tables_rungD.json.
Usage: python ml/eval/alert_tables_rungD.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
LEVELS = [("CRITICAL", 0.75, 1.01), ("HIGH", 0.50, 0.75), ("MODERATE", 0.25, 0.50)]
BINS = [0, 0.05, 0.10, 0.25, 0.50, 0.75, 1.000001]  # last bin includes 1.0
out = {}
for n in ("flood_nowcast", "landslide_72h"):
    o = pd.read_parquet(HERE / "oof_rung_D.parquet", columns=[n, f"{n}_cal_platt"]).dropna()
    y, s = o[n].astype(int).values, o[f"{n}_cal_platt"].values
    P = int(y.sum())
    print(f"\n### {n}  (rung D, Platt CV)  rows={len(y)}  positives={P}  base rate={y.mean():.5f}")
    print("level    | rule      | alerts (n) | true pos | precision | recall")
    rows = []
    for lvl, lo, hi in LEVELS:
        for rule, sel in (("at/above", s >= lo), ("band", (s >= lo) & (s < hi))):
            k, tp = int(sel.sum()), int(y[sel].sum())
            prec = round(tp / k, 4) if k else None
            rec = round(tp / P, 4)
            rows.append({"level": lvl, "rule": rule, "alerts": k, "tp": tp, "precision": prec, "recall": rec})
            print(f"{lvl:8s} | {rule:9s} | {k:10d} | {tp:8d} | {prec} | {rec}")
    print("reliability bin | n rows | mean predicted | observed rate")
    rel = []
    b = pd.cut(s, BINS, include_lowest=True, right=False)
    for iv, g in pd.DataFrame({"b": b, "s": s, "y": y}).groupby("b", observed=False):
        r = {"bin": f"[{iv.left:.2f}, {iv.right:.2f})", "n": int(len(g)),
             "mean_pred": None if g.empty else round(float(g.s.mean()), 4),
             "observed": None if g.empty else round(float(g.y.mean()), 4)}
        rel.append(r)
        print(f"{r['bin']:15s} | {r['n']:7d} | {r['mean_pred']} | {r['observed']}")
    out[n] = {"rows": len(y), "positives": P, "levels": rows, "reliability": rel}
(HERE / "alert_tables_rungD.json").write_text(json.dumps(out, indent=1))
