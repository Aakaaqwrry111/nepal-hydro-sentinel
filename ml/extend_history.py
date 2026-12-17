"""Extend data/historical_weather.parquet backwards (and forwards) without re-downloading what we have.
Usage: python ml/extend_history.py [--start 2006-01-01] [--end 2026-12-11]

For each plant it fetches the missing head (start .. day before the current first row) and tail (day after the
current last row .. end) with the SAME code path as fetch_data.py: ERA5 hourly (Open-Meteo archive), 5-cell
catchment rain, and GloFAS discharge from the snapped main-stem cell in plants_nepal.json.
Resumable: finished plants are cached in data/_raw3/. Waits out Open-Meteo's hourly quota instead of failing.
"""
import argparse
import json
import time
from pathlib import Path

import pandas as pd

from fetch_data import ARCHIVE, HOURLY, _assemble, _discharge, _main_frame, _regional, get

ROOT = Path(__file__).resolve().parents[1]
COLS = ["plant_id", "time", "precip_mm", "precip_reg_mm", "soil_moisture_0_7cm", "soil_moisture_7_28cm",
        "temp_2m_c", "discharge_m3s"]


def fetch_range(p, start, end):
    j = get(ARCHIVE, dict(latitude=p["lat"], longitude=p["lon"], start_date=start, end_date=end,
                          hourly=HOURLY, timezone="UTC"))
    w = _main_frame(j["hourly"])
    reg, n = _regional(ARCHIVE, p, dict(start_date=start, end_date=end))
    q = _discharge(p, dict(start_date=start, end_date=end))
    return _assemble(p["id"], w, reg, n, q)


def with_quota_retry(fn, *a, waits=14):
    for k in range(waits):
        try:
            return fn(*a)
        except Exception as e:  # mostly 429 "Hourly API request limit exceeded"
            print(f"  fetch failed ({type(e).__name__}: {str(e)[:120]}), waiting 5 min ({k + 1}/{waits})", flush=True)
            time.sleep(300)
    raise RuntimeError("gave up after waiting for the API quota")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2006-01-01")
    ap.add_argument("--end", default="2026-12-11")
    a = ap.parse_args()
    plants = json.loads((ROOT / "data/plants_nepal.json").read_text(encoding="utf-8"))["plants"]
    H = pd.read_parquet(ROOT / "data/historical_weather.parquet")
    cache = ROOT / "data/_raw3"
    cache.mkdir(parents=True, exist_ok=True)
    out = []
    print(f"::steps Download weather 2006 onwards | Train models | Rebuild dashboard", flush=True)
    print("::step 1", flush=True)
    for k, p in enumerate(plants):
        print(f"::progress {round(100 * k / len(plants))}", flush=True)
        f = cache / f"{p['id']}.parquet"
        if f.exists():
            print("cached", p["id"], flush=True)
            out.append(pd.read_parquet(f))
            continue
        g = H[H.plant_id == p["id"]].sort_values("time")
        parts = []
        first, last = g.time.min(), g.time.max()
        head_end = (first.normalize() - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        if a.start <= head_end:
            print(f"fetching {p['id']} {a.start}..{head_end}", flush=True)
            parts.append(with_quota_retry(fetch_range, p, a.start, head_end))
            time.sleep(2)
        body = g[g.time >= first.normalize()] if parts else g
        parts.append(body[COLS])
        tail_start = (last.normalize() + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        if tail_start <= a.end:
            print(f"fetching {p['id']} {tail_start}..{a.end}", flush=True)
            parts.append(with_quota_retry(fetch_range, p, tail_start, a.end))
            time.sleep(2)
        df = (pd.concat(parts, ignore_index=True).drop_duplicates(["plant_id", "time"], keep="last")
              .sort_values("time").reset_index(drop=True))
        df.to_parquet(f)
        out.append(df)
        print(f"  {p['id']}: {df.time.min()} .. {df.time.max()}, {len(df)} rows, "
              f"discharge missing {df.discharge_m3s.isna().mean():.2%}", flush=True)
    alldf = pd.concat(out, ignore_index=True)
    alldf.to_parquet(ROOT / "data/historical_weather.parquet")
    print("::progress 100", flush=True)
    print("historical_weather:", alldf.shape, alldf.time.min(), "..", alldf.time.max(), flush=True)
    print(alldf.isna().mean().round(4).to_dict(), flush=True)


if __name__ == "__main__":
    main()
