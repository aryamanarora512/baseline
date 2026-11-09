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

## Ride analysis (calculation ride-4)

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
- FTP: see "FTP estimate" under Cycling power below.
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
| Next-session card | One short line. It starts from the plan and changes it only when recent training calls for it. Rides: the next-workout engine's workout, "… instead" after hard days, or the zone 2 power range for long and easy rides. Runs: the zone's heart-rate range, or "Easy instead" after a hard run yesterday. Swims: the set. Lifting: the target below. The day is named unless the session is today. |
| Lifting target | **Double progression** from the top set (heaviest weight, then most reps) of the last session of that lift. Below 8 reps: same weight, one more rep. At 8 or more: add weight (10 lb / 5 kg for squat and Romanian deadlift, 5 lb / 2.5 kg otherwise) and drop to the reps with about the same estimated 1RM, kept within 6–8. So 190 × 7 → 190 × 8 → 200 × 6. Body weight only: one more rep up to 12, then +5 lb / 2.5 kg × 6. More than 14 days since that lift: repeat the last numbers. More than 28 days: about 10% lighter (2 fewer reps at body weight). Targets come from what was actually lifted, so a missed target is tried again. |
| Which lift | The card names the lift most due: among lifts from the last 8 weeks (those done at least twice, if any), the longest since trained; ties go to barbell lifts, then the most frequent. |
| Overview | Two sentences per sport: the last 4 weeks against the 4 before, then the next session's advice. About 15 words each; tests fail above 20. Cycling: time-weighted average power. Running: pace in the busiest heart-rate band. Swimming: active pace in the most common pool. Lifting: records in 4 weeks, then the target. Triathlon: the share of time per discipline. Written by rules from these facts; a language model may later reword the same facts. |

## Cycling power (cycling-trend-2)

Three weekly lines on one chart, each of which can be hidden. Computed from each ride's stored **power by heart rate** (pedalling seconds and watt-seconds at each whole bpm; like the histograms, it doesn't depend on any setting).

| Item | Definition |
| --- | --- |
| At zone 2 HR | Mean power over every pedalling second with heart rate in zone 2 (69–84% of threshold), pooled across the week's rides, so long rides count for more. Needs 10 minutes in the week. |
| At zone 3+ HR | The same at 84% of threshold and above. Needs 5 minutes. Heart rate lags power, so the recovery straight after a hard effort counts here. |
| Weighted | The week's weighted power, pooled by time: (Σ seconds × weighted⁴ ÷ Σ seconds)^¼. It's the same formula as NP; in-app labels avoid the trademark. |
| Curve | Each week pools its neighbours with a **Gaussian kernel** (standard deviation 1.25 weeks), weighted by time, so weeks with more riding count for more. The app draws it with a Catmull-Rom spline. A curve never runs past the first or last week with data, and crosses a gap whole or not at all: up to 2 empty weeks, or 4 for zone 3+, because hard riding is sparse by design. A week alone draws as a short dash. Tapping a week shows its **actual** number, which the curve smooths. |
| Week in progress | Included. These are averages, not totals, so a partial week doesn't read as a drop, and its small amount of time gives it little weight in the curve. |
| Change | The curve's last value against its first in the range. Needs 4 weeks with data. Under 2 W is "same". |
| FTP estimate | The higher of two readings from the last 6 weeks, because each can only read low. **Best effort:** 95% of the best 20-minute power. **Heart rate:** the FTP that best explains power at each heart rate (time-weighted least squares through the origin), using the app's own zone tables, where the top of each heart-rate zone corresponds to the top of the same-numbered power zone (69%→56%, 84%→76%, 95%→91%, 106%→106%). Needs a threshold heart rate and 30 minutes in zones 2–4; rounded to 5 W. A suggestion: Baseline never changes the FTP setting. On one real ride (Wahoo FTP 200 W) the best-effort reading was 129 W and the heart-rate reading 178–187 W at the 160–165 bpm threshold its zones imply. Not validated beyond that. |
| Zone 2 target | Power zone 2 (56–75% of FTP), from the FTP setting, or from the estimate if none is set. |
| FTP projection | A least-squares line through each week's best 20-minute power over the last 12 weeks, at least 4 weeks with an effort, extended 6 weeks; FTP ≈ 95% of it. Shown only when rising at over 0.5 W a week and no steeper than 8% in 6 weeks. A trend, not a prediction. |
| Tips | Up to two, the first that apply, in order: too few rides (under 6 in 4 weeks); too many hard rides (over half of at least 3 in 2 weeks); no hard ride in 2 weeks; under 2 h a week at zone 2 heart rate; FTP setting 5% or more from the estimate; zone 2 power down 5 W or up 3 W; otherwise, keep going. **Product heuristics, not reviewed by a coach.** |

## Training plan (planner-2, templates-2)

Built by `training/planner.py` from the saved setup, using sessions from `training/plan_templates.py`. It's deterministic, and every plan stores what it was given (`inputs`), what it assumed, and what it left out. The rules come from the coach's knowledge library ([COACH_KNOWLEDGE.md](COACH_KNOWLEDGE.md)), but no coach has reviewed them, and plans saved by planner-1 keep their sessions as they were.

- **Sessions a week:** one more than recent training, between 2–3 for someone just starting, 3–5 for someone training regularly, and 3–6 for someone experienced. Never more than the days available. Every chosen sport gets one if the days allow.
- **Recent training** is what the athlete entered. If they aren't sure, it's their recorded sessions over the last 4 weeks, and if there are none, an assumption labelled as one.
- **Sharing sessions:** one per sport in goal order, then by weight ÷ (sessions so far + 1), with primary 3, secondary 2, and maintain 1.
- **Which sessions:**

  | | Running | Cycling |
  | --- | --- | --- |
  | Just starting | Easy runs and a long run; walk–run first if not running yet | Endurance rides and a long ride |
  | Some experience, further | Tempo run | Tempo ride |
  | Some experience, faster | Threshold run | Sweet spot ride |
  | Experienced, further | Threshold run | Threshold ride |
  | Experienced, faster | Threshold run, then 4 × 4 intervals | Threshold ride, then 4 × 4 intervals |
  | Maintaining | A steady maintenance session, then easy ones (easy only when just starting) | The same |

  Lifting: two full-body sessions alternating (three for a main strength goal), a heavier full-body session first for experienced lifters, heavier lower-body lifting (4–6 reps) when strength is secondary to running or riding, and one maintenance session for a maintained sport.
- **What a session needs:** each session lists the experience, recent sessions a week, FTP, logged lifts, and equipment it needs. One an athlete doesn't meet yet becomes its first alternative that they do, and the plan says which and why. Threshold work needs 3 sessions a week already, 4 × 4 and 30/15 intervals need experience and 4, sweet spot needs an FTP, and the heavier lifting needs a logged session and a full gym.
- **Hard sessions a week:** none for someone just starting, at most 1 for someone training regularly, and at most 2 for someone experienced.
- **Length:** each session starts at its minimum, then grows to its usual length in priority order until the budget runs out. If even the minimums don't fit, the lowest-priority sessions are dropped, and the plan says so. Past the usual length only for athletes whose recent training is at least the planned number of sessions. Beginners' usual length is 75% of the standard one. A maintenance session is never longer than the main goal's longest. The budget and the longest-session setting are never exceeded.
- **Recent runs:** no run is planned more than 10% past the longest run recorded in the last 30 days, rounded down to 5 minutes. A cohort study measured this in distance; plans use time, so it's measured in time here. With nothing recorded, there's no limit beyond the setup.
- **Days:** every arrangement of sessions on available days is scored, and the lowest penalty wins (hard next to hard 100, hard next to long 60, lifting next to lifting 30, long next to long 20, lifting the day before hard or long 8, same endurance sport on neighbouring days 6, long on a weekday when a weekend day is free 4). Sunday counts as next to Monday. Ties take the first arrangement, so results are stable.
- **Weeks:** four. In the first three, each hard session's main set builds: week 3 uses the most work that fits its time, and weeks 1 and 2 the rungs below that, so the session stays the same length. Long sessions run at 90%, 95%, and 100% of their length. In the fourth, hard sessions become easy, other sessions run at 70% of their length (never below the minimum), and lifts lose one set. A plan's preview shows week 2, the first one that is always whole. A plan started midweek begins with what's left of that week. Missed sessions are never made up.
- **Checked before saving:** every session from the library, the right sport, within its length range, and its blocks adding up; every session suiting the athlete; no run past the recent limit; no hard sessions on consecutive days; no week over the time budget or the hard-session limit; and the lighter week with no hard session and no longer than the building weeks. A plan that fails isn't saved.
- **Effort** is how a block should feel, from 1 (very easy) to 5 (very hard). It's a description, not a measurement.
- **Ride targets** are shown in watts only when an FTP is set. Runs go by feel, since Baseline doesn't calculate running zones yet.
- **Lift targets** come only from logged sets, using the double-progression rule above in each session's own rep range (6–8, or 4–6 for the heavier sessions). An exercise with no history shows no target.
- **State:** a session is completed if the athlete said so or a recorded activity of that sport exists that day (one activity per session), skipped if they said so, and missed if its date has passed with neither.

## Changing a week (plan_changes)

Every change is worked out by `training/plan_changes.py`, whoever asked for it. Nothing applies until the athlete approves.

- **No training on a day:** the session moves to the free usual day still to come that fits the spacing rules best, nearest first among equals. With no free day, a hard or long session takes an easy session's slot (a run or ride gives way before a lift) and that session drops out. An easy session just drops out.
- **Limited time on a day:** a session that can run that short does. One that can't trades places with a session that can, moves to a free day, becomes its easy version, or as a last resort drops out, in that order.
- **Moving a named session:** to a free day, or swapping with what's there. The athlete asked, so side-by-side hard sessions are allowed, and the explanation says what that costs. Blocked days and finished sessions are still refused.
- **Easier:** hard becomes that sport's easy session. A lift loses a set. Anything else is 25% shorter, down to its minimum.
- **Limited time this week:** easy runs and rides are cut first, then lifts, then long sessions, then hard ones. If trimming isn't enough, sessions drop out in the same order.
- **Always:** only sessions still to come can change, and only within their week. Time that's lost is never added elsewhere. A change can't exceed the weekly time, put two sessions on one day, or use a length outside a session's range. An approved "no training" or time limit is remembered for that date.

## Goals (goals-1)

One measure per goal, from recorded training only, chosen by `training/goal_progress.py`. There's no combined score. Unless noted, the last 4 weeks are compared with the 4 before. Curves pool neighbouring weeks with a Gaussian kernel (1.25 weeks) and never run past the data.

| Goal | Measure | Verdict |
| --- | --- | --- |
| Run faster | Moving pace in your most common 10-bpm heart-rate band, earlier runs against later runs in the last 3 months | 3 s per km or mile either way counts as a change |
| Run further | Longest run by distance | Above +5% improving, below −5% slipping |
| Ride further | Longest ride by moving time, so indoor rides count | Above +5% improving, below −5% slipping |
| Ride stronger | Power at zone 2 heart rate, or weighted power without a threshold heart rate | 3 W either way |
| Get stronger | Your most logged loaded lift: estimated 1RM by Epley on sets of 10 reps or fewer (most reps at body weight for bodyweight moves) | 2% either way |
| Keep running or riding | Average time per week | Maintained at 80% or more of the 4 weeks before |
| Keep lifting | Heaviest weight at your usual reps, latest session against the 8 weeks before | Maintained at 97.5% or more |

Too little data gives "Too early to say" rather than a guess. Heat, hills, sleep, and equipment move these numbers too.

## Training path on Today

One marker per day of the block, from saved sessions and recorded activities only. There's no score in it.

- **Height** is that day's planned work: minutes × 1.0 for easy, 1.15 for moderate, or 1.5 for hard, as a share of the heaviest day in the block, with the smallest session at 28% so it's clear of the line. Rest days and skipped sessions sit on the line. A recording with no duration, such as a lift, stands at 28%.
- **Markers:** filled for done, outlined for still to come, a dashed ring for missed or skipped, and a small grey dot for rest. Today is larger, with a soft glow. A dropped or skipped session only speaks for a day if nothing else is on it.
- **Recordings:** an activity on a day with nothing planned counts as done and shows as "Recorded".

**Coach line:** one sentence from the first goal with data, most important first, using that goal's own measure and verdict, in under 20 words.

**Block moons:** a moon's phase is sessions done ÷ sessions planned that week. Dropped and skipped sessions don't count against it.

## Not yet calculated

Saved benchmarks, running routes, weekly training-load trends (including lifting in weekly totals), and weekly review observations. See [ROADMAP.md](ROADMAP.md). Nothing on the Progress screen estimates any of these.
