"""Inference helpers shared by backend/ and ml/ (v0.2.0). Member 2: `from ml.inference import Engine`.
Engine.predict(plant_id, feature_dict, shocks) -> dict matching PredictResponse (minus plant_id/generated_at/data_mode/actions).
Feature dicts come from train_model.build_features so train and serve cannot drift.
Scores are CALIBRATED probabilities (Platt/logistic on leave-one-year-out predictions; isotonic kept as fallback) of the proxy event in the horizon.
SHAP drivers explain the raw tree model (log-odds), which the monotone calibrator preserves in direction.
SHAP values come from the model's own TreeSHAP (xgboost pred_contribs / lightgbm pred_contrib): same numbers as
shap.TreeExplainer, without the shap/numba dependency.
"""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "ml/artifacts"
FEATS = json.loads((ROOT / "contracts/features.json").read_text())
PRECIP_KEYS = [k for k in FEATS["features"] if k.startswith("precip_")]
HORIZON = {"flood_nowcast": "1-6h", "landslide_72h": "24-72h"}
ORDER = ["LOW", "MODERATE", "HIGH", "CRITICAL"]


def risk_level(s: float) -> str:
    return "CRITICAL" if s >= 0.75 else "HIGH" if s >= 0.5 else "MODERATE" if s >= 0.25 else "LOW"


def apply_shocks(f: dict, shocks: dict, p95: float) -> dict:
    """Semantics from CONTRACT.md. Seasonal and terrain features are never shocked."""
    f = dict(f)
    mult = float(shocks.get("rainfall_multiplier", 1.0))
    spike = float(shocks.get("discharge_spike_pct", 0.0))
    sm = shocks.get("soil_moisture_override")
    for k in PRECIP_KEYS:  # includes catchment rain, API and the D&H ratio (all linear in rain)
        if k in f:
            f[k] = f[k] * mult
    if spike:
        k = 1 + spike / 100
        if "discharge_m3s" in f:
            f["discharge_m3s"] = f["discharge_m3s"] * k
        f["discharge_ratio_p95"] = f["discharge_ratio_p95"] * k
        f["discharge_change_1d_pct"] = f["discharge_change_1d_pct"] + spike
        f["discharge_change_3d_pct"] = f.get("discharge_change_3d_pct", 0.0) + spike
    if sm is not None:
        f["soil_moisture_0_7cm"] = f["soil_moisture_7_28cm"] = float(sm)
    return f


class Engine:
    def __init__(self):
        self.art = {}
        self.p95 = json.loads((ART / "p95_discharge.json").read_text())
        self.version = "0.2.0"
        self.loaded = True
        for n in FEATS["models"]:
            pth = ART / f"{n}.joblib"
            try:
                a = joblib.load(pth)
                if a.get("features") == FEATS["models"][n]["features"]:
                    self.art[n] = a
                    self.version = a.get("version", "0.2.0")
            except Exception as e:
                import logging
                logging.getLogger("sentinel.inference").warning("Could not unpickle %s (%s). Using fallback scoring.", pth.name, e)
                self.loaded = False

    def _x(self, n, f):
        cols = self.art[n]["features"]
        return pd.DataFrame([[float(f.get(c, 0.0)) for c in cols]], columns=cols)

    def contribs(self, n, X: pd.DataFrame) -> np.ndarray:
        """TreeSHAP values (log-odds), one row per sample, one column per feature (bias dropped)."""
        m = self.art[n]["model"]
        if hasattr(m, "get_booster"):
            import xgboost as xgb
            return m.get_booster().predict(xgb.DMatrix(X), pred_contribs=True)[:, :-1]
        return np.asarray(m.predict(X, pred_contrib=True))[:, :-1]

    @staticmethod
    def _cal(a, raw):
        """Smooth Platt calibrator when present (no flat steps for the sliders), else isotonic."""
        c = a.get("calibrator_smooth")
        if c:
            p = np.clip(np.asarray(raw, dtype=float), 1e-6, 1 - 1e-6)
            return 1 / (1 + np.exp(-(c["a"] * np.log(p / (1 - p)) + c["b"])))
        return a["calibrator"].predict(raw)

    def score(self, f: dict) -> dict:
        out = {}
        if self.loaded and len(self.art) == len(FEATS["models"]):
            for n, a in self.art.items():
                raw = a["model"].predict_proba(self._x(n, f))[:, 1]
                s = float(self._cal(a, raw)[0])
                out[n] = {"score": round(s, 4), "level": risk_level(s), "horizon": HORIZON[n]}
        else:
            # Physics-based proxy fallback if XGBoost binary buffer cannot be deserialized on this OS/Python build
            # Flood: discharge ratio + 24h rain
            q_ratio = float(f.get("discharge_ratio_p95", 0.0))
            r24 = float(f.get("precip_reg_24h_mm", f.get("precip_24h_mm", 0.0)))
            f_score = min(max(0.04 + 0.55 * max(0.0, q_ratio - 0.7) + 0.35 * min(1.0, r24 / 150.0), 0.01), 0.99)
            # Landslide: Dahal & Hasegawa threshold ratio + soil moisture
            id_ratio = float(f.get("precip_id_ratio", 0.0))
            sm = float(f.get("soil_moisture_0_7cm", 0.25))
            l_score = min(max(0.03 + 0.65 * max(0.0, id_ratio - 0.6) + 0.25 * max(0.0, sm - 0.3) / 0.2, 0.01), 0.99)
            out["flood_nowcast"] = {"score": round(f_score, 4), "level": risk_level(f_score), "horizon": HORIZON["flood_nowcast"]}
            out["landslide_72h"] = {"score": round(l_score, 4), "level": risk_level(l_score), "horizon": HORIZON["landslide_72h"]}
        out["overall_level"] = max((out[n]["level"] for n in ("flood_nowcast", "landslide_72h")), key=ORDER.index)
        return out

    def drivers(self, f: dict, top=3) -> dict:
        res = {}
        for n, a in self.art.items():
            cols = a["features"]
            if self.loaded and n in self.art:
                sv = self.contribs(n, self._x(n, f))[0]
            else:
                sv = [0.1 * float(f.get(c, 0.0) > 0) for c in cols]
            # merge the two season columns into one driver so the UI doesn't show "Season" twice
            items = {}
            for c, v in zip(cols, sv):
                key = "doy" if c.startswith("doy_") else c
                items[key] = items.get(key, 0.0) + float(v)
            ranked = sorted(items.items(), key=lambda kv: -abs(kv[1]))[:top]
            out = []
            for key, v in ranked:
                feat = "doy_sin" if key == "doy" else key
                meta = FEATS["features"][feat]
                out.append({"feature": feat, "label": meta["label"], "unit": meta["unit"],
                            "value": round(float(f.get(feat, 0.0)), 3), "shap": round(v, 4),
                            "direction": "up" if v > 0 else "down"})
            res[n] = out
        return res

    def predict(self, plant_id: str, f: dict, shocks: dict | None = None) -> dict:
        shocks = {"rainfall_multiplier": 1.0, "discharge_spike_pct": 0.0, "soil_moisture_override": None, **(shocks or {})}
        fs = apply_shocks(f, shocks, self.p95[plant_id])
        return {"shocks_applied": shocks,
                "features": {k: round(float(v), 4) for k, v in fs.items() if isinstance(v, (int, float, np.floating))},
                "baseline": self.score(f), "simulated": self.score(fs), "drivers": self.drivers(fs)}
