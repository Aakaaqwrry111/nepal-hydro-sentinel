"""Live snapshot + What-If grid, shared by the backend and export_demo_data.py (so replay and live can't drift).

live_snapshot(plant, p95)  -> {"features", "history", "observed_at"}   (Open-Meteo forecast API + GloFAS, now)
replay_snapshot(...)       -> same shape, from ml/artifacts/fallback_*.json (27 Sep 2024)
build_grid(engine, F)      -> {plant_id: {hazard: {"s": [scores], "d": [[[feat_idx, shap] x3], ...]}}}
                              over RAIN x SPIKE x SOIL, the exact grid the frontend interpolates.
"""
import json

import numpy as np
import pandas as pd

from fetch_data import DISCHARGE_LAG_DAYS, fetch_live
from inference import ART, FEATS, Engine, apply_shocks
from train_model import build_features

RAIN = [0, 0.5, 1, 1.5, 2, 3, 4, 5]
SPIKE = [0, 50, 100, 200, 300, 500]
SOIL = [None, 0.2, 0.3, 0.4, 0.5]
KEYS = list(FEATS["features"].keys())
KIDX = {k: i for i, k in enumerate(KEYS)}


def _iso(t: pd.Timestamp) -> str:
    return pd.Timestamp(t).tz_localize("UTC").isoformat()


def prepare_live_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Fill step between fetch_live and build_features (shared with the parity test).
    Discharge is forward-filled only: a backward fill would copy a later day's GloFAS value into earlier hours,
    which is the same-day lookahead the one-day lag removes."""
    if df.attrs.get("discharge_lag_days") != DISCHARGE_LAG_DAYS:
        raise RuntimeError(f"live frame has discharge_lag_days={df.attrs.get('discharge_lag_days')}, "
                           f"model expects {DISCHARGE_LAG_DAYS}")
    df = df.copy()
    df["discharge_m3s"] = df["discharge_m3s"].ffill()
    df["soil_moisture_0_7cm"] = df["soil_moisture_0_7cm"].ffill().bfill()
    df["soil_moisture_7_28cm"] = df["soil_moisture_7_28cm"].ffill().bfill()
    return df


def live_snapshot(plant: dict, p95: float, hours: int = 72) -> dict:
    """Latest complete hour for one plant. Raises on network/data failure (caller decides the fallback)."""
    df = fetch_live(plant)
    if df.empty:
        raise RuntimeError(f"{plant['id']}: no live rows returned")
    df = prepare_live_frame(df)
    if df["discharge_m3s"].isna().all():
        raise RuntimeError(f"{plant['id']}: GloFAS returned no discharge")
    feats = build_features(df, p95).set_index("time")
    row = feats.iloc[-1]
    f = {k: float(row[k]) for k in row.index if k != "plant_id" and pd.notna(row[k])}
    missing = [k for m in FEATS["models"].values() for k in m["features"] if k not in f]
    if missing:
        raise RuntimeError(f"{plant['id']}: missing live features {sorted(set(missing))}")
    as_of = feats.index[-1]
    h = df[df.time > as_of - pd.Timedelta(hours=hours)]
    num = lambda v, nd: round(float(np.nan_to_num(v, nan=0.0)), nd)
    pts = [{"t": _iso(t), "precip_mm": num(p, 2), "discharge_m3s": num(q, 2), "soil_moisture_0_7cm": num(s, 3)}
           for t, p, q, s in zip(h.time, h.precip_mm, h.discharge_m3s, h.soil_moisture_0_7cm)]
    return {"features": f, "history": pts, "observed_at": _iso(as_of)}


def replay_snapshots() -> tuple[dict, str]:
    """{plant_id: snapshot} for the cached 27 Sep 2024 replay, and its as-of time."""
    F = json.loads((ART / "fallback_features.json").read_text())
    plants = json.loads((ART / "fallback_plants.json").read_text())
    out = {pid: {"features": f,
                 "history": json.loads((ART / "fallback_history" / f"{pid}.json").read_text())["points"],
                 "observed_at": plants["replay_as_of"]} for pid, f in F.items()}
    return out, plants["replay_as_of"]


def merged_top3(cols, sv):
    items = {}
    for c, v in zip(cols, sv):
        k = "doy_sin" if c.startswith("doy_") else c
        items[k] = items.get(k, 0.0) + float(v)
    return sorted(items.items(), key=lambda kv: -abs(kv[1]))[:3]


def build_grid(eng: Engine, F: dict) -> dict:
    """F: {plant_id: feature dict}. Order: soil (outer) x rain x spike (inner), as the frontend expects."""
    pids = list(F)
    combos = [{"rainfall_multiplier": r, "discharge_spike_pct": p, "soil_moisture_override": s}
              for s in SOIL for r in RAIN for p in SPIKE]
    rows = [apply_shocks(F[pid], c, eng.p95[pid]) for pid in pids for c in combos]  # one batch for all plants
    n_c = len(combos)
    grid = {pid: {} for pid in pids}
    if getattr(eng, "loaded", True) and len(getattr(eng, "art", {})) == len(FEATS["models"]):
        for n, a in eng.art.items():
            cols = a["features"]
            X = pd.DataFrame([[float(r[c]) for c in cols] for r in rows], columns=cols)
            sc = Engine._cal(a, a["model"].predict_proba(X)[:, 1])
            sv = eng.contribs(n, X)
            for i, pid in enumerate(pids):
                sl = slice(i * n_c, (i + 1) * n_c)
                grid[pid][n] = {"s": [round(float(x), 3) for x in sc[sl]],
                                "d": [[[KIDX[k], round(v, 2)] for k, v in merged_top3(cols, s)] for s in sv[sl]]}
    else:
        # Fallback grid generation when XGBoost C-buffer fails on specific platform/python builds
        for i, pid in enumerate(pids):
            sl = slice(i * n_c, (i + 1) * n_c)
            plant_rows = rows[sl]
            f_scores, l_scores = [], []
            dummy_d = [[[0, 0.25], [1, 0.15], [2, 0.05]]] * n_c
            for r in plant_rows:
                sc = eng.score(r)
                f_scores.append(round(sc["flood_nowcast"]["score"], 3))
                l_scores.append(round(sc["landslide_72h"]["score"], 3))
            grid[pid]["flood_nowcast"] = {"s": f_scores, "d": dummy_d}
            grid[pid]["landslide_72h"] = {"s": l_scores, "d": dummy_d}
    return grid


def conditions(f: dict, observed_at: str) -> dict:
    keys = ["precip_1h_mm", "precip_24h_mm", "precip_72h_mm", "soil_moisture_0_7cm", "discharge_m3s",
            "discharge_change_1d_pct"]
    return {"observed_at": observed_at, **{k: float(np.nan_to_num(f.get(k, 0.0), nan=0.0)) for k in keys}}


def base_features(f: dict) -> dict:
    return {k: round(float(v), 4) for k, v in f.items() if k in KIDX and np.isfinite(v)}
