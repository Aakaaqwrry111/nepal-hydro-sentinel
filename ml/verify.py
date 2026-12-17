"""Post-training checks. Usage: python ml/verify.py   (exit code 1 on failure)
1. artifacts load and match contracts/features.json
2. sliders never lower risk (rain x1..x4, discharge +0..+300%, soil override up) on every plant's replay state
3. a predict() response has the PredictResponse fields, top-3 drivers per hazard
"""
import json
import sys

from inference import ART, Engine

eng = Engine()
F = json.loads((ART / "fallback_features.json").read_text())
bad = []
for pid, f in F.items():
    prev = None
    for m in (1, 1.5, 2, 3, 4):
        s = eng.predict(pid, f, {"rainfall_multiplier": m, "discharge_spike_pct": (m - 1) * 100})["simulated"]
        cur = (s["flood_nowcast"]["score"], s["landslide_72h"]["score"])
        if prev and (cur[0] < prev[0] - 1e-9 or cur[1] < prev[1] - 1e-9):
            bad.append((pid, m, prev, cur))
        prev = cur
    lo = eng.predict(pid, f, {"soil_moisture_override": 0.1})["simulated"]
    hi = eng.predict(pid, f, {"soil_moisture_override": 0.5})["simulated"]
    for h in ("flood_nowcast", "landslide_72h"):
        if hi[h]["score"] < lo[h]["score"] - 1e-9:
            bad.append((pid, "soil", h, lo[h]["score"], hi[h]["score"]))
print("monotonicity violations:", len(bad), bad[:5])

pid = next(iter(F))
p = eng.predict(pid, F[pid], {"rainfall_multiplier": 2.5, "discharge_spike_pct": 80})
need = {"shocks_applied", "features", "baseline", "simulated", "drivers"}
assert need <= set(p), set(p)
assert all(len(v) == 3 for v in p["drivers"].values()), p["drivers"]
print("model version", eng.version)
print("sample", pid, json.dumps({"baseline": p["baseline"], "simulated": p["simulated"],
                                  "drivers": p["drivers"]}, indent=1))
sys.exit(1 if bad else 0)
