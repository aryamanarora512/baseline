# Baseline — product brief

> **Superseded by [BASELINE_2.md](BASELINE_2.md) from 5 November 2026.** Baseline is now a training coach for recreational athletes. This brief is kept as the record of the original product.

*Working title, not a checked or registered name. Last updated 17 October 2026.*

Everything in this document is a **hypothesis to validate**. No interviews, pilot users, or results exist yet.

## Current direction (plan of 19 October 2026)

**Initial customer, narrowed:** a self-coached amateur cyclist or triathlete who already records activities and wants an understandable weekly review. Swimming gets proper support; running and strength stay available without elite-level depth.

**Problem:** "I can see the workouts I completed. I struggle to tell whether comparable performances are improving, what affected them, and what small change to consider next."

**Promise:** "See what changed, inspect the evidence, and choose your next step."

Baseline keeps three questions separate:
1. **Volume:** how much did I record? (Progress, built)
2. **Performance:** what changed in similar efforts or repeatable tests? (Benchmarks, Increment 2)
3. **Interpretation:** what's a reasonable next step given my goal, plan, and feedback? (Weekly review, Increment 3; opt-in and editable)

More distance isn't automatically progress. A rest or taper week isn't a failure, and a missing personal record isn't a plateau. Opt-in suggestions are now in scope, but **diagnosis, injury-risk prediction, automatic plan changes, and claims that a suggestion improves performance are not**.

**Context from the plan's research notes (not independently re-verified here):** Strava offers AI activity insights for some sports; Garmin suggests workouts on compatible devices; TrainerRoad detects FTP and adapts plans; Intervals.icu offers free multisport analysis; TrainingPeaks tracks strength and planned-vs-completed. Price or more charts alone isn't a credible differentiator. The bet is the *workflow*: simple multisport weekly review, fair benchmark comparisons, athlete context, and traceable, editable suggestions. That bet is unproven.

---

## Customer and problem (original brief)

**Initial customer:** a recreational or committed amateur athlete who lifts, runs, cycles, or trains for triathlon and wants to understand progress across training phases.

**Problem hypothesis:** "My activities are recorded, but it is difficult to compare the performances that actually matter to me across training blocks, equipment, and recording platforms. I also want straightforward access to my history without a recurring subscription."

**Job to be done:** "When I finish a training block, help me understand what changed in comparable workouts, see the underlying evidence, and choose what to track next."

**What Baseline is not:** it organizes and explains observed performance. It doesn't diagnose health conditions, prescribe training, or decide whether someone is safe to exercise.

## Alternatives people use today

| Alternative | Strength | Friction |
| --- | --- | --- |
| Paper log or spreadsheet | Completely flexible | Comparisons and imports take manual effort |
| Device companion apps (Garmin Connect, Wahoo) | Strong recording and analytics, including power curves and records | The review workflow is theirs; combining sources is harder |
| Subscription workout trackers | Often polished and capable | Some people prefer a one-time purchase |
| **Baseline (proposed)** | Quick logging and file imports, plus configurable, transparent benchmark comparisons between training blocks | Unproven; no live device sync yet |

Existing apps already have graphs, records, power curves, and comparisons. Baseline doesn't claim those are novel, or that it is the first multisport app.

## Differentiation hypothesis: Benchmark Studio ("Compare")

The proposed difference is a **focused comparison workflow** that people can understand and check:

1. Pick a sport and a benchmark you repeat on purpose (3 × 8 min on the trainer, a running route, five-rep squats, a bike-to-run brick).
2. Pick two named training blocks or date ranges.
3. Filter by context you tag yourself: indoor/outdoor, equipment or gym, route, exercise variant, protocol.
4. See matching sessions side by side, session counts per block, the exact records behind each number, and **why every other session was left out**.

Matching uses explicit tags and simple filters, never an opaque model. Results are explained with fixed templates filled in by backend calculations, such as "Your best recorded five-rep squat in this block was X, compared with Y in the previous block, based on N and M matching sessions." Baseline won't equate a change in a measurement with an equal change in fitness, and won't infer that one sport caused a change in another.

Supporting bets: portable history (export and delete anything), visual calm, and a one-time price.

## Assumptions to test

1. Athletes repeat benchmark sessions deliberately often enough to compare blocks.
2. They will tag sessions (route, equipment, protocol) if it takes seconds.
3. Seeing excluded sessions and the reason for each builds trust rather than confusion.
4. File import is an acceptable first path while automatic sync is unavailable.
5. A one-time price of about US$10 is attractive compared with subscriptions.
6. One app covering strength plus endurance is more useful than two separate apps.

## How we'll measure (pilot, once one exists)

Targets aren't set until there is a baseline. Track only these minimal, disclosed events:

- Account created → setup completed (activation)
- First successful import or manual log
- First comparison viewed, and first comparison saved
- Returning to view a saved comparison in a later week

Qualitative: after using Compare, can the person explain *why* two sessions were compared? Do they trust the result?

**Validation plan:** interview 5–8 potential users (amateur triathletes, lifters who run, cyclists who train indoors), then run a small pilot. Record real quotes only, and document one product change caused by feedback.

## Visual tokens

*Revised 21 October 2026 from the athlete's design reference. Every value was sampled from that image; the background was fitted to it by least squares (mean error about 3/255 per channel).*

| Token | Value | Use |
| --- | --- | --- |
| Background | Vertical gradient `#D3362E` → `#432627` (18%) → `#17282E` (32%) → `#1C323A` (48%) → `#153240` (68%) → `#236B86`, plus a rust glow `#DE6028` at (23%, 18%) with radius 0.62 × width, a teal glow `#48B7E2` at 37% at (109%, 79%) with radius 0.75 × width, and fine film grain | Every screen, sheets, and the password-reset web page |
| ink | `#FFFBF4` | Text and icons |
| inkMuted / inkFaint | ink at 80% / 55% | Secondary text / input borders |
| cream / onCream | `#F9EEE2` / `#141413` | Selected chips, primary buttons, and their text |
| chipBorder | ink at 75% | Unselected chips |
| surface / cardBorder | white 8% / white 40% | Translucent cards |
| chartLine | `#F28A35` | Line, line-following fill (55% → 0 over about 90 pt), selected point |
| chartPoint | `#143D63` | Centre of unselected points |
| Gridlines | white 22% dashed (horizontal), white 16% solid (vertical) | Charts |
| danger / info | `#FFA98C` / `#9CCFE6` | Errors and destructive actions / notes |
| Tab bar | `#1E4F63` capsule, white 16% selected pill | Bottom navigation |
| Type | Baskerville (ships with iOS) | Scaled with Dynamic Type |

Results are never conveyed by colour alone: errors say "Error:", selected cards show a heavier border and a "MAIN" label, and the selected chart point is larger and labelled with its value.

## Screen map (iOS)

```
Opening ("See your progress.")
├── Get started → Create account
│     └── Setup: 1 About you → 2 Choose your sport (2 × 2 cards) → 3 Bring in your training
├── Log in
│     └── Forgot password → email link → Django reset page (browser)
└── Main tabs
      ├── Progress   sport tabs from the server's view list; honest empty state
      ├── Activities empty state until import/logging ships
      ├── Compare    how Benchmark Studio works; "Not enough comparable data yet"
      └── Profile    account, edit profile, change sports, connections, export, log out, delete
```

## Provider access (checked 17 October 2026)

- **Garmin Activity API:** requires approval into Garmin's developer program before even an evaluation environment. Delivers FIT/GPX/TCX files, push or ping/pull.
- **Wahoo Cloud API:** Wahoo is "currently limiting use of the API to those who request it". OAuth 2.0; the relevant scope is `workouts_read`. Sandbox and production are separate applications.
- **Consequence:** Baseline has neither approval. The app says "Automatic sync unavailable — import a file instead," never shows a provider as connected, and never asks for Garmin or Wahoo passwords.

## Pricing hypothesis

About US$10, one-time, for core logging, history, and analysis. No checkout is built, and nothing claims paid access exists. "Advanced" means deeper analysis, not a subscription tier. Hosting costs will be measured before promising indefinite hosted sync.
