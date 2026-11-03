# Metric definitions

Calculation version **progress-1**. Every number on the Progress screen comes from `backend/training/progress.py`; the app only displays it. Each API response includes the definition text, unit, time zone, week start, and calculation version, so a number can always be traced to this document.

## Storage conventions

| Rule | Detail |
| --- | --- |
| Instants | Timezone-aware UTC (`started_at`). |
| Units | Metres and seconds. Converted to km/mi, yd/m, or ft only for display. |
| Missing ≠ zero | A measurement that wasn't recorded is `NULL`. It's excluded from sums with a stated reason; it never counts as 0. A recorded 0 is a real value. |
| Three durations | **Elapsed**: start to finish, including stops. **Timer** (moving): time the device timer ran, excluding auto-pause; in pool swims it keeps running during rest. **Active swim**: time spent swimming eligible lengths, excluding rest and drills. None is ever substituted for another. |
| Unknown context | Indoor/outdoor, pool/open water, and pool length are `""`/`NULL` when the file doesn't say. Unknown is never treated as a match. |

## Weeks

- An activity belongs to the week containing its **local start date** in the athlete's time zone (Profile → Time zone). It is never split across weeks. A ride starting at 23:30 on a Sunday belongs to that Sunday's week even if it ends on Monday.
- Weeks start on **Monday** by default (Profile → Weeks start on).
- Daylight-saving changes are handled by converting each instant with the IANA zone; a 23-hour or 25-hour day is still one day.
- The **current week is in progress**. It's drawn lighter, excluded from the rolling mean, and never compared with a full week. The headline compares the **last complete week** with the one before it.
- A week with no activities is **"No … recorded"**, not a confirmed rest week. Baseline doesn't know whether imports are complete.

## Volume metrics (cycling, running, swimming)

| Metric | Definition | Excluded (with reason shown) |
| --- | --- | --- |
| Distance | Sum of recorded distance. Cycling/running include indoor and virtual distance unless "Include indoor" is turned off. Swimming includes drill lengths and open water. | Activities without a recorded distance |
| Time | Sum of **timer** time. | Activities with only elapsed time |
| Elevation | Sum of recorded elevation gain. | Activities without elevation |
| Sessions | Count of activities. | — |
| Active time (swim) | Sum of active swim seconds. | Swims without per-length timing |

**4-week mean** (optional overlay): the mean of the four most recent **complete** weekly totals ending at that week. Weeks with nothing recorded count as 0 *recorded*; a week whose activities all lack the measurement makes the mean unavailable. It smooths the view. It is not a target or a safe-load rule.

## Swim active pace

```
pace per 100 = Σ active swim seconds / Σ distance swum in those seconds (in the display unit) × 100
```

- Swims are combined by **total time and distance**, never by averaging each swim's pace. Example: 100 yd in 60 s and 200 yd in 180 s → 240 / 300 × 100 = **80 s = 1:20 /100 yd** (not 1:15, the unweighted mean). This is a unit test.
- Only **one pool setup** at a time (e.g. "25 yd pool"); the screen offers the others separately. Open water is never blended with pool pace.
- From a FIT file: active time = sum of `active` lengths' timer time, excluding lengths marked as drills. `idle` lengths (rest) are excluded. Pace distance = eligible lengths × pool length.
- Manual swim: pace is available only if the athlete enters "swimming time (excluding rest)". Session time including rest is never used as active time.
- The observation states how much of the distance swum was used for pace.
- Lower is faster, but a faster mixed-session pace isn't by itself evidence of better fitness.

## Triathlon

- **Training time** stacks swim, bike, and run **timer** time per week, with each discipline's exact value. For pool swims, timer time includes rest between sets; this is disclosed in the definition.
- A multisport file becomes one activity per leg, sharing a group ID. **There is no parent activity**, so legs can't be double-counted.
- **Transitions** are stored and listed but never counted as training. The number of transitions in range is disclosed.
- Distances are shown per discipline in their own units and never added together.
- Strength isn't part of the triathlon series.

## Ride analysis (calculation ride-2)

Computed from per-second FIT records (`training/ride_analysis.py`). Samples are stored as arrays in one row per activity (`ActivityStream`); an FTP-independent summary is stored with the activity at import.

| Rule | Detail |
| --- | --- |
| Pauses | A gap of more than 5 s between samples starts a new segment. Nothing is bridged across a pause, no rolling window spans one, and paused time isn't counted. |
| Dropouts | A missing second (no record, or a record without the value) takes the last known value for at most 5 s; after that it's missing. |
| Missing ≠ zero | Missing values are excluded. A recorded 0 W (coasting) is a real zero and counts toward averages. |

| Metric | Definition |
| --- | --- |
| Average power | Mean over recorded seconds with power, including 0 W. |
| Weighted power | (mean of (30-s rolling average)⁴)^¼, over windows within one segment with no missing seconds. |
| Intensity | Weighted power ÷ FTP on the ride's date. |
| Training load | Hours with power × intensity² × 100 (one hour at FTP = 100). |
| Best recorded power | Highest average over 5 s / 1 / 5 / 20 min of continuous recording. A 20-min best is **not** FTP. |
| Power zones | Fractions of FTP: Z1 < 56%, Z2 56–75%, Z3 76–90%, Z4 91–105%, Z5 106–120%, Z6 121–150%, Z7 > 150%. Computed from a 1-W histogram, so exact for any FTP. |
| Heart-rate zones | Fractions of threshold HR: Z1 < 69%, Z2 69–83%, Z3 84–94%, Z4 95–105%, Z5 ≥ 106%. |
| Power per heartbeat | Weighted power ÷ average heart rate. Compare only between similar rides. |
| Aerobic decoupling | Change in (power ÷ heart rate) from the first half to the second half of the time where both are recorded. Reported only with ≥ 40 min of both, and only for steady rides (weighted ÷ average power ≤ 1.05). Descriptive, never a diagnosis. |
| Cadence | Average while pedalling (cadence > 0). |

In-app labels avoid third-party trademarks; the formulas follow the published Coggan conventions.

FTP is a dated history the athlete enters. Each ride uses the FTP in effect on its local date. If the ride predates every record, the earliest FTP is used and the screen says so. Baseline never changes FTP by itself. Training zones can *suggest* one from recent rides (below), saved only if the athlete taps "Use", and labelled "Estimated from your rides".

## Training zones (calculation thresholds-1)

The athlete sets three anchors: FTP, threshold heart rate (LTHR), and maximal heart rate (MHR). Each one's screen shows markers measured on rides with recorded samples (`training/thresholds.py`), so the athlete can see how it's moving. A ride without enough data for a marker is counted and listed as left out, never drawn as 0. A heart rate of 0 is a dropout and treated as missing.

| Marker | Definition | Shown for |
| --- | --- | --- |
| Best 20-minute power | Highest average over any 20 minutes of continuous power. Drawn against the FTP setting (dashed step line). | FTP |
| Best 5-minute power | Highest average over any 5 minutes. | FTP |
| Power at *N* bpm | Mean power over every pedalling second with heart rate within ±3 bpm of *N* (default 160, adjustable). Needs ≥ 5 minutes there. | FTP |
| Zone 2 power | Mean power over pedalling seconds with heart rate in zone 2 (69–84% of LTHR). Needs LTHR and ≥ 10 minutes there. | FTP |
| Highest 20-minute heart rate | Highest average heart rate over any 20 minutes. | LTHR (rides only) |
| Highest heart rate | Highest **5-second** average, so one spike from a strap losing contact doesn't count. | MHR (rides and runs) |

**Suggestions** (never applied automatically):
- FTP: 95% of the best 20-minute power in the last 6 weeks.
- LTHR: the highest 20-minute heart rate in the last 6 weeks.
- MHR: the highest heart rate in the last year.

Each suggestion names the ride it came from, and says when it's only valid for an all-out effort.

**Zones:** heart-rate zones are fractions of LTHR (the same table every ride's analysis uses), shown in bpm, as % of threshold, and as % of max when MHR is set. Power zones are fractions of FTP. MHR isn't used by the ride analysis yet.

## Weightlifting (calculation strength-1, exercises-1)

Computed in `training/strength.py` from the sets the athlete logs: an exercise, a weight, and reps per set. Weights are stored in kilograms and shown in the profile's weight unit. Each chart point is **one session of one exercise**, placed on that session's local date. Exercises are never combined.

| Rule | Detail |
| --- | --- |
| What a weight means | Barbell: the bar plus all plates. Dumbbell: **one** dumbbell (charts say "per dumbbell"). Bodyweight exercises (pull-up, Nordic curl): only the **added** load, where 0 means body weight alone. |
| Missing ≠ zero | A session without a value for the chosen metric (e.g. every set above 10 reps, for the estimated max) is listed with the reason and left out of the line. It is never drawn as 0. |
| Steps | The dial moves in 2.5 lb or 0.5 kg steps. Stored values round-trip exactly (135 lb is stored as 61.235 kg and shown as 135 lb). |

| Metric | Definition | Exercises |
| --- | --- | --- |
| Estimated 1RM (default) | Best set's estimate with Epley's formula, weight × (1 + reps ÷ 30); a single is the weight itself. Only sets of **10 or fewer reps**. An estimate, not a tested max. | Barbell, dumbbell |
| Heaviest weight | Heaviest weight in any set, regardless of reps. | Barbell, dumbbell |
| Volume | Σ weight × reps over the session's sets. Rises with more sets as well as heavier ones. | Barbell, dumbbell |
| Most reps (default) | Most repetitions in one set **at body weight alone**. Sets with added weight are left out (not comparable); a session with only weighted sets has no value and says why. | Bodyweight |
| Total reps | Σ reps over the session's sets. | Bodyweight |
| Heaviest added weight | Most load added to the body in any set; unavailable if none was added. | Bodyweight |

Bodyweight exercises have **no estimated max**, because it would need body weight, which stays on the phone (decision 026).

**Headline:** the latest session's value and date. The change compares the first and latest sessions *in the chosen range* that have a value. "Best in the range" is the highest of those. With one session, neither is shown.

## Training page (calendar-3, effort-1, curve-1, running-1, triathlon-1, blocks-1)

| Analysis | Definition |
| --- | --- |
| Training calendar | The last **8 weeks** (4 rows of two weeks, each row starting on the profile's week start), one square per local day, **one colour** (blue) whose brightness is the day's **effort points** (below). Shade = (points ÷ 180)^0.75, capped at 1, with a floor so any day with a session shows. **Streak**: weeks in a row with at least one session, over all history, counted through last week until this week has one. **Last week**: timer hours in the last complete week. |
| Power curve | For each duration from 1 s to 4 h, the highest average power over continuous recording in any ride of the period (`ride_analysis.power_curve`, stored in each ride's summary, calculation `ride-3`). Compared with the previous period of the same length, or with all-time records. The **fingerprint** reads 5 s, 1 min, 5 min, and 20 min. A change under 2% is "about the same". |
| Running explorer | Each run's moving pace (timer time ÷ distance) and average heart rate. The comparison uses runs in the busiest 10-bpm band, earlier half against later half (at least 2 runs each), with pace combined by total time and distance. |
| Triathlon balance | Weekly timer minutes per discipline, stacked. **Bricks**: a ride followed by a run starting within 20 minutes of the ride's end, or legs of one multisport file. |
| Block comparison | Sessions, time, distance, running pace, and lifting sets per block. Blocks differing in length by more than half a week are compared **per week**. Pace change is positive when faster. Cycling best efforts come from each ride's power curve. |
| Rep records | For 1, 3, 5, 8, and 10 reps, the heaviest weight actually lifted for at least that many reps. Never estimated. Bodyweight exercises have rep-count records instead. |

### Effort points (effort-1)

One number per session, so time and intensity across sports share a scale. A day adds up all its sessions (a morning swim plus an evening run).

| Step | Rule |
| --- | --- |
| 1. Power + FTP | Training load: hours with power × (weighted power ÷ FTP)² × 100. Examples at FTP 250: 2 h recovery (0.55) = 61, 2 h zone 2 (0.68) = 92, 1.5 h VO2max session (0.85) = 108. |
| 2. Heart rate + threshold HR | Time in each heart-rate zone × 25 / 45 / 70 / 95 / 125 points per hour (zones 1–5), matched to step 1 at each zone's middle. |
| 3. Neither | Timer time × 45 per hour (an assumed endurance effort). The session says "intensity assumed", and the calendar counts these. |
| 4. Weightlifting | 3 points per set (no duration is recorded). |
| Sport weight | Swimming × 2, running × 1.5, cycling and weightlifting × 1, applied after steps 1–4. |

Each session also gets an intensity label (Recovery, Endurance, Tempo, Threshold, VO2max) from the same classifier as the next-workout engine. One threshold heart rate is used for every sport.

The weights, points per set, and assumed effort are **product choices**, versioned so they can be changed and recomputed, not physiological constants.

## Schedule, next session, and overview (schedule-1, overview-1, cycling-trend-1)

| Item | Rule |
| --- | --- |
| Weekly schedule | The athlete's usual week: per weekday, up to 4 sessions (sport, focus, minutes, time of day). |
| Next session | The first scheduled session from now. A day runs morning, midday, unspecified, then evening. A session counts as done when a recorded activity of the same sport exists today (one activity per scheduled session). |
| Next-session advice | Starts from the plan and changes it only when recent training calls for it. Rides: the next-workout engine's choice (a planned interval session becomes recovery after two hard days; a long or easy ride stays as planned). Runs: easy after a hard run yesterday; strides when there's been no quality in 10 days. Swims: intervals, or technique after a quiet fortnight. Lifting: add 5 lb / 2.5 kg or a rep, or start lighter after more than a week off. |
| Overview | Two sentences per sport: the last 4 weeks against the 4 before, then the next session's advice. About 15 words each; tests fail above 20. Cycling: time-weighted average power. Running: pace in the busiest heart-rate band. Swimming: active pace in the most common pool. Lifting: records in 4 weeks. Triathlon: the share of time per discipline. Written by rules from these facts; a language model may later reword the same facts. |
| Average power | Per ride, every recorded second with power (coasting included, pauses excluded). |
| FTP projection | A least-squares line through each week's best 20-minute power over the last 12 weeks, at least 4 weeks with an effort, extended 6 weeks; FTP ≈ 95% of it. Not shown when the trend is flat or falling (under 0.5 W a week), or steeper than 8% in 6 weeks. A trend, not a prediction. |

## Not yet calculated

Saved benchmarks, running routes, weekly training-load trends (including lifting in weekly totals), and weekly review observations. See [ROADMAP.md](ROADMAP.md). Nothing on the Progress screen estimates any of these.
