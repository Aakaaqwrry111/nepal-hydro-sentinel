"""Build offline fallback JSON so the demo survives dead Wi-Fi.
Usage: python ml/make_fallback.py [--as-of 2024-09-27T12:00]  (default: Sept 27 2024, the flood that damaged 22 plants incl. Upper Tamakoshi; "auto" = wettest 2025 monsoon hour)
NOTE: the shipped models were trained on all years incl. 2024, so this replay is in-sample. Honest out-of-sample numbers for this event are in artifacts/backtest.json.
Writes ml/artifacts/fallback_plants.json (PlantsResponse, data_mode=cached)
       ml/artifacts/fallback_history/{plant_id}.json (HistoryResponse, 72 hourly points)
       ml/artifacts/fallback_features.json ({plant_id: feature dict at as-of}, backend uses it for cached /api/predict)
"""
import argparse
import json
from datetime import datetime, timezone

import pandas as pd

from fetch_data import lag_hourly_discharge
from inference import ART, ROOT, Engine
from train_model import build_features


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default="2024-09-27T12:00")
    a = ap.parse_args()
    eng = Engine()
    df = lag_hourly_discharge(pd.read_parquet(ROOT / "data/historical_weather.parquet"))  # serve-time view: yesterday's GloFAS
    plants = {p["id"]: p for p in json.loads((ROOT / "data/plants_nepal.json").read_text())["plants"]}
    feats = {pid: build_features(g, eng.p95[pid]).set_index("time") for pid, g in df.groupby("plant_id")}

    if a.as_of == "auto":
        tot = sum(f["precip_24h_mm"] for f in feats.values())
        tot = tot[(tot.index >= "2025-06-01") & (tot.index <= "2025-09-30")]
        as_of = tot.idxmax()
    else:
        as_of = pd.Timestamp(a.as_of)
    print("as_of", as_of)

    (ART / "fallback_history").mkdir(exist_ok=True)
    out, fvecs = [], {}
    for pid, f in feats.items():
        row = f.loc[as_of]
        fd = {k: float(row[k]) for k in row.index if k not in ("plant_id",)}
        fvecs[pid] = fd
        r = eng.score(fd)
        out.append({**plants[pid], "current": {
            "observed_at": as_of.tz_localize("UTC").isoformat(),
            "precip_1h_mm": fd["precip_1h_mm"], "precip_24h_mm": fd["precip_24h_mm"], "precip_72h_mm": fd["precip_72h_mm"],
            "soil_moisture_0_7cm": fd["soil_moisture_0_7cm"], "discharge_m3s": fd["discharge_m3s"],
            "discharge_change_1d_pct": fd["discharge_change_1d_pct"]}, "risks": r})
        h = df[(df.plant_id == pid) & (df.time > as_of - pd.Timedelta(hours=72)) & (df.time <= as_of)]
        pts = [{"t": t.tz_localize("UTC").isoformat(), "precip_mm": float(p), "discharge_m3s": float(q),
                "soil_moisture_0_7cm": float(s)} for t, p, q, s in
               zip(h.time, h.precip_mm, h.discharge_m3s, h.soil_moisture_0_7cm)]
        (ART / "fallback_history" / f"{pid}.json").write_text(json.dumps(
            {"plant_id": pid, "data_mode": "cached", "points": pts}))
    resp = {"contract_version": "0.1.0", "generated_at": datetime.now(timezone.utc).isoformat(),
            "data_mode": "cached", "replay_as_of": as_of.tz_localize("UTC").isoformat(), "plants": out}
    (ART / "fallback_plants.json").write_text(json.dumps(resp, indent=1))
    (ART / "fallback_features.json").write_text(json.dumps(fvecs))
    for p in sorted(out, key=lambda p: -p["risks"]["flood_nowcast"]["score"])[:15]:
        print(f"{p['name']:20s} flood={p['risks']['flood_nowcast']['score']:.2f} slide={p['risks']['landslide_72h']['score']:.2f}")


if __name__ == "__main__":
    main()
