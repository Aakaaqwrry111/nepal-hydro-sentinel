"""Parity test: live code path vs offline training row, for 3 historical timestamps.
Usage: cd ml && python eval/test_live_parity.py   (run retrain_flood_rungD.py first; it saves the offline rows)

Live path, fed from stored data instead of the network:
  weather window = what fetch_live gets with past_days=14: from (T's UTC day - 14 d) 00:00 up to T
  GloFAS daily  = what fetch_live gets with past_days=21: from (T's UTC day - 21 d), UNLAGGED
  -> fetch_data.assemble_live (applies the one-day lag) -> live.prepare_live_frame -> train_model.build_features
     with artifacts/p95_discharge.json -> last row
Offline row = the exact feature row the deployed flood model was trained on (eval/parity_offline_rows.parquet).
Stored data has precip_reg_mm, not the neighbours' sum, so reg_sum is rebuilt as precip_reg_mm * 5 - precip_mm
(4 neighbours + own cell, as _assemble averages). Training rows are float32, live rows float64, so a feature passes
when live rounds to the same float32 or lies within 4 float32 ulps of it.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from fetch_data import NEIGH, assemble_live  # noqa: E402
from live import prepare_live_frame  # noqa: E402
from train_model import ART, FEATS, ROOT, build_features  # noqa: E402

PAST_DAYS = 14


def live_row(hist, pid, T, p95):
    g = hist[hist.plant_id == pid].sort_values("time")
    start = T.floor("D") - pd.Timedelta(days=PAST_DAYS)
    w = g[(g.time >= start) & (g.time <= T + pd.Timedelta(days=2))]
    wf = w[["time", "precip_mm", "soil_moisture_0_7cm", "soil_moisture_7_28cm", "temp_2m_c"]].reset_index(drop=True)
    n = len(NEIGH)
    reg_sum = pd.Series((w["precip_reg_mm"] * (n + 1) - w["precip_mm"].fillna(0)).values, index=w["time"].values)
    qd = g[(g.time >= T.floor("D") - pd.Timedelta(days=PAST_DAYS + 7)) & (g.time < T.floor("D") + pd.Timedelta(days=2))]
    qd = qd.assign(day=qd.time.dt.floor("D")).groupby("day", as_index=False)["discharge_m3s"].first()  # unlagged daily
    df = prepare_live_frame(assemble_live(pid, wf, reg_sum, n, qd, T))
    f = build_features(df, p95).set_index("time")
    assert f.index[-1] == T, (f.index[-1], T)
    return f.iloc[-1]


def main():
    off = pd.read_parquet(HERE / "parity_offline_rows.parquet")
    p95 = json.loads((ART / "p95_discharge.json").read_text())
    hist = pd.read_parquet(ROOT / "data/historical_weather.parquet")
    models = {n: s["features"] for n, s in FEATS["models"].items()}
    keys = sorted({c for s in models.values() for c in s})
    fails = []
    for _, o in off.iterrows():
        pid, T = o["plant_id"], pd.Timestamp(o["time"])
        lv = live_row(hist, pid, T, p95[pid])
        print(f"\n== {pid} @ {T} UTC")
        print(f"{'feature':26s} {'model':9s} {'offline':>14s} {'live':>14s} {'abs diff':>11s}  result")
        for k in keys:
            a, b = float(o[k]), float(lv[k])
            # training rows are stored float32 (train_model casts after building), so compare at float32 precision:
            # equal if live rounds to the same float32, or differs by <= 4 float32 ulps (float64 summation order)
            ok = bool(np.float32(a) == np.float32(b) or abs(a - b) <= 4 * float(np.spacing(np.float32(abs(a)))))
            used = "+".join(n.split("_")[0] for n, c in models.items() if k in c)
            print(f"{k:26s} {used:9s} {a:14.6f} {b:14.6f} {abs(a - b):11.3g}  {'PASS' if ok else 'FAIL'}")
            if not ok:
                fails.append((pid, str(T), k, used, a, b))
    print("\nSUMMARY")
    for m, cols in models.items():
        bad = [f for f in fails if f[2] in cols]
        print(f"  {m}: {len(cols)} features x {len(off)} timestamps -> {'ALL PASS' if not bad else f'{len(bad)} FAIL'}")
    for f in fails:
        print("  FAIL", f)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
