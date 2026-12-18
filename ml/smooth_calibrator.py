"""Add a smooth (Platt / logistic) calibrator to the saved models, fitted on the leave-one-year-out predictions.
Why: isotonic calibration is a staircase, so a What-If slider can sit on a flat step and look dead. Platt calibration has
the same Brier score here (flood 0.0206 vs 0.0204, landslide 0.0125 vs 0.0125) and gives ~7x more distinct values.
Usage: cd ml && python smooth_calibrator.py     (idempotent; train_model.py now does this itself on a fresh retrain)
"""
import json
import warnings

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss

from inference import ART

warnings.filterwarnings("ignore")


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def fit_platt(raw, y):
    m = LogisticRegression(C=1e6, max_iter=1000).fit(logit(np.asarray(raw)).reshape(-1, 1), y)
    return {"a": float(m.coef_[0][0]), "b": float(m.intercept_[0])}


def rebuild_backtest(O):
    """Same protocol as train_model.py, but with the smooth calibrated out-of-fold scores."""
    from train_model import EVENTS
    bt = []
    for ev in EVENTS:
        d = pd.Timestamp(ev["date"]); g = O[O.plant_id == ev["plant"]]
        w = g[(g.time >= d - pd.Timedelta(days=3)) & (g.time < d + pd.Timedelta(days=1))]
        row = dict(ev)
        for n in ("flood_nowcast", "landslide_72h"):
            gs = g[g[f"{n}_cal"].notna()]  # rung-D flood OOF leaves boundary/first-day rows unscored (NaN)
            pk = float(w[f"{n}_cal"].max()); fh = w[w[f"{n}_cal"] >= 0.5]["time"].min()
            row[n] = {"peak_score": round(pk, 3), "peak_percentile_of_plant_history": round(float((gs[f"{n}_cal"] < pk).mean() * 100), 2),
                      "first_HIGH_at": None if pd.isna(fh) else str(fh),
                      "lead_hours_before_event_day": None if pd.isna(fh) else round((d - fh).total_seconds() / 3600, 1)}
        bt.append(row)
    return bt


def main():
    O = pd.read_parquet(ART / "oof_predictions.parquet")
    metrics = json.loads((ART / "metrics.json").read_text())
    for n in ("flood_nowcast", "landslide_72h"):
        a = joblib.load(ART / f"{n}.joblib")
        cv = np.zeros(len(O))
        for yr in O["year"].unique():
            te = (O["year"] == yr).values
            p = fit_platt(O.loc[~te, f"{n}_raw"], O.loc[~te, n])
            cv[te] = 1 / (1 + np.exp(-(p["a"] * logit(O.loc[te, f"{n}_raw"].values) + p["b"])))
        O[f"{n}_cal"] = cv
        a["calibrator_smooth"] = fit_platt(O[f"{n}_raw"], O[n])
        joblib.dump(a, ART / f"{n}.joblib")
        metrics["models"][n]["brier_calibrated_platt_cv"] = round(float(brier_score_loss(O[n], cv)), 5)
        print(n, a["calibrator_smooth"], "brier platt cv", metrics["models"][n]["brier_calibrated_platt_cv"],
              "iso cv", metrics["models"][n]["brier_calibrated"])
    bt = rebuild_backtest(O)
    (ART / "backtest.json").write_text(json.dumps(bt, indent=1))
    metrics["backtest"] = bt
    (ART / "metrics.json").write_text(json.dumps(metrics, indent=1, default=str))
    O.to_parquet(ART / "oof_predictions.parquet")
    for b in bt:
        print(b["date"], b["plant"], "flood", b["flood_nowcast"]["peak_score"], "slide", b["landslide_72h"]["peak_score"])


if __name__ == "__main__":
    main()
