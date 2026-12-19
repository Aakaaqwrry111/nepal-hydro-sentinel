# 🏔️ SENTINEL — Nepal Hydropower Multi-Hazard Early-Warning Platform

> **Physics-matched early warning, explainable plant intelligence, and multi-agent operational support for Nepal's hydropower corridors.**  
> Built by **Team THE ARTEMIS** (Aroma College, Grade XI) • Team Leader: **Aakarshan Subedi**

---

## ✨ Overview & Hazard Lead Times

Nepal's hydropower plants operate in high-relief, monsoon-sensitive, and seismically active terrain. **SENTINEL** matches each hazard window to physical reality rather than promising uniform lead times across every event:

| Hazard / Feed | Lead Time / Mode | Operational Role |
| :--- | :--- | :--- |
| **Landslide Hazard** | **1–3 days (24–72 h)** | Medium-range slope hazard assessment for crew safety, access roads, and civil operations |
| **Flood Nowcast** | **1–6 hours** | Short-range high-flow nowcasting so operators can prepare spillway gates and protect assets |
| **Seismic Feed** | **Post-event detection (60s polling)** | Near-real-time quake detection (USGS/EMSC feed) with downstream coordination and inspection awareness |
| **GLOFs & Non-Rain Triggers** | **Secondary trigger need** | Highlights why rain-only models can miss glacial lake outburst events and motivates seismic/GLOF tracking |

---

## 🎯 Key Features

* **Command Center & Replay Mode:** Explore live or historical scenarios (such as the **27 Sep 2024** monsoon replay), filter by **Overall**, **Flood**, or **Landslide**, and monitor high-risk stations such as *Kaligandaki A*, *Kulekhani I*, *Marsyangdi*, *Rasuwadaghi*, and *Chilime*.
* **Explainable Plant View:** Breaks down plain-words guidance alongside factor drivers (6h/24h/72h catchment rain, monsoon timing, topsoil wetness, and river discharge).
* **Multi-Agent Assistance:** Supports **Watch** patrols, **River Trace** downstream checks, **Alert Queue** review, and **Ask Sentinel** prompts.
* **Leak-Fixed Verification (`alert_tables_rungD.json`):** Evaluated across out-of-fold validation rows using Leave-One-Year-Out cross-validation.

---

## 📊 Model Performance & Verification (Rung D)

### Flood Nowcast (1–6 h) — `2,736,000` rows (`115,039` positives)
* **CRITICAL (`≥ 0.75`):** `TP = 13,743` | `FP = 2,377` | `FN = 101,296` | `TN = 2,618,584` — **Precision: 85.25%**, **Recall: 11.95%**, **FPR: 0.09%**
* **HIGH (`≥ 0.50`):** `TP = 42,015` | `FP = 14,657` | `FN = 73,024` | `TN = 2,606,304` — **Precision: 74.14%**, **Recall: 36.52%**, **FPR: 0.56%**
* **MODERATE (`≥ 0.25`):** `TP = 62,863` | `FP = 51,067` | `FN = 52,176` | `TN = 2,569,894` — **Precision: 55.18%**, **Recall: 54.64%**, **FPR: 1.95%**

### Landslide Hazard (24–72 h) — `2,728,800` rows (`108,766` positives)
* **CRITICAL (`≥ 0.75`):** `TP = 58,681` | `FP = 607` | `FN = 50,085` | `TN = 2,619,427` — **Precision: 98.98%**, **Recall: 53.95%**, **FPR: 0.02%**
* **HIGH (`≥ 0.50`):** `TP = 65,621` | `FP = 4,427` | `FN = 43,145` | `TN = 2,615,607` — **Precision: 93.68%**, **Recall: 60.33%**, **FPR: 0.17%**
* **MODERATE (`≥ 0.25`):** `TP = 78,355` | `FP = 26,802` | `FN = 30,411` | `TN = 2,593,232` — **Precision: 74.51%**, **Recall: 72.04%**, **FPR: 1.02%**

> **Backtest Note:** Monsoon rain events (such as September 2024 Kulekhani and Khimti events) are flagged strongly, whereas glacial outburst events like the July 2016 Bhotekoshi GLOF (partial) and July 2025 Rasuwa GLOF (missed by rain alone) illustrate why secondary non-meteorological triggers are needed.

---

## 🔄 Workflow: Modeling, Git Sync & Deployment

### 1. Model Training & Rung D Evaluation
1. Clean and validate meteorological, hydrological, and hazard records while preventing data leakage.
2. Run Leave-One-Year-Out cross-validation for **Flood Nowcast (1–6 h)** and **Landslide Hazard (24–72 h)**.
3. Generate and verify calibrated reliability bins and threshold tables in `ml/eval/alert_tables_rungD.json`.

### 2. GitHub Sync (`nepal-hydro-sentinel`)
```bash
git status
git add .
git commit -m "Update SENTINEL evaluation metrics and deployment config"
git push origin main
