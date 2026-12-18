# API Contract v0.1.0

Source of truth: `contracts/features.json` (feature names/order, risk bands), `backend/schemas.py`, `frontend/src/types/api.ts`. Any field change: bump `CONTRACT_VERSION` in both schema files and post in team chat.

## Endpoints

| Method | Path | Returns | Owner |
|---|---|---|---|
| GET | `/api/health` | `{status, data_mode, model_version, contract_version}` | M2 |
| GET | `/api/plants` | `PlantsResponse` | M2 |
| GET | `/api/plants/{plant_id}/history?hours=72` | `HistoryResponse` | M2 (**NEW**, for drawer charts) |
| POST | `/api/predict` | `PredictResponse` | M2 (model from M1) |

Errors return `ErrorResponse` with HTTP 404 (`PLANT_NOT_FOUND`), 422 (`BAD_REQUEST`), 503 (`MODEL_UNAVAILABLE`). `UPSTREAM_TIMEOUT` should almost never surface: the backend falls back to cache and sets `data_mode: "cached"`.

## Risk bands (same in Python and TS)

| Score | Level | Color |
|---|---|---|
| < 0.25 | LOW | #16a34a |
| 0.25 to 0.50 | MODERATE | #eab308 |
| 0.50 to 0.75 | HIGH | #f97316 |
| ≥ 0.75 | CRITICAL | #dc2626 |

`overall_level` = worse of `flood_nowcast` and `landslide_72h`. M3 can retune the cutoffs; change `risk_level()` in both files.

## Shock semantics (backend `apply_shocks()`, M1 must use the same in any offline eval)

- `rainfall_multiplier`: multiply every `precip_*` feature.
- `discharge_spike_pct`: `discharge_m3s *= 1 + pct/100`; `discharge_change_1d_pct += pct`; recompute `discharge_ratio_p95`.
- `soil_moisture_override`: replace both `soil_moisture_0_7cm` and `soil_moisture_7_28cm`.
- Static terrain features are never shocked.

## ML artifact handoff (M1 → M2)

`ml/artifacts/` must contain:
- `flood_nowcast.joblib`, `landslide_72h.joblib`: models exposing `predict_proba`, trained on the exact feature order in `features.json`.
- `p95_discharge.json`: `{plant_id: p95_m3s}`, needed to compute `discharge_ratio_p95` at inference.
- `fallback_plants.json`: a valid `PlantsResponse` with `data_mode: "cached"`.
- `fallback_history/{plant_id}.json`: a valid `HistoryResponse` per plant.

SHAP: compute with `shap.TreeExplainer(model)` at request time (fast for LightGBM). No need to pickle the explainer.

## Data caveat (put this in the pitch)

GloFAS discharge from `flood-api.open-meteo.com` is **daily**. The 1-6h nowcast is driven mainly by hourly rainfall; discharge is forward-filled daily context. Say so before a judge asks.

## Example: `POST /api/predict`

Request:
```json
{ "plant_id": "upper_tamakoshi", "shocks": { "rainfall_multiplier": 2.5, "discharge_spike_pct": 80 } }
```

Response (values illustrative only):
```json
{
  "contract_version": "0.1.0",
  "plant_id": "upper_tamakoshi",
  "generated_at": "2026-12-14T16:30:00Z",
  "data_mode": "live",
  "shocks_applied": { "rainfall_multiplier": 2.5, "discharge_spike_pct": 80, "soil_moisture_override": null },
  "features": { "precip_1h_mm": 0.0, "precip_24h_mm": 0.0, "discharge_m3s": 0.0, "...": 0.0 },
  "baseline":  { "flood_nowcast": { "score": 0.12, "level": "LOW", "horizon": "1-6h" },
                 "landslide_72h": { "score": 0.20, "level": "LOW", "horizon": "24-72h" }, "overall_level": "LOW" },
  "simulated": { "flood_nowcast": { "score": 0.81, "level": "CRITICAL", "horizon": "1-6h" },
                 "landslide_72h": { "score": 0.47, "level": "MODERATE", "horizon": "24-72h" }, "overall_level": "CRITICAL" },
  "drivers": {
    "flood_nowcast": [
      { "feature": "discharge_ratio_p95", "label": "Discharge vs plant's 95th pct", "value": 1.6, "unit": "x", "shap": 0.31, "direction": "up" }
    ],
    "landslide_72h": []
  },
  "actions": [
    { "code": "SPILLWAY_PREOPEN", "hazard": "flood_nowcast", "priority": "EMERGENCY",
      "title_en": "Pre-open spillway gates", "title_ne": null,
      "detail_en": "Placeholder, M3 writes the real protocol.", "detail_ne": null }
  ]
}
```

## ML status (DONE, v0.2.0, see ml/MODEL_CARD.md)

Run from `ml/`: `python fetch_data.py` (2014-2026, resumable cache in `data/_raw2/`), `python extend_history.py --start 2006-01-01` (adds 2006-2013 plus recent days), `python snap_discharge.py`, `python train_model.py` (~15 min on 4 CPUs, needs ~6 GB RAM), `python make_fallback.py`, `python verify.py`.
Backend: `from ml.inference import Engine` then `Engine().predict(plant_id, feature_dict, shocks)`. It returns `shocks_applied, features, baseline, simulated, drivers`. Backend adds `plant_id, generated_at, data_mode, contract_version, actions`.
Live features: `fetch_data.fetch_live(plant)` then `train_model.build_features(df, p95[plant_id])`, take the last row. Never reimplement either. Live needs 5 rain points per plant (catchment rain) and the snapped `glofas_lat/glofas_lon` for discharge.
Scores are **calibrated probabilities** (smooth Platt on leave-one-year-out predictions, isotonic kept as fallback). Monotone: 0 slider violations over 15 plants.
Feature lists changed (contracts/features.json v0.2.0). Driver `feature` keys can now be `precip_reg_*`, `precip_api14d_mm`, `precip_id_ratio`, `discharge_change_3d_pct`, `doy_sin` (label "Season (monsoon timing)"). The frontend only shows `label`, so nothing breaks.
`data/plants_nepal.json` gained `glofas_lat`, `glofas_lon`, `glofas_median_m3s` (optional in schemas). `PlantsResponse` gained optional `replay_as_of`.

## Frontend mockup (clickable, offline)

`frontend/mockup/sentinel.html` is a single file (818 KB) you can open in any browser. Map-first layout: Leaflet map, risk layers (Overall / Flood / Landslide), a top-5 ranking, a plant drawer (risk, SHAP "why", 72 h chart, What-If sliders, draft operator briefing) and an "Ask Sentinel" chat with scripted commands. It runs on `data.json`, which holds the replay plus a precomputed What-If grid, so no backend is needed.
Rebuild: `cd ml && python export_demo_data.py && cd ../frontend/mockup && python build.py` (needs `assets/` with leaflet.js/css and `npl_ADM0/ADM1.min.json`, already in the folder). Source parts are in `frontend/mockup/src/`.
For the real React app: reuse `src/app.js` (scoring, drawer) and `src/chat.js` (intents) as the logic reference, replace `score()` with `POST /api/predict`, and replace `D.plants` with `GET /api/plants`. No map tiles are used on purpose (the free CARTO tiles now need an API key); the Nepal outline works with Wi-Fi off.
Calibration changed to smooth Platt: run `python ml/smooth_calibrator.py` once after any retrain made before this change; `train_model.py` now does it automatically.

## DEMO MODE (read this, M2 + M3)

It's December: live rain is 0 and "3x rain" of 0 is still 0. Default the demo to the cached replay of **Sept 27 2024, 12:00 UTC**, the flood that damaged 22 hydropower plants (NDRRMA). Label it "Replay: Sept 27 2024 floods". Offer a Live toggle.
At replay: Kulekhani I and Kaligandaki A are CRITICAL; most central plants are MODERATE to HIGH; Arun III and Middle Marsyangdi are LOW.
The replay is in-sample (the final model saw 2024). For honesty, quote the out-of-sample backtest in MODEL_CARD.md.

## Honest limits (say these first in the pitch)

- Proxy labels, not recorded damage. Landslide label = Dahal & Hasegawa (2008) Nepal threshold, a defensible physical anchor.
- Flood onset PR-AUC is 0.143 vs 0.077 for the persistence baseline (leak-safe rung D; see MODEL_CARD.md). Landslide modestly beats the threshold rule it's built on.
- Backtest: caught Kulekhani on Sept 27 2024 (flood 0.68 HIGH, landslide 0.999, same day, no lead). Missed Upper Tamakoshi the same day (flood 0.27); ERA5's 25 km rain smooths cloudbursts. GLOFs (2016, 2025) are missed by design; they aren't rain-driven, which is the pitch for the GLOF simulator.
- Discharge is daily GloFAS; the "1-6h" horizon is really next-day resolution.

## Open items

- [x] Backend DONE: `backend/main.py` (FastAPI) serves `/api/health`, `/api/plants`, `/api/plants/{id}/history`, `/api/predict` (all take `?mode=live|replay`), plus `/api/bundle` (dashboard data incl. What-If grid) and `/api/live/refresh`. Live = `ml/live.py` (Open-Meteo forecast + GloFAS, cached 30 min, pre-fetched in the background). Falls back to the replay per contract. Run steps: RUN_LOCAL.md.
- [x] Dashboard has a Replay / Live toggle and shows the data time in the header. Served at http://localhost:8000.
- [x] SHAP now comes from xgboost's built-in TreeSHAP (`Engine.contribs`), identical to shap.TreeExplainer on all 7,200 grid points; the `shap` package is no longer needed.
- [ ] M3: review the Nepali action text in `backend/actions.py` and `frontend/mockup/src/agents.js`.
- [ ] M3: verify `marsyangdi` coordinates (low confidence) and `arun_iii` status.
- [ ] M3: fill `glof_exposed` where null; write action protocols (EN + NE) keyed by `code`. Backend needs an `actions` table: code, hazard, priority, trigger level, EN/NE text.
- [ ] M3: confirm risk band cutoffs.
