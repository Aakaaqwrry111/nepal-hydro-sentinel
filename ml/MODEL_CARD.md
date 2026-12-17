# Model card: Nepal Hydro Sentinel v0.2.0

Two monotone gradient-boosted classifiers (XGBoost; LightGBM if libgomp is available) with smooth Platt calibration (isotonic kept as fallback; same Brier, but no flat steps, so What-If sliders move continuously). 15 plants, hourly, 2006-01 to 2026-12-11, 2,750,400 rows. Full numbers: `artifacts/metrics.json`, `artifacts/backtest.json`.

## Data
- Open-Meteo archive (ERA5/ERA5-Land): hourly rain, soil moisture (0-7, 7-28 cm), temperature. Plant cell + 4 neighbours at ±0.25° for catchment rain.
- GloFAS daily discharge (flood-api.open-meteo.com), **snapped to the main-stem river cell** within ±1 cell for 11 main-river plants (`snap_discharge.py`). Before snapping, Trishuli read 0.7 m³/s; after, 57 m³/s. Small-stream plants (Chilime, Kulekhani, Khimti, Solu) keep their own cell.

## Labels (proxy; no per-dam disaster log exists)
- **landslide_72h**: rain at the plant crosses the Dahal & Hasegawa (2008) Nepal Himalaya threshold $$I = 73.90\,D^{-0.79}$$ (I mm/h, D h, 6–120 h) within the next 72 h. Fitted on 193 Nepal landslides. doi:10.1016/j.geomorph.2008.01.014
- **flood_nowcast**: within the next 48 h, daily discharge reaches the plant's p98, or reaches p90 while rising ≥30% above now.

## Validation: leave-one-year-out (each year predicted by a model that never saw it)

| | Flood | Landslide |
|---|---|---|
| PR-AUC, model | **0.684** | **0.819** |
| PR-AUC, best simple baseline | 0.641 (discharge persistence) | 0.794 (current threshold ratio) |
| PR-AUC, onset only (not already in event) | **0.115** vs 0.056 persistence | **0.352** vs 0.276 |
| Brier, calibrated (Platt) vs climatology | 0.0204 vs 0.0394 | 0.0141 vs 0.0380 |
| PR-AUC, leave-plant-out (unseen plants) | 0.658 | 0.835 |
| Positive rate | 4.1% | 4.0% |

What this means: the flood model's real early-warning skill (onset) is ~2.0× the persistence baseline, but absolute onset PR-AUC is low (0.11). The landslide model beats the physics rule it's built on; most of its skill **is** the Dahal & Hasegawa threshold. Both generalise to plants they never saw.

Ablations (mean PR-AUC, 4 held-out monsoon years): catchment rain adds +0.001 to flood (small). Terrain features add only +0.003 to landslide and act as plant IDs, so they're excluded. Removing the D&H threshold ratio costs −0.068.

## Backtest on real events (out-of-sample, smooth-calibrated scores)

| Event | Plant | Flood peak | Landslide peak | Verdict |
|---|---|---|---|---|
| Sept 27 2024 floods | Kulekhani I | **96% CRITICAL** | **99% CRITICAL** | Caught, same day |
| Sept 27 2024 floods | Khimti I | 11% | 61% HIGH | Flagged by landslide model |
| Sept 27 2024 floods | Upper Tamakoshi (damaged) | 10% | 17% | **Missed** |
| Jun 17 2023 eastern floods | Arun III (nearby) | 44% MODERATE | 8% | Partial |
| Aug 2 2014 Jure landslide | Upper Bhotekoshi (nearby) | 17% | 4% | Missed |
| Jul 5 2016 Bhotekoshi GLOF | Upper Bhotekoshi | 22% | 46% | Not rain-driven (out of scope) |
| Jul 8 2025 Lhende GLOF | Rasuwagadhi | 7% | 1% | Not rain-driven (out of scope) |

Likely reason for the Upper Tamakoshi miss: ERA5's 25 km rain smooths out the local extreme cloudbursts. GLOFs aren't rain-driven at all, which is why the What-If GLOF slider exists.

## Known limits
- Proxy labels, not recorded damage. ERA5 rain underestimates local peaks; the live feed is forecast-model rain (different bias).
- Daily discharge forward-filled to hourly; "1-6h" nowcast is really ≈ next-day resolution.
- Calibrated scores are honest probabilities, so ~97% of hours are LOW. That's correct behaviour for rare events.
- The demo replay (Sept 27 2024 12:00 UTC) uses the final model trained on all years, so it is in-sample. Quote the backtest table above for honesty.
