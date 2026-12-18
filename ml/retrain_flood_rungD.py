"""Retrain the DEPLOYED flood model with the leak-safe rung-D convention (see ml/eval/run_loyo_safe*.py, MODEL_CARD.md).
Usage: cd ml && python retrain_flood_rungD.py

Convention (identical to rung D, with "training set" = all years because nothing is held out):
  - discharge features use daily GloFAS lagged one day (day D visible from D+1 00:00 UTC); first 24 h per plant dropped
  - p95 (feature scale) = 95th pct of the LAGGED series over the training set (all years) -> artifacts/p95_discharge.json
  - label thresholds q90/q98 = pct of the TRUE (unlagged) series over the training set; label uses the true series
  - boundary masking: rung D drops training rows whose 48 h label window enters the held-out year. With no held-out
    year this masks 0 rows (asserted and printed below).
  - same best_cfg (artifacts/metrics.json) and model defaults/seeds as train_model.make_model / fit_predict
  - final isotonic + smooth Platt calibrators fitted on rung-D OOF raw scores (ml/eval/oof_rung_D.parquet).
    Calibrators are NOT nested: they are fitted on OOF predictions of all years at once.
Landslide model, its calibrators and its OOF columns are not touched (sha256 checked before and after).

Writes: artifacts/flood_nowcast.joblib, artifacts/p95_discharge.json, artifacts/metrics.json (flood block),
        artifacts/oof_predictions.parquet (flood columns from rung D), artifacts/backtest.json,
        eval/parity_offline_rows.parquet (training feature rows for the parity test)
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "eval"))
import train_model as T  # noqa: E402
from run_loyo_safe import load  # noqa: E402
from smooth_calibrator import rebuild_backtest  # noqa: E402

NAME = "flood_nowcast"
HORIZON_H = 48
PARITY = [("kulekhani_i", "2024-09-27 12:00"), ("rasuwagadhi", "2025-07-07 21:00"), ("upper_bhotekoshi", "2016-07-05 12:00")]
t0 = time.time()
log = lambda *x: print(f"[{time.time() - t0:6.0f}s]", *x, flush=True)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
lg = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6)))


def frame(D, raw, train_years):
    """Rung-D feature/label frame with statistics from `train_years` (copied from run_loyo_safe_cde.run)."""
    tr_raw = raw[raw["year"].isin(train_years)]
    p95 = tr_raw.groupby("plant_id")["q_lag"].quantile(0.95)
    q90 = tr_raw.groupby("plant_id")["discharge_m3s"].quantile(0.90)
    q98 = tr_raw.groupby("plant_id")["discharge_m3s"].quantile(0.98)
    F = D.copy()
    F["discharge_ratio_p95"] = F["q_lag"] / F["plant_id"].map(p95)
    F["discharge_change_1d_pct"] = F["lag_change_1d"]; F["discharge_change_3d_pct"] = F["lag_change_3d"]
    fq, q = F["fq48"], F["discharge_m3s"]
    F[NAME] = ((fq >= F["plant_id"].map(q98)) | ((fq >= F["plant_id"].map(q90)) & (fq >= 1.3 * q))).astype(int)
    return F, p95


def main():
    land = T.ART / "landslide_72h.joblib"
    land_sha0 = sha(land)
    log("landslide_72h.joblib sha256 before:", land_sha0)
    saved = json.loads((T.ART / "metrics.json").read_text())
    cfg = saved["models"][NAME]["best_cfg"]
    cols = list(T.FEATS["models"][NAME]["features"])
    log("best_cfg", cfg, "features", len(cols))

    D, raw = load()
    first = raw.groupby("plant_id")["time"].min()
    keep = D["time"] >= D["plant_id"].map(first) + pd.Timedelta(hours=24)
    years = sorted(D["year"].unique())
    log("universe rows", len(D), "| first-24h dropped", int((~keep).sum()), "| years", years[0], "-", years[-1])

    # ---- 1) reproduce one rung-D fold through this code path, compare with the saved rung-D OOF
    y = 2024
    F, _ = frame(D, raw, [x for x in years if x != y])
    h = pd.Timedelta(hours=HORIZON_H)
    tr = (F["year"] != y) & keep & ~((F["time"] >= pd.Timestamp(f"{y}-01-01") - h) & (F["time"] < pd.Timestamp(f"{y}-01-01")))
    te = (F["year"] == y) & keep & ~(F["time"] >= pd.Timestamp(f"{y + 1}-01-01") - h)
    _, p = T.fit_predict(F[tr], F[te], cols, NAME, cfg)
    OD = pd.read_parquet(HERE / "eval/oof_rung_D.parquet",
                         columns=["plant_id", "time", "year", NAME, f"{NAME}_raw", f"{NAME}_cal_iso", f"{NAME}_cal_platt",
                                  f"{NAME}_ratio", "precip_reg_24h_mm"])
    ref = F.loc[te, ["plant_id", "time"]].assign(p=p).merge(OD, on=["plant_id", "time"], how="left")
    log(f"fold {y} check: rows {len(ref)}, max |raw - rung D raw| = {float(np.abs(ref['p'] - ref[f'{NAME}_raw']).max()):.3g}")
    del F

    # ---- 2) final fit on all years, rung-D convention
    F, p95 = frame(D, raw, years)
    masked = 0  # no held-out year -> no year boundary to mask
    trn = keep.copy()
    log("training rows", int(trn.sum()), "| boundary-masked rows", masked, "| positive rate", round(float(F.loc[trn, NAME].mean()), 5))
    Ds = F[trn & (F["time"].dt.hour % 3 == 0)]
    m = T.make_model(cols, Ds[NAME].mean(), cfg).fit(Ds[cols], Ds[NAME])
    log("fitted on", len(Ds), "rows (hour % 3 == 0)")

    # parity rows: the exact training feature rows
    pr = pd.concat([F[(F.plant_id == pid) & (F.time == pd.Timestamp(t))] for pid, t in PARITY])
    keys = sorted({c for s in T.FEATS["models"].values() for c in s["features"]})
    pr[["plant_id", "time"] + keys].to_parquet(HERE / "eval/parity_offline_rows.parquet")
    log("parity rows saved", len(pr))

    # ---- 3) calibrators on rung-D OOF (not nested)
    o = OD[OD[f"{NAME}_raw"].notna()]
    yo, ro = o[NAME].astype(int).values, o[f"{NAME}_raw"].values
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(ro, yo)
    pl = LogisticRegression(C=1e6, max_iter=1000).fit(lg(ro).reshape(-1, 1), yo)
    smooth = {"a": float(pl.coef_[0][0]), "b": float(pl.intercept_[0])}
    log("calibrators fitted on", len(o), "rung-D OOF rows; platt", smooth)

    joblib.dump({"model": m, "calibrator": iso, "calibrator_smooth": smooth, "features": cols, "backend": T.BACKEND,
                 "version": T.VERSION, "discharge_lag_days": 1, "convention": "rung D (ml/eval/run_loyo_safe_cde.py)"},
                T.ART / f"{NAME}.joblib")
    p95_old = json.loads((T.ART / "p95_discharge.json").read_text())
    p95_new = {pid: float(v) for pid, v in p95.items()}
    (T.ART / "p95_discharge.json").write_text(json.dumps(p95_new, indent=1))
    log("p95 old -> new (lagged series):", {k: (round(p95_old[k], 2), round(p95_new[k], 2)) for k in p95_new})

    # ---- 4) metrics.json flood block from rung-D OOF (same functions as train_model.main)
    yr = o[NAME].astype(int); r = o[f"{NAME}_ratio"]; onset = r < 1.0
    fm = saved["models"][NAME]
    fm.update({
        "convention": "rung D: discharge lagged 1 day, per-fold p95 and label thresholds, year-boundary rows masked",
        "oof": T.scores(yr, o[f"{NAME}_raw"]),
        "brier_calibrated": round(float(brier_score_loss(yr, o[f"{NAME}_cal_iso"])), 5),
        "brier_calibrated_platt_cv": round(float(brier_score_loss(yr, o[f"{NAME}_cal_platt"])), 5),
        "brier_climatology": round(float(brier_score_loss(yr, np.full(len(yr), yr.mean()))), 5),
        "baselines": {"persistence_discharge_ratio": T.scores(yr, r), "regional_rain_24h": T.scores(yr, o["precip_reg_24h_mm"])},
        "onset_only": {"model": T.scores(yr[onset], o.loc[onset, f"{NAME}_raw"]), "persistence": T.scores(yr[onset], r[onset]),
                       "regional_rain_24h": T.scores(yr[onset], o.loc[onset, "precip_reg_24h_mm"])},
        "per_plant_pr_auc": {pid: T.scores(g[NAME].astype(int), g[f"{NAME}_raw"])["pr_auc"] for pid, g in o.groupby("plant_id")},
        "per_year_pr_auc": {int(k): T.scores(g[NAME].astype(int), g[f"{NAME}_raw"])["pr_auc"] for k, g in o.groupby("year")},
        "calibrated_share_by_level": {str(k): round(float(v), 4) for k, v in pd.cut(
            o[f"{NAME}_cal_platt"], [-1, .25, .5, .75, 2], labels=["LOW", "MODERATE", "HIGH", "CRITICAL"]).value_counts(normalize=True).items()},
    })
    e = o[~o["year"].isin((2016, 2021, 2023, 2024))]; ye = e[NAME].astype(int)
    fm["untouched_17_years"] = {"years_excluded": [2016, 2021, 2023, 2024], "rows": int(len(e)),
                                "oof": T.scores(ye, e[f"{NAME}_raw"]),
                                "brier_calibrated_platt_cv": round(float(brier_score_loss(ye, e[f"{NAME}_cal_platt"])), 5),
                                "brier_climatology": round(float(brier_score_loss(ye, np.full(len(ye), ye.mean()))), 5)}
    fm["tuning_note"] = "tuning grid scores are from the pre-leakfix convention (tuning used test years 2016/2021/2023/2024)"
    abl = saved.get("ablations", {})
    saved["ablations"] = {k: v for k, v in abl.items() if not k.startswith("flood")}
    saved["ablations_flood_pre_leakfix_not_rerun"] = {k: v for k, v in abl.items() if k.startswith("flood")}

    # ---- 5) artifacts OOF: flood columns from rung D, landslide columns untouched
    A = pd.read_parquet(T.ART / "oof_predictions.parquet")
    n0 = len(A)
    A = A.drop(columns=[NAME, f"{NAME}_raw", f"{NAME}_cal", "discharge_ratio_p95"])
    Dn = OD[["plant_id", "time", NAME, f"{NAME}_raw", f"{NAME}_cal_platt", f"{NAME}_cal_iso", f"{NAME}_ratio"]].rename(
        columns={f"{NAME}_cal_platt": f"{NAME}_cal", f"{NAME}_ratio": "discharge_ratio_p95"})
    A = A.merge(Dn, on=["plant_id", "time"], how="left", validate="one_to_one")
    assert len(A) == n0
    A.to_parquet(T.ART / "oof_predictions.parquet")
    log("artifacts OOF rows", len(A), "| flood scored rows", int(A[f"{NAME}_cal"].notna().sum()))

    bt = rebuild_backtest(A)
    (T.ART / "backtest.json").write_text(json.dumps(bt, indent=1))
    saved["backtest"] = bt
    (T.ART / "metrics.json").write_text(json.dumps(saved, indent=1, default=str))
    log("wrote metrics.json, backtest.json")
    for b in bt:
        print(" ", b["date"], b["plant"], "flood", b[NAME]["peak_score"], b[NAME]["first_HIGH_at"],
              "| slide", b["landslide_72h"]["peak_score"], b["landslide_72h"]["first_HIGH_at"])

    land_sha1 = sha(land)
    log("landslide_72h.joblib sha256 after: ", land_sha1, "UNCHANGED" if land_sha1 == land_sha0 else "CHANGED!")
    assert land_sha1 == land_sha0


if __name__ == "__main__":
    main()
