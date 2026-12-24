# Baseline 2.0: audit, migration plan, and architecture

Baseline is becoming a personal training coach for recreational athletes, built on the app that already exists. This document records what was found in the repository on 5 November 2026, how the existing app maps onto the new product, and what gets built in which order. Decisions and their reasons are in [DECISIONS.md](DECISIONS.md) (044 onwards).

## 1. What actually exists

| Area | What the repository has | What that means for the pivot |
| --- | --- | --- |
| App | Native SwiftUI, iOS 17 target, Swift 6, Swift Charts, Metal scroll blur, a custom tab bar | Not a web app. Anything in the brief that assumes a browser is adapted (section 6) |
| Backend | Django 5.2, DRF, knox tokens, pure-Python analytics modules, each versioned | Kept as is. The planner and coach go here |
| Database | SQLite in development, PostgreSQL 16 in CI, migrations 0001–0005 | New tables are added, and existing ones aren't altered |
| Data on this Mac at the audit | 3 accounts, 345 activities (187 with samples), 852 lifting sets, 4 FTP records | Preserved. Copy kept at `backend/db.pre-2.0-backup.sqlite3` (ignored by git) |
| Analytics | Ride analysis, FTP estimate, power curve, cycling trend, running explorer, lifting progress, effort calendar, block comparison, triathlon balance | All kept and still reachable |
| "Coach" so far | Rule-written sentences (`overview.py`) and a rule-based ride suggestion (`next_workout.py`) | No language model exists yet. These become the coach's tools and its fallback |
| Tests | 244 backend and 47 iOS before the pivot, run by CI on every push | Now 310 and 63 |
| Deployment | Docker image, gunicorn, and HTTPS settings ready, but not deployed | The API runs only on this Mac, which matters for voice and the local model |
| Machine | Apple M3 Pro, 18 GB memory, 16 GiB free disk, no NVIDIA GPU. Ollama, whisper, and Docker aren't installed | Sets the size of model that can run (section 5) |

## 2. Migration plan

**Rules for every step:** work on the `baseline-2.0` branch, use reversible migrations, never reset the database, and never replace something working with a mockup.

The first migration (`training/0006_training_plans`) only creates tables. It was run forwards, backwards, and forwards again on a copy of the real database, and row counts for accounts, activities, samples, sets, FTP records, schedules, and recommendations stayed identical at each step.

| Milestone | Goal | State |
| --- | --- | --- |
| M0 | Audit, plan, checkpoint | Done: this document, commit `b2dd13d`, database copy |
| M1 | Today, navigation, goal onboarding, availability, time budget, workout visualization, analytics preserved | Mostly done. Still to do: motion polish, Profile sections for goals and equipment, event dates in the flow |
| M2 | A real planner. Acceptance: running and lifting at 5 h/week gives a saved plan within budget | Passes with `planner-2`, which builds across the weeks of a block (decision 057). Moves, one-off unavailable days, and short days work. Still to do: upper/lower lifting, moves between weeks |
| M3 | Conversational coach, local model, tool calls, proposals, approval, undo. Acceptance: "I cannot train Thursday; move my workout" changes the schedule only after approval | **Passes.** Rules, then `qwen3:8b` on Ollama. Open: deciding where the model runs once deployed |
| M4 | Voice. Acceptance: on the intended device a spoken request becomes an actionable proposal | Built, **not yet proven**: the simulator can't recognise speech on-device, so this needs your iPhone |
| M5 | Adaptive progression | Lifting targets already come from logged sets. The rest isn't started |
| M6 | Coach customization and knowledge. Acceptance: changing an approved rule changes behaviour observably, without changing model weights | Not started |

## 3. Where each screen went

| New tab | Built from | Notes |
| --- | --- | --- |
| **Today** (new, opens first) | `TodayScreen`, `TrainingPathView`, `WorkoutShape`, `LiftBars`, `CoachInsightRow` | Compact focus, the block as a path, the next session, and one line on your goals. Without a plan, it offers to build one and keeps `NextSessionCard` if a usual week exists |
| **Plan** (new) | `PlanScreen`, `WeekBoard`, `PlanSessionDetail`, `PlanSetupFlow` | Hold and drag a block to move a session. Replaces `WeeklyScheduleEditor` as the main way to schedule; the editor still works until a plan exists |
| **Progress** | `GoalProgressSection`, `ProgressScreen`, `TrainingConstellation`, `SportProgress`, and every chart | Opens with your goals. Same analytics below, with **History** and **Analyze** one tap away |
| **Profile** | `ProfileScreen`, `TrainingZonesView`, `SportPickerView`, `MeasurementsForm`, `DataSourcesView` | Gains "Change goals or days". Still to come: units and preferences grouped, AI and privacy settings |
| **Coach** (on every tab) | `CoachScreen`, `CoachOrbButton`, `ProposalView`, `WeekBoard`, `VoiceCapture` | The sphere beside the tab bar, and a card on Today |

| Existing piece | Decision |
| --- | --- |
| `WeeklySession` (usual week) | **Kept.** Used until a plan exists, and it prefills the new setup. A plan takes priority, so the overview and Today can't disagree |
| `PlannedWorkout` and `NextWorkoutView` | **Kept.** Reachable from Analyze → "Suggested next ride". M2 should feed this engine into the planner's ride choice |
| `WorkoutProfileChart` | **Kept** for FTP-based workout detail. `WorkoutShape` is the simpler one that works without an FTP |
| `Profile.goal` (free text) | **Deprecate later.** Left in place, and superseded by `TrainingGoal` |
| Swimming and triathlon | **Analytics kept, not planned.** A triathlete's suggested sports become running and cycling, and the setup says swims stay in Progress |
| Analyze's "Review" and benchmark placeholders | **Move or remove in M1,** since the plan and coach take over much of their purpose |

## 4. Architecture

```mermaid
flowchart TB
    subgraph iPhone["iPhone (SwiftUI)"]
        Tabs["Today · Plan · Progress · Profile"]
        Setup[PlanSetupFlow]
        Shape[WorkoutShape, LiftList]
        Voice["Voice: AVAudioEngine and on-device Speech"]
        CoachUI["Coach, on every tab"]
        Local[("Body measurements: on the phone only")]
    end

    Tabs --> API
    Setup --> API
    Voice -- "transcript text only" --> CoachUI
    CoachUI --> API

    subgraph Django["Django + DRF, on the Mac for now"]
        API[Views: every query starts from the signed-in athlete]
        Service[plan_service.py: the database side]
        Planner["planner.py, plan_templates.py: pure, deterministic"]
        Analytics["progress, ride_analysis, strength, thresholds, overview…"]
        DB[(SQLite here, PostgreSQL deployed)]

        Changes["plan_changes.py: pure, deterministic"]

        subgraph Coach["coach app"]
            Orchestrator[service.py: one message at a time]
            Provider["Understanding: rules, then the model"]
            Tools["tools.py: one fixed form, everything checked"]
            Proposals["CoachActionProposal: validate, show, approve, undo"]
            Config["Version-controlled coach rules"]
            Knowledge["Knowledge Studio (M6)"]:::later
        end
    end

    API --> Service --> Planner
    API --> Analytics
    Service --> DB
    Analytics --> DB
    API --> Orchestrator
    Orchestrator --> Provider
    Provider --> Tools
    Orchestrator --> Changes
    Orchestrator --> Proposals
    Orchestrator --> Analytics
    Proposals --> Service
    Config --> Provider
    Knowledge --> Provider
    Provider -- "this machine only" --> Ollama["Ollama and qwen3:8b"]

    classDef later stroke-dasharray: 5 5
```

Dashed boxes aren't built. The boundary that matters: **the model can only ask.** It reads the facts it's given and answers with one checked action. Only `plan_changes` works out what that does to a week, and only the athlete's tap saves it. If the model is down, the rules carry on and the coach says so.

## 5. Local AI: what's running, and why

Decided by measuring, not by reputation. The numbers are in [DECISIONS.md](DECISIONS.md) (051).

**Runtime:** Ollama on the Mac, listening only on `127.0.0.1`, with its cloud features off. Only Django talks to it. Each iPhone stores nothing and sends text.

**Model:** `qwen3.5:9b` since decision 062 (Apache 2.0, 6.6 GB on disk with its image encoder). Before that, `qwen3:8b`: 5.2 GB on disk, about 5.6 GB in memory while loaded. A clear sentence never reaches it, because the rules answer first.

**How it's used:** it answers in a fixed JSON form that Ollama enforces, and that answer becomes one checked action. Its words reach you in only one case, a general training question, and then only if every number in them was in what it was given.

**Customization, in order:**
1. Version-controlled rules: `coach/config/understanding.md`, `coach/config/answering.md`, and the session library. Editable without touching scheduling code.
2. Knowledge Studio (M6, not built): developer-only, with sources, revisions, and approve/reject.
3. LoRA only later, and only if an evaluation shows the first two aren't enough. Private conversations and unverified answers are never used for training.

**The open question:** a model on this Mac only works while the Mac is reachable. Once deployed, the server needs its own model or a hosted one, and that's a cost decision. Your iPhone 14 Plus can't run Apple Intelligence, so Apple's models aren't an option for it. They're a future option for iPhone 15 Pro and later.

## 6. Where the brief assumed something else

| The brief suggested | This repository | Plan |
| --- | --- | --- |
| Browser `MediaRecorder` and Safari compatibility | Native app | `AVAudioEngine`, with the system microphone permission prompt |
| `faster-whisper` or `whisper.cpp` on a server | Apple's on-device recognition is available to a native app | **On-device `SFSpeechRecognizer`.** It requests on-device recognition only, refuses to use a server, and stores nothing. iOS's own permission prompt still says speech data goes to Apple; see decision 053 |
| `SpeechSynthesis` for spoken replies | Native app | `AVSpeechSynthesizer`, optional and interruptible |
| Reusable web components, `Page` layouts | SwiftUI views | Same idea, in `Design/` and `Screens/` |
| Mobile insets checked in a browser | iOS safe areas | Checked on simulators. M4's voice acceptance needs a real iPhone |

## 7. The first slice

**The problem:** the app could analyze training but couldn't tell you what to do next week. The smallest real connection between onboarding, goals, and a plan had to work end to end, on real data, without breaking anything.

**The flow:**

```mermaid
sequenceDiagram
    participant A as Athlete
    participant F as PlanSetupFlow
    participant S as Django
    participant P as planner.py
    A->>F: sports, goal, experience, days, time, equipment
    F->>S: PUT /training-setup/
    Note over S: Goals, availability, and setup saved.<br/>A changed goal is ended, not edited
    F->>S: GET /plan/proposal/
    S->>P: build(setup)
    P-->>S: a week, assumptions, notes
    S-->>F: shown, with nothing saved yet
    A->>F: Start this plan
    F->>S: POST /plan/
    Note over S: One transaction: the old plan is marked replaced<br/>and kept, then the new sessions are saved
    A->>S: GET /today/
    S-->>A: today's session, its shape, what's next
    A->>S: POST /plan/sessions/{id}/status/
    Note over S: Records what you said. It never invents an activity
```

**What's still incomplete:**
- Sessions move only within their week.
- A replaced plan is kept, but there's no Undo button for it.
- All weeks are the same except the lighter last one. Progression comes in M5.
- When the last week ends, Today offers a new block rather than rolling on by itself.
- The server accepts an event date on a goal, but the flow doesn't ask for it, because the planner doesn't use it yet. Asking would imply it did.
- Running has no pace targets, because Baseline doesn't calculate running zones yet. Runs go by feel, and that's stated.
- Notifications aren't built, and nothing claims they are.
- The planner's rules are ordinary, conservative defaults. **No coach has reviewed them.**
