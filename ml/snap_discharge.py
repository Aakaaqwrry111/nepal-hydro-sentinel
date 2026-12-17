"""Snap each main-stem plant to the GloFAS river cell that actually carries its river.
Why: GloFAS is a ~0.05 deg grid. The dam's exact lat/lon often falls in a side-stream cell (Trishuli median came out
0.7 m3/s, Kaligandaki A 11 m3/s; both rivers carry hundreds). Standard fix: search a window around the dam and take
the cell with the largest median discharge, which is the main stem.
Small-stream plants (Chilime, Kulekhani, Khimti, Solu Khola) keep their own cell: the biggest nearby cell would be a
different, larger river.
Writes glofas_lat/glofas_lon/glofas_median_m3s into data/plants_nepal.json and re-downloads discharge into
data/_raw2 + data/historical_weather.parquet.
Usage: python ml/snap_discharge.py
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from fetch_data import FLOOD, get

ROOT = Path(__file__).resolve().parents[1]
KEEP_OWN_CELL = {"chilime", "kulekhani_i", "khimti_i", "solu_dudhkoshi"}
STEP, HALF = 0.05, 1  # 3x3 window, +/-1 GloFAS cell (~5.5 km). A 5x5 window jumped past confluences (Marsyangdi).


def main():
    pj = ROOT / "data/plants_nepal.json"
    meta = json.loads(pj.read_text())
    done = ROOT / "data/_raw2/_snapped.json"
    snapped = json.loads(done.read_text()) if done.exists() else {}
    for p in meta["plants"]:
        if p["id"] in snapped and snapped[p["id"]].get("window") == HALF:
            p.update({k: v for k, v in snapped[p["id"]].items() if k != "window"}); continue
        if p["id"] in KEEP_OWN_CELL:
            cand = [(p["lat"], p["lon"])]
        else:
            cand = [(round(p["lat"] + i * STEP, 4), round(p["lon"] + j * STEP, 4))
                    for i in range(-HALF, HALF + 1) for j in range(-HALF, HALF + 1)]
        j = get(FLOOD, dict(latitude=",".join(str(a) for a, _ in cand), longitude=",".join(str(b) for _, b in cand),
                            daily="river_discharge", start_date="2022-01-01", end_date="2023-12-31"))  # 2 yrs: enough to rank cells, light on quota
        js = j if isinstance(j, list) else [j]
        med = [float(np.nanmedian(np.array(x["daily"]["river_discharge"], dtype=float))) for x in js]
        k = int(np.nanargmax(med))
        own = med[len(cand) // 2] if len(cand) > 1 else med[0]
        p["glofas_lat"], p["glofas_lon"] = cand[k]
        p["glofas_median_m3s"] = round(med[k], 1)
        print(f"{p['id']:20s} own-cell median {own:8.1f} -> snapped {med[k]:8.1f} at {cand[k]}", flush=True)
        snapped[p["id"]] = {"glofas_lat": cand[k][0], "glofas_lon": cand[k][1], "glofas_median_m3s": round(med[k], 1), "window": HALF}
        done.write_text(json.dumps(snapped, indent=1))
        time.sleep(1)
    meta["_meta"]["glofas_note"] = ("glofas_lat/lon = GloFAS cell used for discharge (main-stem snap within +/-1 GloFAS cell (0.05 deg); "
                                     "small-stream plants keep their own cell). See ml/snap_discharge.py.")
    pj.write_text(json.dumps(meta, indent=2, ensure_ascii=False))

    # re-download discharge 2014-2026 from the snapped cells and rebuild the parquet
    parts = []
    for p in meta["plants"]:
        f = ROOT / "data/_raw2" / f"{p['id']}.parquet"
        w = pd.read_parquet(f)
        cell = [p["glofas_lat"], p["glofas_lon"]]
        if snapped[p["id"]].get("q_cell") == cell:
            parts.append(w); print("discharge cached", p["id"], flush=True); continue
        jj = get(FLOOD, dict(latitude=p["glofas_lat"], longitude=p["glofas_lon"], daily="river_discharge",
                             start_date=str(w.time.min().date()), end_date=str(w.time.max().date())))
        q = pd.DataFrame({"day": pd.to_datetime(jj["daily"]["time"]), "discharge_m3s": jj["daily"]["river_discharge"]})
        w = w.drop(columns="discharge_m3s")
        w["day"] = w["time"].dt.floor("D")
        w = w.merge(q, on="day", how="left").drop(columns="day")
        w.to_parquet(f)
        snapped[p["id"]]["q_cell"] = cell
        done.write_text(json.dumps(snapped, indent=1))
        print("discharge refetched", p["id"], round(float(w.discharge_m3s.median()), 1), flush=True)
        parts.append(w)
        time.sleep(1)
    alldf = pd.concat(parts, ignore_index=True)
    alldf.to_parquet(ROOT / "data/historical_weather.parquet")
    print(alldf.shape, "missing discharge:", round(float(alldf.discharge_m3s.isna().mean()), 4))


if __name__ == "__main__":
    main()
