"""v2 training: literature-anchored labels, leave-one-year-out CV, baselines, ablations, calibration, backtest.
Usage: python ml/train_model.py [--quick]
Outputs (ml/artifacts/): flood_nowcast.joblib, landslide_72h.joblib (dict: model + isotonic calibrator + features),
  p95_discharge.json, metrics.json, backtest.json, oof_predictions.parquet

LABELS (proxy, no per-dam disaster log exists):
  landslide_72h: rainfall at the plant crosses the Dahal & Hasegawa (2008) Nepal Himalaya landslide-triggering
    intensity-duration threshold I = 73.90 * D^-0.79 (I mm/h, D h; fitted on 193 Nepal landslides) for some
    D in {6..120} h, at any time in the next 72 h. doi:10.1016/j.geomorph.2008.01.014
  flood_nowcast: in the next 48 h, daily GloFAS discharge reaches the plant's 98th percentile (flood state), OR
    reaches its 90th percentile while rising >= 30% above now (surge onset).
"""
import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

try:
    from lightgbm import LGBMClassifier
    BACKEND = "lightgbm"
except (ImportError, OSError):  # not installed, or libgomp missing in some sandboxes
    from xgboost import XGBClassifier
    BACKEND = "xgboost"

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "ml/artifacts"
ART.mkdir(parents=True, exist_ok=True)
FEATS = json.loads((ROOT / "contracts/features.json").read_text())
PLANTS = {p["id"]: p for p in json.loads((ROOT / "data/plants_nepal.json").read_text())["plants"]}
VERSION = "0.2.0"

ID_A, ID_B = 73.90, -0.79                 # Dahal & Hasegawa 2008
ID_DURATIONS = [6, 12, 24, 48, 72, 120]  # hours (paper: valid 5 h to 30 days)
NON_MONO = {"temp_2m_c", "doy_sin", "doy_cos", "relief_1km_m", "slope_deg", "elevation_m"}
TERRAIN = ["relief_1km_m", "slope_deg", "elevation_m"]
EVENTS = [  # verified dates (sources in CONTRACT.md / MODEL_CARD.md)
    {"date": "2024-09-27", "plant": "upper_tamakoshi", "what": "Sept 2024 floods: headbox + powerhouse damaged", "kind": "rain"},
    {"date": "2024-09-27", "plant": "khimti_i", "what": "Sept 2024 floods, Bagmati/Koshi (regional)", "kind": "rain"},
    {"date": "2024-09-27", "plant": "kulekhani_i", "what": "Sept 2024 floods, Makwanpur (regional)", "kind": "rain"},
    {"date": "2023-06-17", "plant": "arun_iii", "what": "Jun 2023 Sankhuwasabha floods (Hewa/Piluwa hydros hit, nearby)", "kind": "rain"},
    {"date": "2014-08-02", "plant": "upper_bhotekoshi", "what": "Jure landslide, Sunkoshi (downstream, nearby)", "kind": "rain"},
    {"date": "2016-07-05", "plant": "upper_bhotekoshi", "what": "Bhotekoshi GLOF hit the plant", "kind": "glof"},
    {"date": "2025-07-08", "plant": "rasuwagadhi", "what": "Lhende GLOF swept away dam (supraglacial lake, Tibet)", "kind": "glof"},
]


# ----------------------------------------------------------------------------- features
def id_ratio(pr: pd.Series) -> pd.Series:
    """max over D of (rain total over last D h) / (D&H threshold total for D). >=1 means trigger line crossed."""
    r = None
    for d in ID_DURATIONS:
        x = pr.rolling(d, min_periods=1).sum() / (ID_A * d ** (ID_B + 1))
        r = x if r is None else np.maximum(r, x)
    return r


def build_features(g: pd.DataFrame, p95: float) -> pd.DataFrame:
    """g: one plant, hourly. The ONLY feature code path (train, fallback and live backend)."""
    g = g.sort_values("time").reset_index(drop=True)
    pr = g["precip_mm"].fillna(0)
    rg = (g["precip_reg_mm"] if "precip_reg_mm" in g else g["precip_mm"]).fillna(0)
    out = pd.DataFrame({"plant_id": g["plant_id"], "time": g["time"]})
    out["precip_1h_mm"] = pr
    for h, n in [(3, "3h"), (6, "6h"), (24, "24h"), (72, "72h"), (168, "7d")]:
        out[f"precip_{n}_mm"] = pr.rolling(h, min_periods=1).sum()
    out["precip_max1h_24h_mm"] = pr.rolling(24, min_periods=1).max()
    for h, n in [(6, "6h"), (24, "24h"), (72, "72h")]:
        out[f"precip_reg_{n}_mm"] = rg.rolling(h, min_periods=1).sum()
    kh = 0.9 ** (1 / 24)  # antecedent precipitation index, k=0.9/day
    out["precip_api14d_mm"] = pr.ewm(alpha=1 - kh, adjust=False).mean() / (1 - kh)
    out["precip_id_ratio"] = id_ratio(pr)
    out["soil_moisture_0_7cm"] = g["soil_moisture_0_7cm"].ffill()
    out["soil_moisture_7_28cm"] = g["soil_moisture_7_28cm"].ffill()
    q = g["discharge_m3s"].ffill()
    out["discharge_m3s"] = q  # display only, not a model feature (absolute size = plant identity)
    out["discharge_change_1d_pct"] = ((q / q.shift(24).replace(0, np.nan) - 1) * 100).fillna(0).clip(-100, 500)
    out["discharge_change_3d_pct"] = ((q / q.shift(72).replace(0, np.nan) - 1) * 100).fillna(0).clip(-100, 500)
    out["discharge_ratio_p95"] = q / p95
    out["temp_2m_c"] = g["temp_2m_c"].ffill()
    doy = g["time"].dt.day_of_year
    out["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    out["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    meta = PLANTS[g["plant_id"].iloc[0]]
    for k in TERRAIN:
        out[k] = meta[k]
    return out


def fwd_max(s: pd.Series, h: int) -> pd.Series:
    """max of s over (t, t+h]."""
    return s[::-1].rolling(h, min_periods=1).max()[::-1].shift(-1)


def build_labels(f: pd.DataFrame) -> pd.DataFrame:
    q = f["discharge_m3s"]
    fq = fwd_max(q, 48)
    flood = (fq >= q.quantile(0.98)) | ((fq >= q.quantile(0.90)) & (fq >= 1.3 * q))
    slide = fwd_max(f["precip_id_ratio"], 72) >= 1.0
    ok = f["time"] <= f["time"].max() - pd.Timedelta(hours=72)
    return pd.DataFrame({"flood_nowcast": flood.astype(int), "landslide_72h": slide.astype(int), "ok": ok})


# ----------------------------------------------------------------------------- model
def make_model(cols, pos, cfg):
    mono = [0 if c in NON_MONO else 1 for c in cols]
    spw = float(min(20, (1 - pos) / max(pos, 1e-4)))
    if BACKEND == "lightgbm":
        return LGBMClassifier(n_estimators=cfg["n"], learning_rate=cfg["lr"], num_leaves=2 ** cfg["depth"] - 1,
                              max_depth=cfg["depth"], min_child_samples=cfg["mcw"] * 10, subsample=0.8,
                              subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, scale_pos_weight=spw,
                              monotone_constraints=mono, verbose=-1, n_jobs=4)
    return XGBClassifier(n_estimators=cfg["n"], learning_rate=cfg["lr"], max_depth=cfg["depth"],
                         min_child_weight=cfg["mcw"], subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0,
                         scale_pos_weight=spw, tree_method="hist", n_jobs=4, monotone_constraints=tuple(mono))


def fit_predict(tr, te, cols, target, cfg):
    trs = tr[tr["time"].dt.hour % 3 == 0]  # hourly rows are highly autocorrelated; 1/3 is ~lossless, 3x faster
    m = make_model(cols, trs[target].mean(), cfg)
    m.fit(trs[cols], trs[target])
    return m, m.predict_proba(te[cols])[:, 1]


def scores(y, p):
    y = np.asarray(y); p = np.asarray(p)
    if y.sum() == 0 or y.sum() == len(y):
        return {"pr_auc": None, "roc_auc": None, "n_pos": int(y.sum())}
    return {"pr_auc": round(float(average_precision_score(y, p)), 4), "roc_auc": round(float(roc_auc_score(y, p)), 4),
            "n_pos": int(y.sum()), "pos_rate": round(float(y.mean()), 4)}


def loyo(D, cols, target, cfg, years, log):
    oof = pd.Series(np.nan, index=D.index)
    for y in years:
        te = D["year"] == y
        _, p = fit_predict(D[~te], D[te], cols, target, cfg)
        oof[te] = p
        log("  loyo", target, y)
    return oof


def calibrate_cv(O, raw, target):
    """isotonic fitted on the other years' OOF, applied to each year: honest calibrated OOF."""
    cal = pd.Series(np.nan, index=O.index)
    for y in O["year"].unique():
        te = O["year"] == y
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(raw[~te], O.loc[~te, target])
        cal[te] = iso.predict(raw[te])
    return cal


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="smoke test: 2 folds, no tuning/ablations")
    ap.add_argument("--legacy", action="store_true", help="run the pre-leakfix pipeline anyway (overwrites artifacts)")
    a = ap.parse_args()
    if not a.legacy:
        raise SystemExit("train_model.main is the PRE-LEAKFIX pipeline (same-day discharge, all-years p95/labels, tuning on "
                         "test years; see MODEL_CARD.md 'Leakage found and fixed'). It would overwrite the deployed rung-D "
                         "flood model. Use retrain_flood_rungD.py, or pass --legacy to reproduce the old numbers.")
    t0 = time.time()
    log = lambda *x: print(f"[{time.time() - t0:6.0f}s]", *x, flush=True)

    df = pd.read_parquet(ROOT / "data/historical_weather.parquet")
    p95 = {pid: float(g["discharge_m3s"].quantile(0.95)) for pid, g in df.groupby("plant_id")}
    (ART / "p95_discharge.json").write_text(json.dumps(p95, indent=1))
    parts = []
    for pid, g in df.groupby("plant_id"):
        f = build_features(g, p95[pid])
        parts.append(pd.concat([f, build_labels(f)], axis=1))
    D = pd.concat(parts, ignore_index=True)
    D = D[D["ok"] & D["discharge_m3s"].notna() & D["soil_moisture_0_7cm"].notna()].drop(columns="ok")
    D = D[D["time"] >= D["time"].min() + pd.Timedelta(days=7)].reset_index(drop=True)  # rolling warm-up
    D["year"] = D["time"].dt.year
    num = D.select_dtypes("float64").columns
    D[num] = D[num].astype("float32")  # halves memory; ~1.7M rows x 30 cols
    years = sorted(D["year"].unique())
    log("rows", len(D), "years", years[0], "-", years[-1], "backend", BACKEND)
    for t in ("flood_nowcast", "landslide_72h"):
        log(t, "positive rate", round(D[t].mean(), 4), "by plant", D.groupby("plant_id")[t].mean().round(3).to_dict())

    base_cfg = {"n": 400, "lr": 0.05, "depth": 6, "mcw": 5}
    grid = [base_cfg, {"n": 600, "lr": 0.03, "depth": 4, "mcw": 10}, {"n": 300, "lr": 0.05, "depth": 8, "mcw": 20}]
    tune_years = [y for y in (2016, 2021, 2023, 2024) if y in years]
    report = {"version": VERSION, "backend": BACKEND, "rows": int(len(D)), "years": [int(years[0]), int(years[-1])],
              "label_defs": __doc__.split("LABELS")[1].strip(), "models": {}}
    model_cols = {n: list(s["features"]) for n, s in FEATS["models"].items()}

    def mean_pr(cols, target, cfg):
        return float(np.mean([average_precision_score(D.loc[D.year == y, target],
                     fit_predict(D[D.year != y], D[D.year == y], cols, target, cfg)[1]) for y in tune_years]))

    # ---- tuning (4 monsoon-heavy years, each held out once)
    best = {}
    for name, cols in model_cols.items():
        if a.quick:
            best[name] = base_cfg; continue
        res = []
        for cfg in grid:
            s = mean_pr(cols, name, cfg); res.append((s, cfg)); log("tune", name, cfg, round(s, 4))
        best[name] = max(res, key=lambda r: r[0])[1]
        report["models"].setdefault(name, {})["tuning"] = [{"cfg": c, "mean_pr_auc": round(s, 4)} for s, c in res]

    # ---- ablations (same 4 years) + spatial generalisation
    if not a.quick:
        abl = {}
        fc, lc = model_cols["flood_nowcast"], model_cols["landslide_72h"]
        abl["flood_full"] = report["models"]["flood_nowcast"]["tuning"][grid.index(best["flood_nowcast"])]["mean_pr_auc"]
        abl["flood_without_regional_rain"] = round(mean_pr([c for c in fc if "reg_" not in c], "flood_nowcast", best["flood_nowcast"]), 4)
        abl["landslide_full"] = report["models"]["landslide_72h"]["tuning"][grid.index(best["landslide_72h"])]["mean_pr_auc"]
        abl["landslide_with_terrain"] = round(mean_pr(lc + [t for t in TERRAIN if t not in lc], "landslide_72h", best["landslide_72h"]), 4)
        abl["landslide_without_id_ratio"] = round(mean_pr([c for c in lc if c != "precip_id_ratio"], "landslide_72h", best["landslide_72h"]), 4)
        log("ablations", abl)
        pids = sorted(D.plant_id.unique()); gcol = D.plant_id.map({p: i % 5 for i, p in enumerate(pids)})
        for name, cols in model_cols.items():
            oof = pd.Series(np.nan, index=D.index)
            for k in range(5):
                te = gcol == k
                oof[te] = fit_predict(D[~te], D[te], cols, name, best[name])[1]
            abl[f"{name}_leave_plant_out_pr_auc_all_years"] = round(float(average_precision_score(D[name], oof)), 4)
        report["ablations"] = abl
        log("ablations+spatial", abl)

    # ---- leave-one-year-out OOF with best config
    oof_years = years if not a.quick else years[-2:]
    O = D[D.year.isin(oof_years)][["plant_id", "time", "year", "flood_nowcast", "landslide_72h", "discharge_ratio_p95",
                                   "precip_id_ratio", "precip_reg_24h_mm", "precip_72h_mm"]].copy()
    for name, cols in model_cols.items():
        raw = loyo(D, cols, name, best[name], oof_years, log)[O.index]
        O[f"{name}_raw"] = raw
        O[f"{name}_cal"] = calibrate_cv(O, raw, name)
        y = O[name]
        m = {"best_cfg": best[name], "features": cols, "oof": scores(y, raw),
             "brier_calibrated": round(float(brier_score_loss(y, O[f"{name}_cal"])), 5),
             "brier_climatology": round(float(brier_score_loss(y, np.full(len(y), y.mean()))), 5)}
        if name == "flood_nowcast":
            onset = O["discharge_ratio_p95"] < 1.0  # not already in high flow: the real early-warning case
            m["baselines"] = {"persistence_discharge_ratio": scores(y, O["discharge_ratio_p95"]),
                              "regional_rain_24h": scores(y, O["precip_reg_24h_mm"])}
            m["onset_only"] = {"model": scores(y[onset], raw[onset]),
                               "persistence": scores(y[onset], O.loc[onset, "discharge_ratio_p95"]),
                               "regional_rain_24h": scores(y[onset], O.loc[onset, "precip_reg_24h_mm"])}
        else:
            onset = O["precip_id_ratio"] < 1.0
            m["baselines"] = {"current_id_ratio": scores(y, O["precip_id_ratio"]), "rain_72h": scores(y, O["precip_72h_mm"])}
            m["onset_only"] = {"model": scores(y[onset], raw[onset]),
                               "current_id_ratio": scores(y[onset], O.loc[onset, "precip_id_ratio"])}
        m["per_plant_pr_auc"] = {pid: scores(g[name], g[f"{name}_raw"])["pr_auc"] for pid, g in O.groupby("plant_id")}
        m["per_year_pr_auc"] = {int(yr): scores(g[name], g[f"{name}_raw"])["pr_auc"] for yr, g in O.groupby("year")}
        m["calibrated_share_by_level"] = {str(k): round(float(v), 4) for k, v in pd.cut(
            O[f"{name}_cal"], [-1, .25, .5, .75, 2], labels=["LOW", "MODERATE", "HIGH", "CRITICAL"]).value_counts(normalize=True).items()}
        report["models"].setdefault(name, {}).update(m)
        log("OOF", name, m["oof"], "baselines", m["baselines"], "onset", m["onset_only"])

    # ---- backtest on real events (OOF: model never saw that year)
    bt = []
    for ev in EVENTS:
        d = pd.Timestamp(ev["date"])
        g = O[O.plant_id == ev["plant"]]
        w = g[(g.time >= d - pd.Timedelta(days=3)) & (g.time < d + pd.Timedelta(days=1))]
        if w.empty:
            bt.append({**ev, "note": "outside OOF range"}); continue
        row = dict(ev)
        for name in model_cols:
            pk = w[f"{name}_cal"].max()
            first_high = w[w[f"{name}_cal"] >= 0.5]["time"].min()
            row[name] = {"peak_score": round(float(pk), 3),
                         "peak_percentile_of_plant_history": round(float((g[f"{name}_cal"] < pk).mean() * 100), 2),
                         "first_HIGH_at": None if pd.isna(first_high) else str(first_high),
                         "lead_hours_before_event_day": None if pd.isna(first_high) else round((d - first_high).total_seconds() / 3600, 1)}
        bt.append(row)
    (ART / "backtest.json").write_text(json.dumps(bt, indent=1))
    report["backtest"] = bt
    log("backtest", json.dumps(bt))

    # ---- final models: all data, best cfg, isotonic fitted on OOF
    for name, cols in model_cols.items():
        Ds = D[D.time.dt.hour % 3 == 0]
        m = make_model(cols, Ds[name].mean(), best[name]).fit(Ds[cols], Ds[name])
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(O[f"{name}_raw"], O[name])
        lg = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6)))
        pl = LogisticRegression(C=1e6, max_iter=1000).fit(lg(O[f"{name}_raw"].values).reshape(-1, 1), O[name])
        smooth = {"a": float(pl.coef_[0][0]), "b": float(pl.intercept_[0])}  # smooth calibrator: sliders never sit on a flat step
        joblib.dump({"model": m, "calibrator": iso, "calibrator_smooth": smooth, "features": cols, "backend": BACKEND, "version": VERSION},
                    ART / f"{name}.joblib")
    O.to_parquet(ART / "oof_predictions.parquet")
    (ART / "metrics.json").write_text(json.dumps(report, indent=1, default=str))
    log("done")


if __name__ == "__main__":
    main()
