# Roadmap: progress charts and explainable training review

> **Superseded by [BASELINE_2.md](BASELINE_2.md) from 5 November 2026.** This records what was planned and built before the pivot to a training coach. Its unbuilt increments may still be useful, but they're no longer the plan.

Based on the plan of 19 October 2026. Each increment is built only after the previous one meets its acceptance gate. Nothing here is validated with athletes or coaches yet.

## Increment 1: working Progress screen *(built)*

Cycling distance/time/elevation/sessions, running likewise, swimming distance/active time/active pace/sessions, and stacked triathlon time. Includes date ranges, metric chips below the chart, a tap-to-inspect week card, a per-week evidence sheet, an accessible table, a 4-week mean, an indoor filter, a pool-setup selector, FIT import with preview, duplicate detection, manual rides/runs/swims, and edit/delete.

**Gate status:** met for synthetic FIT files and manual entries.

- **Real cycling export (28 Oct 2026):** reconciled. A Wahoo ELEMNT RIVAL ride (about 3 h, power, heart rate, cadence, GPS) imported without errors. Against the device's own session summary:
  - average, weighted (normalized), and max power, work, and average and max heart rate agree within rounding;
  - intensity agrees exactly at the same FTP;
  - training load is about 2% lower, because Baseline counts only seconds with recorded power, while the device uses the whole timer time.
- **Real swim export:** not tried yet.

GPS is not stored. The environment stays "unknown", because the file marks the ride as generic cycling.

## Analytics and next workout *(built, 22 Oct 2026; requested by the athlete ahead of Increment 2)*

Per-second power, heart rate, and cadence from FIT files; ride analysis (charts, zones, weighted power, intensity, load, best efforts, power per heartbeat, decoupling); FTP history and threshold heart rate; a rule-based next-workout engine with explanations, alternatives, and a recommendation log; a seven-workout library; and a simple schedule. See [NEXT_WORKOUT_ENGINE.md](NEXT_WORKOUT_ENGINE.md).

**Not yet:** schedule-conflict review (a hard workout scheduled the day after a hard ride isn't flagged), runs and swims in the decision, weekly load trend on Progress, goals text/voice input, and any trained model.

## Weightlifting *(built, 26 Oct 2026; requested by the athlete)*

A **+** on Progress opens an activity chooser. Weightlifting leads to a catalog of 7 exercises (squat, pull-up, Nordic curl, dumbbell shoulder press, barbell row, bench press, Romanian deadlift) and a weight-and-reps dial for each set. Progress → Weightlifting lists every logged exercise. Each one has a chart per session (estimated 1RM, heaviest weight, volume; most reps, total reps, and added weight for bodyweight moves), a range, and a history. See [METRICS.md](METRICS.md#weightlifting-calculation-strength-1-exercises-1).

**Not yet:** custom exercises, warm-up/RPE marks, a rest timer, rep-specific bests (best 5-rep weight), lifting in weekly totals and in the next-workout engine, and CSV import.

## Increment 2: correctness and benchmarks

- **FTP history:** dated records (date, effective date, watts, source, method). Actual points only; an optional step line labelled "FTP setting" with its last-updated date. Never inferred from average power or relabelled best 20-minute power.
- **Saved benchmarks:** start with a cycling interval set and a swim repeat set (e.g. 8 × 100 yd free, same pool length, same rest or send-off, same equipment). The athlete confirms the protocol; matching sessions are *suggested*, and membership can be inspected and overridden. Show per-repetition values, median, spread, first-to-last change, and every inclusion or exclusion with its reason.
- **Laps/intervals** stored only where comparisons need them.
- **Running routes** (user-tagged) and **strength sets** (exercise, variant, set type, per-dumbbell vs total load) with rep-specific bests.
- **Gate:** the athlete can explain why two sessions were compared and point to a deliberately incompatible session that was excluded.

## Increment 3: weekly review

- **Check-ins:** purpose (easy, endurance, threshold, intervals, technique, strength, test, other), 1–10 session effort with explained anchors, completed as intended (yes/partly/no plus reason), and optional recovery/sleep/stress. Missing answers stay missing.
- **Weekly intentions:** a weekly goal and a few key sessions with purpose and day. Not a calendar.
- **Deterministic rules** (`rule_id`, version, required inputs, exclusions, supporting observation IDs, one explicit action; allowed to return nothing):
  1. Sparse history → ask for more context or suggest choosing a benchmark. Never "plateau".
  2. Repeated incomplete key sessions + athlete-reported poor recovery (not explained by time/equipment) → offer rest or an easier option for the next key session; ask about a coach plan. No diagnosis.
  3. Planned threshold sessions missed or replaced → ask why first. A flat FTP line alone never triggers this.
  4. Faster swim set but longer rest or added fins → explain the mismatch and suggest repeating the protocol.
  5. Stable benchmark with repeatedly lower reported effort → report it and offer to review the next planned progression. No automatic increase.
  - Reported pain or illness suppresses any intensity-increase suggestion and points to human guidance.
- **Insight card:** what changed (with units), evidence (linked sessions, span, count), one next step, why (rule plus goal), limits, data support (sufficient / limited / insufficient by published criteria, never a probability), and accept/edit/dismiss/report-incorrect controls. Accepting a suggestion is tracked separately from usefulness and from outcomes.
- Edits to activities, check-ins, or benchmarks invalidate affected insights.
- **Gate:** sparse or contradictory data produces an honest request for context; valid evidence produces a traceable card; athlete corrections change later output. Rules reviewed with a qualified endurance coach before wider release.

## Increment 4: pilot and optional AI

- Pilot with 6–10 athletes (cyclists, swimmers, triathletes) using their own exports. Observe their real weekly review and record misunderstandings.
- **Optional "Explain this":** only after deterministic insights work. It receives approved observations and allowed actions only (no raw files, GPS, or identity), requires explicit opt-in, has a bounded output schema, and validates every number and action ID. It falls back to the deterministic text. The model never calculates statistics, diagnoses, or changes a plan.
- **Later experiment:** predicting reported effort for a repeated workout from pre-workout features only, using a chronological split, regularized regression vs a median baseline, MAE, and interval coverage checks. Kept experimental, and never treated as a causal optimizer.

## Customer validation (alongside every increment)

Ask athletes to show their actual weekly review. Tasks: import and verify a week's volume; find a comparable workout and explain the difference; read a suggestion and identify its evidence and limits; correct missing context and see the interpretation change. Track time to first trustworthy chart, benchmark setup success, incorrect-observation reports, and repeat weekly use. No targets until a pilot exists.
