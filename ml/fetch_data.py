"""Download hourly weather + daily GloFAS discharge for every plant (v2).
Usage:
  python ml/fetch_data.py [--start 2014-01-01] [--end 2026-12-01]     # training history
  from ml.fetch_data import fetch_live; fetch_live(plant)               # last 14 days, same columns (backend)
Output: data/historical_weather.parquet (one row per plant-hour)
Cols: plant_id, time, precip_mm, precip_reg_mm, soil_moisture_0_7cm, soil_moisture_7_28cm, temp_2m_c, discharge_m3s
precip_reg_mm = mean hourly rain of the plant cell + 4 neighbours at +/-0.25 deg (~ERA5 grid spacing), a
catchment-scale signal: floods at an intake are driven by basin rain, not the rain on the dam itself.
Free Open-Meteo limits: 600 weighted calls/min, 5000/h, 10000/day. Fetch is resumable (cache in data/_raw2/).
"""
import argparse
import json
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
FORECAST = "https://api.open-meteo.com/v1/forecast"
FLOOD = "https://flood-api.open-meteo.com/v1/flood"
HOURLY = "precipitation,soil_moisture_0_to_7cm,soil_moisture_7_to_28cm,temperature_2m"
NEIGH = [(0.25, 0), (-0.25, 0), (0, 0.25), (0, -0.25)]


def get(url, params, tries=10, timeout=120, backoff=20):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=timeout)
            if r.status_code == 429:
                print("  429, backing off", backoff * (i + 1), "s", flush=True)
                time.sleep(backoff * (i + 1))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(min(5, backoff) * (i + 1))
    raise RuntimeError(f"gave up on {url}")


def _main_frame(h):
    return pd.DataFrame({
        "time": pd.to_datetime(h["time"]),
        "precip_mm": h["precipitation"],
        "soil_moisture_0_7cm": h["soil_moisture_0_to_7cm"],
        "soil_moisture_7_28cm": h["soil_moisture_7_to_28cm"],
        "temp_2m_c": h["temperature_2m"],
    })


def _regional(url, p, extra, **kw):
    lats = ",".join(f"{p['lat'] + dy:.4f}" for dy, _ in NEIGH)
    lons = ",".join(f"{p['lon'] + dx:.4f}" for _, dx in NEIGH)
    j = get(url, dict(latitude=lats, longitude=lons, hourly="precipitation", timezone="UTC", **extra), **kw)
    js = j if isinstance(j, list) else [j]
    t = pd.to_datetime(js[0]["hourly"]["time"])
    s = sum(pd.Series(x["hourly"]["precipitation"], index=t).fillna(0) for x in js)
    return s, len(js)


def _discharge(p, extra, **kw):
    lat, lon = p.get("glofas_lat", p["lat"]), p.get("glofas_lon", p["lon"])  # snapped main-stem cell (snap_discharge.py)
    f = get(FLOOD, dict(latitude=lat, longitude=lon, daily="river_discharge", **extra), **kw)
    return pd.DataFrame({"day": pd.to_datetime(f["daily"]["time"]), "discharge_m3s": f["daily"]["river_discharge"]})


# Leak-safe convention (ml/eval rung D): GloFAS gives one value per UTC day. Day D's value is used only from
# D+1 00:00 UTC, so no feature at hour t on day D can see day D's own (partly future) value. Training, the offline
# fallback, the timeline export and the live backend all go through these two helpers.
DISCHARGE_LAG_DAYS = 1


def lag_discharge(q: pd.DataFrame, days: int = DISCHARGE_LAG_DAYS) -> pd.DataFrame:
    """Daily table (day, discharge_m3s) -> the same values, each moved `days` later."""
    q = q.copy()
    q["day"] = q["day"] + pd.Timedelta(days=days)
    return q


def lag_hourly_discharge(df: pd.DataFrame, days: int = DISCHARGE_LAG_DAYS) -> pd.DataFrame:
    """Hourly frame whose discharge is the daily value copied over its UTC day (as _assemble builds it) -> copy
    where hour t of day D carries day D-days' value. Per plant; the first `days` days become NaN."""
    out = df.copy()
    day = out["time"].dt.floor("D")
    for pid, idx in out.groupby("plant_id", sort=False).groups.items():
        d = day.loc[idx]
        q = pd.DataFrame({"day": d.values, "discharge_m3s": out.loc[idx, "discharge_m3s"].values})
        assert (q.groupby("day")["discharge_m3s"].nunique() <= 1).all(), f"{pid}: discharge not constant within a day"
        ql = lag_discharge(q.groupby("day", as_index=False).first(), days).set_index("day")["discharge_m3s"]
        out.loc[idx, "discharge_m3s"] = d.map(ql).values
    return out


def _attach_discharge(w, q):
    """Hourly frame + daily table -> discharge column (daily value copied over its UTC day)."""
    w = w.copy()
    w["day"] = w["time"].dt.floor("D")
    return w.merge(q, on="day", how="left").drop(columns="day")


def _assemble(pid, w, reg_sum, n_reg, q):
    w = w.copy()
    w["precip_reg_mm"] = ((w.set_index("time")["precip_mm"].fillna(0) + reg_sum.reindex(w["time"]).fillna(0).values)
                          / (n_reg + 1)).values
    w = _attach_discharge(w, q)  # daily -> hourly (same value all day)
    w.insert(0, "plant_id", pid)
    cols = ["plant_id", "time", "precip_mm", "precip_reg_mm", "soil_moisture_0_7cm", "soil_moisture_7_28cm",
            "temp_2m_c", "discharge_m3s"]
    return w[cols]


def fetch_plant(p, start, end):
    old = ROOT / "data/_raw" / f"{p['id']}.parquet"   # v1 cache (2021+), reused to save API quota
    frames, fetch_from = [], start
    if old.exists():
        o = pd.read_parquet(old)
        o = o[(o.time >= "2021-01-01") & (o.time <= f"{end} 23:00")]
        frames.append(o.drop(columns=["plant_id", "discharge_m3s"], errors="ignore"))
        old_start = "2021-01-01"
    else:
        old_start = None
    if old_start is None or start < old_start:
        stop = (pd.Timestamp(old_start) - pd.Timedelta(days=1)).strftime("%Y-%m-%d") if old_start else end
        j = get(ARCHIVE, dict(latitude=p["lat"], longitude=p["lon"], start_date=fetch_from, end_date=stop,
                              hourly=HOURLY, timezone="UTC"))
        frames.insert(0, _main_frame(j["hourly"]))
    w = pd.concat(frames, ignore_index=True).drop_duplicates("time").sort_values("time")
    reg, n = _regional(ARCHIVE, p, dict(start_date=start, end_date=end))
    q = _discharge(p, dict(start_date=start, end_date=end))
    return _assemble(p["id"], w, reg, n, q)


def fetch_live(p, past_days=14):
    """Backend live path: same columns as training, from the forecast API (past + next 2 days).
    Short retries (a web request is waiting). 'Past' hours are the weather model's own analysis, not gauge data."""
    kw = dict(tries=3, timeout=30, backoff=3)
    extra = dict(past_days=past_days, forecast_days=2)
    j = get(FORECAST, dict(latitude=p["lat"], longitude=p["lon"], hourly=HOURLY, timezone="UTC", **extra), **kw)
    w = _main_frame(j["hourly"])
    reg, n = _regional(FORECAST, p, extra, **kw)
    q = _discharge(p, dict(past_days=past_days + 7, forecast_days=2), **kw)
    return assemble_live(p["id"], w, reg, n, q, pd.Timestamp.now("UTC").tz_localize(None))


def assemble_live(pid, w, reg_sum, n_reg, q_daily, now):
    """Network-free half of fetch_live (the parity test feeds it stored data). q_daily is UNLAGGED GloFAS
    (day, discharge_m3s); the one-day shift happens here, so hour t of day D carries day D-1's value."""
    df = _assemble(pid, w, reg_sum, n_reg, lag_discharge(q_daily))
    df = df[df.time <= now].reset_index(drop=True)
    df.attrs["discharge_lag_days"] = DISCHARGE_LAG_DAYS
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2014-01-01")
    ap.add_argument("--end", default="2026-12-01")
    a = ap.parse_args()
    plants = json.loads((ROOT / "data/plants_nepal.json").read_text())["plants"]
    cache = ROOT / "data/_raw2"
    cache.mkdir(parents=True, exist_ok=True)
    out = []
    for p in plants:
        f = cache / f"{p['id']}.parquet"
        if f.exists():
            print("cached", p["id"], flush=True); out.append(pd.read_parquet(f)); continue
        print("fetching", p["id"], flush=True)
        df = fetch_plant(p, a.start, a.end)
        df.to_parquet(f); out.append(df)
        time.sleep(2)
    alldf = pd.concat(out, ignore_index=True)
    alldf.to_parquet(ROOT / "data/historical_weather.parquet")
    print(alldf.shape, alldf.time.min(), alldf.time.max())
    print(alldf.isna().mean().round(4).to_dict())


if __name__ == "__main__":
    main()
