"""Export everything the offline frontend mockup needs into frontend/mockup/data.json.
Usage: cd ml && python export_demo_data.py
Contents: replay snapshot (plants, baseline features, 72h history), a precomputed What-If grid per plant
(rain x discharge-spike x soil override -> calibrated scores + top-3 SHAP drivers per hazard), feature labels,
model metrics and the real-event backtest. The mockup interpolates the grid, so sliders need no backend.
The real backend replaces the grid with Engine.predict() calls (same numbers at the grid points).
"""
import json

from inference import ART, FEATS, ROOT, Engine
from live import KIDX, KEYS, RAIN, SOIL, SPIKE, base_features, build_grid


def main():
    eng = Engine()
    F = json.loads((ART / "fallback_features.json").read_text())
    plants = json.loads((ART / "fallback_plants.json").read_text())
    keys, kidx = KEYS, KIDX
    grid = build_grid(eng, F)
    print("grid built for", len(grid), "plants", flush=True)

    m = json.loads((ART / "metrics.json").read_text())
    bt = json.loads((ART / "backtest.json").read_text())
    summary = {n: {"pr_auc": m["models"][n]["oof"]["pr_auc"], "roc_auc": m["models"][n]["oof"]["roc_auc"],
                   "baselines": m["models"][n]["baselines"], "onset": m["models"][n]["onset_only"],
                   "brier": m["models"][n]["brier_calibrated"], "brier_clim": m["models"][n]["brier_climatology"]}
               for n in m["models"]}
    data = {
        "version": "0.2.0",
        "replay_as_of": plants["replay_as_of"],
        "axes": {"rain": RAIN, "spike": SPIKE, "soil": SOIL},
        "featKeys": keys,
        "featMeta": {k: {"label": v["label"], "unit": v["unit"]} for k, v in FEATS["features"].items()},
        "plants": plants["plants"],
        "baseFeatures": {pid: base_features(f) for pid, f in F.items()},
        "history": {pid: json.loads((ART / "fallback_history" / f"{pid}.json").read_text())["points"] for pid in F},
        "grid": grid,
        "metrics": summary,
        "ablations": m.get("ablations", {}),
        "backtest": [{k: b[k] for k in ("date", "plant", "what", "kind", "flood_nowcast", "landslide_72h") if k in b} for b in bt],
    }
    out = ROOT / "frontend/mockup"
    out.mkdir(parents=True, exist_ok=True)
    (out / "data.json").write_text(json.dumps(data, separators=(",", ":")))
    print("wrote", (out / "data.json").stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
