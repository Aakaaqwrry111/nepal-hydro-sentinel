"""Export an hour-by-hour timeline replay for the dashboard: frontend/mockup/timeline.json.
Usage: cd ml && python export_timeline.py            (default: 2025 Bhotekoshi GLOF, 28 Jun to 18 Jul 2025 NPT)

Scores are OUT-OF-SAMPLE: they come from artifacts/oof_predictions.parquet, where every year was scored by a
model trained without that year (leave-one-year-out). So the 2025 timeline was made by models that never saw 2025.
Conditions (rain, discharge) come from data/historical_weather.parquet (ERA5 + GloFAS).

Event facts are quoted from news reports; edit EVENT below to replay a different event.
"""
import json

import numpy as np
import pandas as pd

from fetch_data import lag_hourly_discharge
from inference import ART, ROOT

EVENT = {
    "id": "bhotekoshi_2025",
    "title": "Bhotekoshi GLOF, Rasuwa",
    "start_npt": "2025-06-28T00:00",   # 10 days before
    "end_npt": "2025-07-18T23:00",     # 10 days after
    "moments": [
        {"t": "2025-07-07T21:25:00Z", "plant": "rasuwagadhi", "kind": "glof",
         "title": "Flood wave hits Timure",
         "detail": "The Timure gauge rose about 3.5 m at around 03:10 to 03:15 NPT. Syabrubesi, 13 km downstream, rose about 3.65 m by 03:30.",
         "source": "Nepali Times, 8 Jul 2025; The Himalayan Times, 10 Jul 2025"},
        {"t": "2025-07-07T23:15:00Z", "plant": "trishuli", "kind": "glof",
         "title": "Flood reaches Betrawati",
         "detail": "The flood reached Betrawati by about 05:00 NPT. Rasuwagadhi, Trishuli 3A and Trishuli were among the plants damaged; about 230 MW was knocked out.",
         "source": "Nepali Times, 8 Jul 2025"},
    ],
    "summary": ("A supraglacial lake on the Purepu glacier in Tibet drained into the Lhende river. NDRRMA said the flood "
                "was not caused by rain: satellite data showed no rainfall upstream from 4 to 7 July."),
    "sources": [
        {"name": "The Himalayan Times, 10 Jul 2025", "url": "https://thehimalayantimes.com/environment/glof-confirmed-as-the-reason-for-rasuwa-flood"},
        {"name": "Nepali Times, 8 Jul 2025", "url": "https://nepalitimes.com/rasuwa-flood-likely-a-glof"},
    ],
}


def main():
    t0 = pd.Timestamp(EVENT["start_npt"]) - pd.Timedelta(hours=5, minutes=45)   # NPT -> UTC
    t1 = pd.Timestamp(EVENT["end_npt"]) - pd.Timedelta(hours=5, minutes=45)
    t0, t1 = t0.ceil("h"), t1.ceil("h")  # data is hourly on the UTC hour (:45 NPT)
    o = pd.read_parquet(ART / "oof_predictions.parquet")
    o = o[(o.time >= t0) & (o.time <= t1)]
    h = pd.read_parquet(ROOT / "data/historical_weather.parquet")
    h = lag_hourly_discharge(h[(h.time >= t0 - pd.Timedelta(hours=48)) & (h.time <= t1)])  # what the model saw: yesterday's GloFAS
    h = h[h.time >= t0 - pd.Timedelta(hours=24)]
    times = pd.date_range(t0, t1, freq="h")
    plants = {}
    for pid, g in o.groupby("plant_id"):
        g = g.set_index("time").reindex(times)
        w = h[h.plant_id == pid].set_index("time").sort_index()
        r24 = w["precip_mm"].fillna(0).rolling(24, min_periods=1).sum().reindex(times)
        q = w["discharge_m3s"].ffill().reindex(times)
        r = lambda s, nd: [None if pd.isna(x) else round(float(x), nd) for x in s]
        plants[pid] = {"f": r(g["flood_nowcast_cal"], 3), "l": r(g["landslide_72h_cal"], 3),
                       "r24": r(r24, 1), "q": r(q, 1), "qr": r(g["discharge_ratio_p95"], 2),
                       "idr": r(g["precip_id_ratio"], 2)}
    out = {"event": EVENT, "t0": t0.tz_localize("UTC").isoformat(), "step_h": 1, "n": len(times),
           "plants": plants,
           "note": "Scores are out-of-sample (leave-one-year-out): the models that scored 2025 never saw 2025."}
    path = ROOT / "frontend/mockup/timeline.json"
    path.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    ov = {p: max(max(x or 0 for x in v["f"]), max(x or 0 for x in v["l"])) for p, v in plants.items()}
    print("wrote", path, path.stat().st_size // 1024, "KB,", len(times), "hours,", len(plants), "plants")
    print("peak overall:", {k: round(v, 2) for k, v in sorted(ov.items(), key=lambda kv: -kv[1])})


if __name__ == "__main__":
    main()
