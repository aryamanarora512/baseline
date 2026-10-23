# Next-workout engine

How Baseline chooses the next cycling workout and explains it. Engine `next-1`, ride classification `class-1`, workout library `workouts-1`.

## What it does

```
recorded rides ──► ride summary (import, FTP-independent)
                    │
FTP on ride date ──►├─► classify each ride: recovery · endurance · tempo/sweet spot · threshold · VO2max · unknown
threshold HR ──────►┘
                    │
                    ▼
          rules (first match wins) ──► workout + 2 alternatives + explanation + evidence + limits
                    │
                    ▼
          Recommendation log (one row per situation) ──► athlete accepts (schedules) or dismisses
```

Everything runs on the server in Python. The rules don't use the body measurements stored only on the phone.

## 1. Classifying a recorded ride

From the ride's stored summary and the FTP that applied on its date (`training/next_workout.py: classify`):

| Category | From power (preferred) | From heart rate (no power) |
| --- | --- | --- |
| VO2max | ≥ 8 min above 105% FTP | ≥ 6 min above 106% threshold HR |
| Threshold | ≥ 15 min at/above 91% FTP, or intensity ≥ 0.88 | ≥ 15 min at/above 95% threshold HR |
| Tempo / sweet spot | intensity ≥ 0.76, or ≥ 20 min in tempo | average ≥ 84% threshold HR |
| Endurance | intensity ≥ 0.60 | average ≥ 69% threshold HR |
| Recovery | intensity < 0.60 | lower |
| Unknown | no power and no heart rate, or no FTP / threshold HR set | |

Each ride gets an explanation string such as "27 min at or above 91% of FTP, intensity 0.86". Unknown stays unknown and is disclosed; it is never guessed.

## 2. Rules (`recommend`), first match wins

| ID | When | Suggests | Alternatives |
| --- | --- | --- | --- |
| `build-history` | fewer than 2 rides in the last 14 days | Endurance 60 | Recovery, Endurance 90 |
| `two-hard-sessions` | 2+ hard (threshold/VO2max) sessions within the last 3 days | Recovery spin | Endurance 60, rest |
| `after-hard-session` | last ride was hard, today or yesterday | Recovery (today) / Endurance 60 (yesterday) | the other easy option, rest |
| `unknown-last-ride` | last ride's intensity unknown, today or yesterday | Endurance 60 | Recovery, Sweet spot |
| `returning` | last ride 7+ days ago | Endurance 60 | Recovery, Endurance 90 |
| `quality-due` | last hard session 2+ days ago (or none) | the quality type done **least recently**: Sweet spot 3 × 10, Threshold 2 × 15, or 40/20s | Endurance 60, another quality type |
| `between-hard-sessions` | otherwise (recent hard day, easy day since) | Endurance 60 | Recovery, Endurance 90 |

The rules never escalate intensity on sparse data, never react to a flat FTP line, and never produce a risk score.

**Data support** (shown with every suggestion): rides with a known intensity in the last 21 days. 6 or more is sufficient, 3–5 limited, fewer than 3 insufficient.

**Always-shown limits:** the engine doesn't know how you feel, your sleep, your goal event, or a coach's plan. Pain or illness needs a professional. Only rides are considered so far. The rules are heuristics not yet reviewed by a coach.

These thresholds are **product heuristics**, versioned and testable, not established physiology. They should be reviewed with a qualified endurance coach before wider release.

## 3. Workouts

`training/workouts.py` defines each workout as steps relative to FTP (steady or ramped). Planned **intensity and load** are computed by running the workout's second-by-second targets through the *same* `ride_analysis` functions used for recorded rides, so planned and recorded numbers mean the same thing. For example, 40/20 efforts plan at intensity 0.85 and load 71.

## 4. Why rules first, and how a trained model comes later

There is no labelled data yet. A model needs examples of the form "in this situation, this was the right next session", plus what happened afterwards. A model trained on nothing would be a less transparent rule set. So:

1. **Now: log everything.** `Recommendation` stores, per situation: date, engine version, rule, workout, alternatives, the evidence (rides with categories and intensities), and the athlete's response (accepted / dismissed / which workout was chosen). All of it is included in the athlete's data export (`recommendations`).
2. **Next: outcome signals.** Post-workout check-ins (planned vs completed, effort 1–10, how it felt) and benchmark results (Increments 2–3) attach outcomes to each logged decision.
3. **Then: a first model, kept honest.**
   - *Candidate:* predict the reported effort, or completion, of a planned session from features known **before** it (recent load and intensity distribution, days since the last hard session, prior effort on similar sessions). Use regularised logistic or ordinal regression, compared against a "median of similar past sessions" baseline.
   - *Evaluation:* split chronologically (train on earlier weeks, test on later ones), fit preprocessing on training data only, and report mean absolute error and calibration. Never use the session's own power or heart rate as an input.
   - *Role:* the model **informs** the rules (for example "this session is likely to feel 8/10 given your week"). It does not replace them, because predicting effort is not the same as knowing which workout improves fitness.
   - Personal models need many weeks of one athlete's data. Pooling athletes needs consent and evaluation on unseen athletes.
4. **Goals in your own words (an LLM, later and opt-in).** A text or voice box where the athlete describes goals ("70.3 in June, my bike is my weakness, 8 hours a week"). A language model turns this into a **structured goal** (event, date, discipline focus, weekly hours), validated against a schema. The deterministic engine and later model use that structure, for example to weight quality types or to taper before the event. The language model never computes statistics, invents numbers, or changes the plan by itself. It receives only what the athlete typed plus approved summaries, never raw files or location. It requires explicit opt-in before anything is sent to an external provider, and it falls back to manual goal entry if no provider is configured.

## 5. Where to change things

| To change | Edit | Then |
| --- | --- | --- |
| A ride metric | `training/ride_analysis.py` | bump `CALCULATION_VERSION`, run `manage.py recompute_ride_summaries` |
| How rides are categorised | `next_workout.classify` | bump `CLASSIFICATION_VERSION` |
| Which workout a situation gets | `next_workout.recommend` | bump `ENGINE_VERSION` (old log rows keep their version) |
| The workouts | `training/workouts.py` | bump `LIBRARY_VERSION` |

Every rule has a scenario test in `training/tests/test_next_workout.py`.
