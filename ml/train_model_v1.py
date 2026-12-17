"""Train both hazard models on PROXY labels and export artifacts.
Usage: python ml/train_model.py
PROXY LABELS (document this in the pitch, we have no per-dam disaster log):
  flood_nowcast : y=1 if discharge in next 6h-48h window hits >= plant p98 of daily discharge
                  AND (6h rain >= plant p97 of 6h rain OR discharge already >= p90). Hourly rows, daily discharge.
  landslide_72h : y=1 if the next 72h rain total >= plant p97 of 72h rain AND topsoil moisture >= plant p80.
Models see only PAST features (features.json). Labels look FORWARD. Split by time (last 20% = test).
"""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
try:
    from lightgbm import LGBMClassifier
    BACKEND = "lightgbm"
except OSError:  # libgomp missing (some sandboxes); same API surface for our use
    from xgboost import XGBClassifier
    BACKEND = "xgboost"
from sklearn.metrics import average_precision_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "ml/artifacts"
ART.mkdir(parents=True, exist_ok=True)
FEATS = json.loads((ROOT / "contracts/features.json").read_text())
PLANTS = {p["id"]: p for p in json.loads((ROOT / "data/plants_nepal.json").read_text())["plants"]}


def build_features(g: pd.DataFrame, p95: float) -> pd.DataFrame:
    """g: one plant, hourly, sorted by time. Must match backend feature building."""
    g = g.sort_values("time").reset_index(drop=True)
    pr = g["precip_mm"].fillna(0)
    out = pd.DataFrame({"plant_id": g["plant_id"], "time": g["time"]})
    out["precip_1h_mm"] = pr
    for h, n in [(3, "3h"), (6, "6h"), (24, "24h"), (72, "72h"), (168, "7d")]:
        out[f"precip_{n}_mm"] = pr.rolling(h, min_periods=1).sum()
    out["precip_max1h_24h_mm"] = pr.rolling(24, min_periods=1).max()
    out["soil_moisture_0_7cm"] = g["soil_moisture_0_7cm"].ffill()
    out["soil_moisture_7_28cm"] = g["soil_moisture_7_28cm"].ffill()
    q = g["discharge_m3s"].ffill()
    out["discharge_m3s"] = q
    out["discharge_change_1d_pct"] = ((q / q.shift(24).replace(0, np.nan) - 1) * 100).fillna(0).clip(-100, 500)
    out["discharge_ratio_p95"] = q / p95
    out["temp_2m_c"] = g["temp_2m_c"].ffill()
    meta = PLANTS[g["plant_id"].iloc[0]]
    for k in ("relief_1km_m", "slope_deg", "elevation_m"):
        out[k] = meta[k]
    return out


def build_labels(g: pd.DataFrame, f: pd.DataFrame) -> pd.DataFrame:
    g = g.sort_values("time").reset_index(drop=True)
    pr = g["precip_mm"].fillna(0)
    q = g["discharge_m3s"].ffill()
    fwd_q = q[::-1].rolling(48, min_periods=1).max()[::-1].shift(-1)       # max discharge next 48h
    fwd_72 = pr[::-1].rolling(72, min_periods=1).sum()[::-1].shift(-1)     # rain next 72h
    r6 = f["precip_6h_mm"]
    flood = (fwd_q >= q.quantile(0.98)) & ((r6 >= r6.quantile(0.97)) | (q >= q.quantile(0.90)))
    sm = f["soil_moisture_0_7cm"]
    slide = (fwd_72 >= fwd_72.quantile(0.97)) & (sm >= sm.quantile(0.80))
    ok = fwd_q.notna() & fwd_72.notna()
    return pd.DataFrame({"flood_nowcast": flood.astype(int), "landslide_72h": slide.astype(int), "ok": ok})


NON_MONO = {"temp_2m_c", "relief_1km_m", "slope_deg", "elevation_m"}


def mono(cols):
    """Rain, soil moisture and discharge may only push risk UP. Stops the What-If sliders going backwards
    on out-of-distribution inputs (3x monsoon rain)."""
    return [0 if c in NON_MONO else 1 for c in cols]


def main():
    df = pd.read_parquet(ROOT / "data/historical_weather.parquet")
    p95 = {pid: float(g["discharge_m3s"].quantile(0.95)) for pid, g in df.groupby("plant_id")}
    (ART / "p95_discharge.json").write_text(json.dumps(p95, indent=1))

    rows = []
    for pid, g in df.groupby("plant_id"):
        f = build_features(g, p95[pid])
        y = build_labels(g.sort_values("time").reset_index(drop=True), f)
        rows.append(pd.concat([f, y], axis=1))
    D = pd.concat(rows, ignore_index=True)
    D = D[D["ok"] & D["discharge_m3s"].notna() & D["soil_moisture_0_7cm"].notna()].drop(columns="ok")
    cut = D["time"].quantile(0.8)
    tr, te = D[D["time"] < cut], D[D["time"] >= cut]
    print("rows", len(D), "split at", cut)

    report = {}
    for name, spec in FEATS["models"].items():
        cols = spec["features"]
        pos = tr[name].mean()
        spw = min(20, (1 - pos) / max(pos, 1e-4))
        if BACKEND == "lightgbm":
            m = LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=31, min_child_samples=50,
                               subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                               scale_pos_weight=spw, verbose=-1,
                               monotone_constraints=mono(cols))
        else:
            m = XGBClassifier(n_estimators=300, learning_rate=0.05, max_depth=6, min_child_weight=5,
                              subsample=0.8, colsample_bytree=0.8, scale_pos_weight=spw,
                              tree_method="hist", n_jobs=2, monotone_constraints=tuple(mono(cols)))
        m.fit(tr[cols], tr[name])
        pt = m.predict_proba(te[cols])[:, 1]
        report[name] = {"train_pos_rate": round(float(pos), 4), "test_pos_rate": round(float(te[name].mean()), 4),
                        "auc": round(float(roc_auc_score(te[name], pt)), 3),
                        "pr_auc": round(float(average_precision_score(te[name], pt)), 3),
                        "features": cols, "backend": BACKEND}
        m.fit(D[cols], D[name])  # refit on everything for the shipped artifact
        joblib.dump(m, ART / f"{name}.joblib")
        print(name, report[name])
    (ART / "metrics.json").write_text(json.dumps(report, indent=1))
    D.tail(2000).to_parquet(ART / "sample_features.parquet")


if __name__ == "__main__":
    main()
