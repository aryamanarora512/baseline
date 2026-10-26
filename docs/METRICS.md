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

FTP is a dated history the athlete enters. Each ride uses the FTP in effect on its local date. If the ride predates every record, the earliest FTP is used and the screen says so. Baseline never infers FTP from rides.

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

## Not yet calculated

Saved benchmarks, running routes, weekly training-load trends (including lifting in weekly totals), and weekly review observations. See [ROADMAP.md](ROADMAP.md). Nothing on the Progress screen estimates any of these.
