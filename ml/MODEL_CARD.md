# Model card: Nepal Hydro Sentinel v0.2.0 (leak-fixed flood model, Dec 2026)

Two monotone gradient-boosted classifiers (XGBoost) with smooth Platt calibration at serve time (isotonic kept as fallback). 15 plants, hourly, 2006-01 to 2026-12-11, 2,750,400 rows.

**What's deployed.**
- `flood_nowcast.joblib`: retrained with `ml/retrain_flood_rungD.py` under the leak-safe "rung D" convention (below). Same `best_cfg` and model defaults/seeds as before. A check fold (2024) refit through the retrain code reproduced the saved rung-D OOF scores with max abs difference 0.
- `landslide_72h.joblib`: unchanged. sha256 `ee7e87ba…a9bf` before and after the retrain.
- `p95_discharge.json`: recomputed on the lagged series. It came out byte-identical to the old file (sha256 `16b8d048…` both times).
- Calibrators are **not nested**: the final isotonic and Platt calibrators are fitted on all years' OOF predictions at once, and the per-year CV calibration used in the tables below is fitted on the other years' OOF scores, which themselves came from models that saw the calibration year.

Sources: `ml/eval/ladder_cde.json`, `ml/eval/backtest_rung_D.json`, `ml/eval/alert_tables_rungD.json`, `ml/artifacts/metrics.json`, `ml/artifacts/backtest.json`.

## Data
- Open-Meteo archive (ERA5/ERA5-Land): hourly rain, soil moisture (0-7, 7-28 cm), temperature. Plant cell + 4 neighbours at ±0.25° for catchment rain.
- GloFAS daily discharge (flood-api.open-meteo.com), **snapped to the main-stem river cell** within ±1 cell for 11 main-river plants (`snap_discharge.py`). Small-stream plants (Chilime, Kulekhani, Khimti, Solu) keep their own cell.
- **Discharge is lagged one day everywhere** (`fetch_data.DISCHARGE_LAG_DAYS = 1`): hour t of UTC day D carries day D−1's GloFAS value. Training, the offline fallback, the timeline export and the live backend (`fetch_live` → `assemble_live`) all use the same helpers.

## Labels (proxy; no per-dam disaster log exists)
- **landslide_72h**: rain at the plant crosses the Dahal & Hasegawa (2008) Nepal Himalaya threshold $$I = 73.90\,D^{-0.79}$$ (I mm/h, D h, 6–120 h) within the next 72 h. doi:10.1016/j.geomorph.2008.01.014
- **flood_nowcast**: within the next 48 h, daily discharge reaches the plant's p98, or reaches p90 while rising ≥30% above now. Thresholds come from the training set only; the label uses the true (unlagged) daily series.

## Leakage found and fixed

Audit findings (line numbers refer to the pre-fix `train_model.py` / `fetch_data.py` / `smooth_calibrator.py`):

| # | Finding | Where | Status |
|---|---|---|---|
| 1 | Feature scale p95 computed from all years, including the held-out year | `train_model.py:168` | Fixed (per training set) |
| 2 | Flood label thresholds q90/q98 computed from all years | `train_model.py:104` | Fixed (per training set) |
| 3 | Same-day lookahead: the daily GloFAS value was copied onto all 24 hours of its own UTC day, so a 00:00 row saw the day's (partly future) value | `fetch_data.py:75` | Fixed (one-day lag, train and serve) |
| 4 | Hyperparameters tuned on test years 2016, 2021, 2023, 2024 | `train_model.py:186–205` | Reported separately (17-year figure) |
| 5 | Indirect calibrator leak: calibrators fit on OOF scores from models that saw the calibration year | `train_model.py:149–156`, `smooth_calibrator.py:53–56` | Not fixed; calibrators are not nested |
| 6 | Labels near 31 Dec look into the next year (21,600 rows in Dec 29–31 for 72 h, 14,400 in Dec 30–31 for 48 h; 0 positives there) | label windows | Fixed in CV by masking; masks 0 rows in the final all-years fit |
| – | Rolling features are continuous per plant; `discharge_change` uses past shifts | `build_features` | OK, but the series itself carried finding 3 |

Ladder (each rung adds one fix; flood, leave-one-year-out):

| Rung | Change | PR-AUC | Onset PR-AUC | Persistence PR (onset) | Brier iso / Platt | Rows |
|---|---|---|---|---|---|---|
| A | original | 0.6839 | 0.1146 | 0.6413 (0.0559) | 0.02033 / 0.02044 | 2,750,400 |
| B | per-fold p95 + label thresholds | 0.6981 | 0.1157 | 0.6533 (0.0571) | 0.02015 / 0.02025 | 2,750,400 |
| C | + discharge lagged 1 day | 0.5700 | 0.1409 | 0.4984 (0.0772) | 0.02554 / 0.02566 | 2,750,400 |
| D | + year-boundary rows masked (**deployed convention**) | **0.5713** | **0.1432** | 0.4984 (0.0772) | 0.02562 / 0.02576 | 2,736,000 |
| E | D scored on the 17 untuned years | 0.5261 | 0.1237 | 0.4587 (0.0680) | 0.02395 / 0.02409 | 2,212,560 |

The lag (B → C) was the one fix that mattered: flood PR-AUC 0.698 → 0.570. Landslide PR-AUC was 0.8191 at A and D (no discharge features).

## Validation: leave-one-year-out

| | Flood, rung D (21 years) | Flood, 17 untuned years | Landslide (deployed model, 21 years) |
|---|---|---|---|
| PR-AUC, model | **0.571** | **0.526** | **0.819** |
| PR-AUC, best simple baseline | 0.498 (discharge persistence) | 0.459 | 0.794 (current threshold ratio) |
| PR-AUC, onset only | **0.143** vs 0.077 persistence | 0.124 vs 0.068 | 0.352 vs 0.276 |
| ROC-AUC | 0.949 | 0.943 | 0.977 |
| Brier, isotonic CV vs climatology | **0.0256** vs 0.0403 | 0.0240 (iso) vs 0.0357 | **0.0140** vs 0.0380 |
| Brier, Platt CV (what serve time uses) | 0.0258 | 0.0241 | 0.0141 |
| Positive rate | 4.2% | 3.7% | 4.0% |

Climatology is the Brier of always predicting the base rate on the same rows. The flood figure on rung-D rows is 0.0403; 0.0394 was the climatology on the pre-fix rows (rung A).

## Alert levels (rung D, Platt CV; `ml/eval/alert_tables_rungD.py`)

Alert fires at the level or above:

| Level | Flood precision | Flood recall | Flood alerts | Landslide precision | Landslide recall | Landslide alerts |
|---|---|---|---|---|---|---|
| CRITICAL (≥ 0.75) | 0.8525 | 0.1195 | 16,120 | 0.9898 | 0.5395 | 59,288 |
| HIGH (≥ 0.50) | 0.7414 | 0.3652 | 56,672 | 0.9368 | 0.6033 | 70,048 |
| MODERATE (≥ 0.25) | 0.5518 | 0.5464 | 113,930 | 0.7451 | 0.7204 | 105,157 |

Reliability (mean predicted vs observed):

| Bin | Flood n | Flood pred | Flood obs | Landslide n | Landslide pred | Landslide obs |
|---|---|---|---|---|---|---|
| [0.00, 0.05) | 2,245,709 | 0.0043 | 0.0051 | 2,419,076 | 0.0039 | 0.0042 |
| [0.05, 0.10) | 158,637 | 0.0727 | 0.0746 | 110,092 | 0.0711 | 0.0643 |
| [0.10, 0.25) | 217,724 | 0.1585 | 0.1325 | 94,475 | 0.1564 | 0.1397 |
| [0.25, 0.50) | 57,258 | 0.3524 | 0.3641 | 35,109 | 0.3464 | 0.3627 |
| [0.50, 0.75) | 40,552 | 0.6264 | 0.6972 | 10,760 | 0.6068 | 0.6450 |
| [0.75, 1.00] | 16,120 | 0.8172 | 0.8525 | 59,288 | 0.9774 | 0.9898 |

Landslide alert and reliability rows come from rung D's landslide refit (scores within 0.001 PR-AUC of the deployed model).

## Backtest on real events (`artifacts/backtest.json`: out-of-sample, Platt-CV peak from 3 days before to 1 day after)

Flood from rung D; landslide from the deployed (unchanged) model.

| Event | Plant | Flood peak | Landslide peak | First HIGH | Verdict |
|---|---|---|---|---|---|
| Sept 27 2024 floods | Kulekhani I | **0.680 HIGH** | **0.999 CRITICAL** | flood 27 Sep 00:00 UTC, landslide 08:00 | Caught (same day, no lead) |
| Sept 27 2024 floods | Khimti I | 0.233 | 0.609 HIGH | landslide 27 Sep 20:00 UTC | Flagged late, by landslide only |
| Sept 27 2024 floods | Upper Tamakoshi (damaged) | 0.274 MODERATE | 0.167 | none | Fail (MODERATE only) |
| Jun 17 2023 eastern floods | Arun III (nearby) | 0.456 MODERATE | 0.075 | none | Fail (MODERATE only) |
| Aug 2 2014 Jure landslide | Upper Bhotekoshi (nearby) | 0.199 | 0.043 | none | Missed |
| Jul 5 2016 Bhotekoshi GLOF | Upper Bhotekoshi | 0.268 MODERATE | 0.462 MODERATE | none | Not rain-driven (out of scope) |
| Jul 8 2025 Lhende GLOF | Rasuwagadhi | 0.121 | 0.013 | none | Not rain-driven (out of scope) |

Only Kulekhani reached HIGH on the flood model. Likely reason for Upper Tamakoshi: ERA5's 25 km rain smooths out local cloudbursts.

## Train/serve parity (`ml/eval/test_live_parity.py`)
Three historical timestamps (Kulekhani 2024-09-27 12:00, Rasuwagadhi 2025-07-07 21:00, Upper Bhotekoshi 2016-07-05 12:00 UTC) built through the live path from stored data vs the exact training rows:
- Flood: 15 features × 3 timestamps, all pass (within float32 precision).
- Landslide: 10 of 11 features pass. `precip_api14d_mm` fails at all 3 (diffs 16.9, 6.53, 46.1 mm): it's an exponential sum that starts at the window edge, so the 14-day live window never equals the full-history training value. This skew predates the fix and touches the landslide model only.

## Known limits
- Proxy labels, not recorded damage. ERA5 rain underestimates local peaks; the live feed is forecast-model rain (different bias).
- Discharge is daily and now a day old; the "1–6 h" flood nowcast is really next-day resolution.
- Not re-run under the leak-safe protocol: leave-plant-out (was 0.658 flood / 0.835 landslide) and the flood ablations (kept in `metrics.json` under `ablations_flood_pre_leakfix_not_rerun`). The tuning grid scores in `metrics.json` are also pre-fix.
- `train_model.py` is the pre-fix pipeline and now refuses to run without `--legacy`.
- The demo replay (Sept 27 2024 12:00 UTC) uses the final model trained on all years, so it's in-sample. Quote the backtest table for honesty.
