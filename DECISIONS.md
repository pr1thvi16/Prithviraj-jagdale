# DECISIONS

> **Personalisation required before submission:** complete section 03 using a real example from your own AI-assisted work. Do not invent an AI mistake or claim a test you did not run. Read and rewrite these answers in your own words so you can defend each decision.

## 01 The visit

**Primary dispatch: S04 — Foothills Community Garden.** The analysis identifies an ongoing, worsening, sunshine-linked warm bias in the temperature channel. The estimated bias grows from roughly 0.2 °C to 5.7 °C by the end of the record (approximately 0.16 °C/day); about 62% of S04 temperature samples are excluded from the spring summary. This is not safely repairable by applying a single constant offset. S04 also has a rain-gauge blockage/dump episode: the record indicates a blocked funnel followed by a large accumulated release, and the 2 April maintenance note mentions leaves and a bird nest in the funnel. The note is corroborating context, not proof of the sensor's physical cause.

**60-minute field plan**
1. **0–10 min — Inspect the radiation shield and mounting.** Check that the louvres are open, the shield is clean, the recently painted post has not changed airflow or reflected heat toward the shield, and the sensor is not touching the post.
2. **10–25 min — Independent temperature comparison.** Place a calibrated reference thermometer in a properly shaded, ventilated position beside the station sensor. Compare readings in sun and, if possible, cloud/shade. Record both instruments, time, weather and exposure; do not adjust the logger based on one reading.
3. **25–40 min — Verify the rain gauge.** Remove leaves/debris, inspect the funnel and tipping mechanism, then run a measured-volume test and compare the expected tip count/volume with the logger output.
4. **40–50 min — Check installation and logger.** Photograph the shield/post, confirm sensor clearance and orientation, inspect cable/connectors and check that the logger clock and configuration remain correct.
5. **50–60 min — Document and verify.** Record the paint date if known, reference thermometer results, rain-gauge test volume/tips, any work performed and a follow-up check. Preserve raw data and mark any intervention time.

**Runner-up: S03 — Valley Library.** S03 has several isolated temperature spikes and a long exactly-flat interval (481 samples, about 80 hours), which are strong evidence of a temperature-channel fault. However, the affected interval is historical and the checker can isolate the bad samples/period; an on-site visit to S04 is more likely to prevent continuing loss of future data. S02's pressure step, S06's clock offset and S07's wind-scale change have evidence-backed deterministic corrections in the current analysis. They still warrant verification, but are less urgent than an active, worsening temperature bias. This is a data-priority recommendation, not proof that any physical device has failed.

## 02 My least certain call

**S04 temperature drift onset: retain the earlier interval as keep, and exclude from 17 March onward.** The evidence supports a growing daytime/sun-linked warm bias, but the exact start date is uncertain. An earlier fitted ramp suggests the drift may begin around 7 March; on the other hand, the early difference is small relative to ordinary day-to-day variation, so excluding all of that period risks discarding valid observations. The 15 March repainting note is temporally suggestive but does not establish when the physical change began. The most useful additional evidence would be the actual date and details of the painting work, a dated photograph, or contemporaneous readings from a trusted reference thermometer. The onset should remain an uncertainty interval rather than be presented as an exact physical event.

## 03 Where the AI was wrong

**Complete this from a real interaction before submission.** Record one or two examples from your actual AI-assisted work: (a) the exact short claim or code suggestion, (b) why it seemed plausible, and (c) how you detected the problem (for example, a failing test, mismatch with the supplied data, or a calculation that did not reconcile). If you cannot identify a genuine example, say so honestly rather than inventing one. This section is intentionally left for your own evidence.

## 04 Scaling to 500 stations

**Change:** replace all-station comparisons with geographically and elevationally appropriate neighbour groups (for example, the nearest few stations within a compatible elevation band). Use robust peer statistics and retain the peer set and evidence behind every decision. Prioritise the coordinator view by ongoing impact, proportion of usable data affected, confidence and whether a safe correction exists; keep the complete audit ledger in machine-readable output.

**Drop:** do not treat maintenance notes as proof of a fault or as the source of anomaly onset. Keep them as optional context. Avoid putting every unusual-but-plausible event in the main action queue; retain those events in an auditable secondary view so genuine extremes are not silently lost.

**Refuse to automate:** dispatching technicians, changing authoritative station metadata (location/elevation), and choosing an exact onset for a gradual drift when the data cannot establish it. Auto-corrections should be limited to deterministic, independently supported cases (such as GPS-confirmed clock offsets, verified coordinate discrepancies, exact duplicate removal, or a strongly evidenced unit conversion). Ambiguous cases should be flagged for review, not silently altered.

## 05 By hand: solar noon at S04 on 20 March 2025

The station sheet gives S04 longitude as approximately **105.146° W**. Longitude corresponds to about 4 minutes of solar time per degree:

- Longitude offset from UTC noon: 105.146 × 4 = **420.584 minutes**, or **7 h 00 min 35 s**.
- Mean-solar-noon estimate: 12:00 UTC + 7 h 00 min 35 s = **19:00:35 UTC**.
- Applying the equation-of-time correction for 20 March (approximately −7 to −8 minutes; apparent solar time runs behind mean solar time) gives an apparent solar-noon estimate of approximately **19:08 UTC**, or about **12:08 local daylight time** (UTC−6 if daylight saving is in effect).

This is an approximate hand calculation; the exact value depends on the equation-of-time convention and ephemeris. It provides an independent reasonableness check for the daily maximum in ghi_wm2. A multi-hour discrepancy would warrant investigation of timestamps, but weather/clouds and the 10-minute sampling interval mean the observed maximum need not occur exactly at calculated solar noon.
