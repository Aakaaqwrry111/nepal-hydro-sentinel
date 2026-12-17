# Run Nepal Hydro Sentinel on your laptop

You need Python 3.11 or newer and internet for Live mode. Replay mode needs neither.

## 1. Install (once)

Open a terminal in the project folder (the one that holds `backend/`, `ml/`, `data/`, `frontend/`):

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Start the backend

```bash
uvicorn backend.main:app --port 8000
```

Open **http://localhost:8000**. That's the dashboard, served by the backend.

- **Replay** (default): 27 Sep 2024 floods. Works offline.
- **Live**: click it in the header. Current Open-Meteo weather + GloFAS river flow for all 15 plants, scored by the same models. The backend pre-fetches it in the background about 15 to 40 seconds after startup, then refreshes every 30 minutes. The dashboard re-checks every 15 minutes, and **Refresh** forces a new fetch.
- **Timeline**: hour-by-hour playback of the 8 Jul 2025 Bhotekoshi GLOF (28 Jun to 18 Jul 2025 NPT), using out-of-sample scores. It pauses at the flood moments, and agents log what they'd have flagged. Works offline. To replay another event, edit `EVENT` in `ml/export_timeline.py`, run it, then `python frontend/mockup/build.py`.
- Sliders, agents, patrol, chat and alerts all work in Replay and Live. In the Timeline, sliders are off (they need the full feature set for each hour).

Tip: `http://localhost:8000/?mode=live` opens straight into Live.

## 3. Check it's working

| URL | What you should see |
|---|---|
| http://localhost:8000/api/health | `"status": "ok"`, and `"live": {"ready": true}` once live data is in |
| http://localhost:8000/api/plants?mode=live | 15 plants with `"data_mode": "live"` |
| http://localhost:8000/docs | Interactive API docs (FastAPI) |

## API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/health` | Status, model version, live cache state and any fetch errors |
| GET | `/api/plants?mode=live\|replay` | `PlantsResponse`. Live failure falls back to replay with `data_mode: "cached"` |
| GET | `/api/plants/{id}/history?hours=72&mode=` | `HistoryResponse` |
| POST | `/api/predict?mode=` | Body `{"plant_id": "...", "shocks": {...}}`. Returns scores, SHAP drivers, EN + NE actions |
| GET | `/api/bundle?mode=live\|replay` | Everything the dashboard swaps in. Live failure returns 503 with the reason |
| POST | `/api/live/refresh` | Force a new live fetch |

Settings (environment variables): `SENTINEL_LIVE_TTL_MIN` (default 30), `SENTINEL_FETCH_WORKERS` (default 4), `SENTINEL_WARM=0` to skip background pre-fetching.

## If something goes wrong

- **"Live mode isn't available: Can't reach the backend"**: the backend isn't running, or you opened `sentinel.html` as a file. Start step 2 and use http://localhost:8000.
- **503 on Live**: the backend is up but Open-Meteo or GloFAS didn't answer (no internet, or the free API's rate limit). Wait a minute and press Live again. Replay keeps working.
- **Model won't load** (pickle or version error): `pip install -U xgboost scikit-learn`. The models were saved with xgboost 3.4 and scikit-learn 1.10.
- **Port busy**: `uvicorn backend.main:app --port 8001`, then open http://localhost:8001.

## What Live means (say this to judges)

- In December, every plant shows LOW. That's correct: it's the dry season.
- "Past" hours come from the weather model's own analysis (Open-Meteo forecast API), not rain gauges. The models were trained on ERA5 reanalysis, so live inputs are close but not identical.
- River flow is daily GloFAS, so the 1 to 6 h flood horizon is really next-day resolution.
- GLOFs are not rain-driven. The models can't see them coming in Live mode either. Use the GLOF surge slider.

## Rebuild after code changes

```bash
cd ml && python export_demo_data.py && cd ..        # only if models or replay data changed
python frontend/mockup/build.py                      # after editing frontend/mockup/src/*
python ml/verify.py                                  # sanity checks (monotone sliders, response shape)
```
