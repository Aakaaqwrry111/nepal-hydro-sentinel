# Nepal Hydro Sentinel: how to win without faking anything

## The one idea that wins

Most disaster-AI demos show a pretty map and a confident number. Judges have seen fifty. What they almost never see is a team that **replays a real disaster with a model that never saw it, shows the alerts it would have fired, and shows its misses too.**

We already have every ingredient:
- 27 Sep 2024: 22 hydropower plants damaged (NDRRMA). NEA said ~1,000 MW of generation was disrupted, and national output fell from ~3,000 MW to ~1,300 MW.
- Leave-one-year-out predictions for every plant, every hour of 2024. The 2024 model never saw 2024.
- A backtest that catches Kulekhani (68% flood HIGH, 99.9% landslide CRITICAL) and misses Upper Tamakoshi (27% flood, MODERATE only).

Our pitch line: **"We rewound 27 September 2024 and asked: what would Sentinel have told operators, using a model that had never seen that year?"**

The current mockup replays one moment using the final model, which saw 2024. Fixing that is the highest-value thing left.

## Build list, ranked by value per hour

### P0: do these, in this order

| # | What | Why judges care | Owner | Hours |
|---|---|---|---|---|
| 1 | **Honest timeline replay.** Scrubber for 24 to 29 Sep 2024, hourly, using out-of-fold scores (`ml/artifacts/oof_predictions.parquet`). Map changes hour by hour. An alert feed fills in: "05:00 NPT, Kulekhani I, flood HIGH". | It's the story, it's real, and it answers "is this in-sample?" before anyone asks. | Sauna / M1 | 3 |
| 2 | **MW-at-risk counter** in the header: total capacity at HIGH or above, live as you scrub or drag sliders. | Converts colored dots into national impact. Judges remember one number. | M2 | 0.5 |
| 3 | **Real alert to a real phone.** Telegram bot (free, ~1 h). On CRITICAL, it sends a short alert in Nepali and English. Put a QR code on the slide so judges join the channel, then drag a slider live and their phones buzz. | Moves it from dashboard to warning system. Memorable. | M2 | 1 |
| 4 | **Thin live proof.** FastAPI `/api/plants` hits Open-Meteo for *today*. In December it's all green, which is correct. Show it for 10 seconds, then switch to replay. | Proves the pipeline is live, and shows you know why the map is boring today. | M2 | 2 |
| 5 | **Nepali operator briefing** for the 4 action levels, checked by Member 3. | Local relevance that generic teams can't copy. | M3 | 2 |
| 6 | **Backup video** of the full demo (90 s screen recording). | Wi-Fi, projector, laptop: something will fail. | M3 | 0.5 |

### P1: only if P0 is done

- **Upstream GLOF watch layer.** Mark the glacial lakes known to threaten our plants (Tsho Rolpa above Upper Tamakoshi, the lakes behind the 2016 and 2025 GLOFs) and a rough "if it bursts, ETA to dam" from distance. That's how GLOF warning works in practice (upstream sensors buy minutes to hours), and it answers our biggest gap honestly. Member 3 must source the lake list and coordinates (ICIMOD inventory). Don't invent travel times. Show the formula and label it an estimate.
- **"Why did we miss Upper Tamakoshi?"** panel: ERA5 rain is ~25 km wide, and the damage came from very local intense rain. Show the 72 h rain there vs Kulekhani. Turning a miss into insight scores better than hiding it.

### Cut, on purpose

- An LLM chat. Keep the scripted assistant and say so: **in a control room, an assistant that can't hallucinate is a feature.** Say it as a deliberate design choice.
- More models, satellite imagery, deep learning, user accounts, a mobile app. None of it changes the score and all of it can break.
- A second retrain. The models are frozen. Any change from here is UI and story.

## The 3-minute pitch

| Time | Beat | On screen |
|---|---|---|
| 0:00 to 0:20 | "27 September 2024. 22 hydropower plants damaged. Nepal's power output more than halved. Operators had rain forecasts, but nothing told them *which* plant, *which* hazard, *how soon*." | Black slide, those numbers only |
| 0:20 to 1:30 | **The rewind.** Scrub from 24 Sep. Map warms up. Alert feed fills. Stop on Kulekhani: CRITICAL, with the reason. "This model never saw 2024." | Timeline replay |
| 1:30 to 2:05 | **What-if.** "Now a glacial lake bursts above Rasuwagadhi, like July 2025." GLOF surge preset; risk jumps; the briefing appears in Nepali; **judges' phones buzz.** | Plant panel + Telegram |
| 2:05 to 2:35 | **Honesty.** "We caught Kulekhani. We missed Upper Tamakoshi, and here's why. Our models can't see GLOFs, so we built the surge simulator and the upstream lake layer." | About-the-model table |
| 2:35 to 3:00 | **Path to use.** Free data only, runs offline, 15 plants today, any plant with a coordinate tomorrow. First users: plant operators and the power producers' association (IPPAN), NEA dispatch. | One slide, 3 bullets |

Rehearse it 3 times with a stopwatch. Cut words until it fits in 2:45.

## Questions judges will ask, and our answers

- **"How accurate is it?"** Flood PR-AUC 0.571 vs 0.498 for a discharge rule (0.526 on the 17 years we never tuned on); early-warning-only 0.143 vs 0.077. We found and fixed a same-day data leak, retrained, and these are the honest numbers. Landslide 0.82 vs 0.79 for the Nepal rainfall threshold it's built on. Trained on 21 monsoons (2006 to 2026), every year tested by a model that never saw it.
- **"Your labels aren't real disasters."** Correct. No per-dam damage log exists publicly. We use river-flow extremes and a published Nepal landslide rainfall threshold (Dahal & Hasegawa 2008, 193 landslides), then check against real events.
- **"Why not deep learning?"** Two monotone tree models, explainable per prediction, trained in minutes, guaranteed not to lower risk when rain rises. An operator can audit it.
- **"Why does the map look calm today?"** It's December, the dry season. The calm map is correct.
- **"What would you need to deploy it?"** Real-time rain and river gauges from Nepal's DHM in place of reanalysis, the plants' own SOPs for the action text, and a pilot with 2 or 3 plants over one monsoon.
- **"What about GLOFs?"** The rain models can't see them and we show that. The upstream lake layer and the surge simulator are the honest answer.

## Risks and how we protect the demo

| Risk | Protection |
|---|---|
| Venue Wi-Fi dies | `sentinel.html` runs fully offline; replay is the default |
| Telegram blocked or slow | Pre-record the phone buzzing; show it if the live one stalls |
| Laptop or projector fails | Backup video on 2 laptops and a phone |
| A judge drags a slider to an odd place | Sliders are tested monotone across all 15 plants; nothing goes backwards |
| Running out of time | Feature freeze 6 hours before the end. After that: rehearse, fix bugs, sleep |
