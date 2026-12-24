# Baseline

Your personal training coach, built around your life. Tell Baseline your sports, your goal, and your time, and it builds a manageable plan, shows you what to do today, and keeps the analysis of everything you've done.

**[Download Baseline for Mac](https://github.com/aryamanarora512/baseline/releases/latest/download/Baseline-mac-apple-silicon.dmg)** (free, 23 MB, Apple silicon, macOS 14 or later). [How to install it](#install-on-a-mac).

![Today, the plan, progress, and the coach in the Mac app](docs/images/mac-app.png)

*The sample athlete that comes with the app. The training is invented; every number on these screens was worked out from it by the algorithms below.*

## The algorithms

Baseline is the algorithms; the screens only draw what they return. All of them run on your Mac. They are plain Python with no hidden scores: each is a set of rules you can check by hand, with its method in [docs/METRICS.md](docs/METRICS.md) and its tests beside it.

| Algorithm | What it does | Code |
| --- | --- | --- |
| **Training planner** | Builds a four-week block from your sports, goal, days, and hours. It scores every way to arrange the week (up to 5,040) and keeps the one that breaks the fewest rules of thumb. Never over your time, never two hard days in a row, no run more than 10% past your recent longest, three building weeks and a lighter one | [planner.py](backend/training/planner.py), [plan_templates.py](backend/training/plan_templates.py) |
| **Plan checker** | Checks every finished plan and every edit against those rules again before it's shown or saved, whoever asked for it, the coach included | [plan_checks.py](backend/training/plan_checks.py), [plan_changes.py](backend/training/plan_changes.py) |
| **Ride analysis** | Works second by second: weighted power (30-second rolling, fourth-power mean), best power from 1 second to 4 hours, zones, and how far heart rate drifts from power. Never averages across a stop, and never counts missing data as zero | [ride_analysis.py](backend/training/ride_analysis.py) |
| **Fitness trend** | Compares your power at the same heart rate week by week, smoothed with a Gaussian kernel that weights weeks by riding time and never runs past the data. Estimates FTP from your best 20-minute efforts, and shows nothing when there isn't a believable trend | [cycling_trend.py](backend/training/cycling_trend.py) |
| **Effort points** | One scale for a ride, a run, a swim, and a lift, from power, then heart rate, then time, and it says which it used | [effort.py](backend/training/effort.py) |
| **Goal verdicts** | One measure per goal and a plain answer (improving, holding, slipping) with published thresholds, or "too early" when there isn't enough data | [goal_progress.py](backend/training/goal_progress.py) |
| **Lift targets** | Estimates your one-rep max (Epley), then sets the next weight and reps by double progression from what you actually lifted | [strength.py](backend/training/strength.py) |
| **Grounded coach** | Rules answer first and work with no AI at all. With a local model, it finds matching research entries and your own documents (BM25), code works out every weight and watt, and a sentence with a number that has no source is taken out before you see it | [dialogue.py](backend/coach/dialogue.py), [retrieval.py](backend/coach/retrieval.py), [training_math.py](backend/coach/training_math.py) |
| **FIT reader** | Reads the files bike computers and watches record, written from the published protocol and tested against Garmin's own SDK | [fit_format.py](backend/training/fit_format.py) |

What they're tested on: 180 invented athletes and 600 random setups for the planner, hand calculations for the analysis, and a year of invented training for everything together. **No coach or sports scientist has reviewed the training rules**, and nobody has yet shown they make anyone fitter.

## Install on a Mac

1. [Download the DMG](https://github.com/aryamanarora512/baseline/releases/latest/download/Baseline-mac-apple-silicon.dmg), open it, and drag Baseline to Applications.
2. Open Baseline. macOS will say it can't verify the app, because it isn't signed with a paid Apple developer certificate. Close that message, go to **System Settings → Privacy & Security**, scroll down, and click **Open Anyway**. You only do this once.
3. To see the algorithms at work straight away, choose **Sample Athlete → Open a Year of Sample Training** in the menu bar. Or press **Get started** and bring your own `.fit` files.

Everything stays on your Mac: the app runs its own private server, reachable only from that Mac, and keeps its data in `~/Library/Application Support/Baseline`. To remove it completely, delete the app and that folder.

The coach works as it is. To let it talk things through as well, install [Ollama](https://ollama.com) and its model (6.6 GB): `ollama pull qwen3.5:9b`. The app finds it by itself. Files you put in the coach's documents folder (Help menu; Markdown or text) are used from the next message.

## How it's built

Building the backend with claude code. Using Django's ORM for the database structure. Using React for the web profile and Swift for the iOS app.

The plan and architecture are in [docs/BASELINE_2.md](docs/BASELINE_2.md).

## Status

| Area | State |
| --- | --- |
| Goals and availability: sports, main and secondary goal, experience, days, weekly time, equipment; prefilled from your sports, usual week, and recorded training | Working, tested |
| Training plan: running, cycling, and weightlifting, from a deterministic planner (`planner-2`) and a library of 24 sessions. Hard work builds over three weeks, then a lighter one; runs stay within 10% of your longest recent run; never over your time budget; every plan checked before it's saved | Working, tested on 180 invented athletes and 600 random setups; **rules not reviewed by a coach** |
| Today: today's session and one action, the training block as a flowing path (real sessions only, no score), the next session, and one line on your goals | Working, tested |
| Plan: a visual week, each session in full, done, skipped, missed, and moved. Hold and drag a block to move a session | Working, tested |
| Coach, on every tab: say or type what's different, watch the week change, then approve or undo. Rules first, then `qwen3.5:9b` on Ollama (decision 062), falling back to rules if the model can't be reached | Working, tested on 79 sentences written by one person |
| Coach as a training partner: "I played soccer, should I still train?", "How am I doing?" as a report with charts, "Design a workout", a 15-minute recovery routine, what you did this week, how to improve, and honest answers about triathlon and swimming. Every reply comes from your plan and recordings; any change it suggests still needs your approval | Working, tested on 50 questions written by one person |
| Coach in conversation: talk it through ("is a sub-4:30 Ironman bike and a 2:50 marathon realistic?", "how do I improve my squat and my FTP?") and the model replies, remembering the conversation while the coach is open. It draws on the library and your documents and cites them; race maths, working weights, and watt ranges come from code; every number is checked; talking changes nothing | Working; with `qwen3.5:9b`, 19 of 30 live replies passed every check on 10 tuning conversations and 10 of 12 on 4 held back, all written by one person (decisions 061–063) |
| Coach documents: drop PDFs, Markdown, or text into `backend/coach/documents/` and the coach in conversation draws on them from the next message, citing the page. Retrieval, not training: take a file out and it's gone from every answer | Working for text and Markdown, tested with invented documents. **PDFs need `pypdf`** (`pip install -r requirements.txt`), which isn't installed yet |
| Coach knowledge: 39 entries from 47 papers, each checked against PubMed. Answers are the library's own words, picked by the model, with the papers one tap away; off-topic questions are declined | Working, tested on 92 questions written by one person; **entries written from abstracts, not reviewed by a person** |
| A new plan from one sentence ("improve my FTP, four hours a week, I lift twice"): built, checked, and explained, then reviewed before anything is saved | Working, tested |
| Progress opens with your goals: one measure per goal and a plain verdict | Working, tested |
| Voice: push-to-talk, recognised on the iPhone, optional spoken replies | Built, **not yet proven**: only the refusal path has been seen, because the simulator can't recognise speech on-device |
| Account: sign up, log in, log out, password reset, delete account | Working, tested |
| Profile: name, time zone, units, goal (editable) | Working, tested |
| Sport selection: 2 × 2 cards, main + additional sports, powerlifting emphasis | Working, tested |
| Data export (JSON): account, profile, activities, file provenance, goals, plans | Working, tested |
| FIT import (rides, runs, pool/open-water swims, multisport) with preview and duplicate checks | Working, tested **with synthetic files only**; real device exports not yet tried |
| Manual rides, runs, swims; edit and delete | Working, tested |
| Progress: weekly cycling/running/swim/triathlon charts, evidence per week, table view | Working, tested |
| Body measurements (height, weight, birth year, resting HR, inseam, bike, crank): **stored only on the iPhone**, never sent to the server | Working, tested |
| Ride analysis from FIT samples: power and heart-rate charts, zones, weighted power, intensity, load, best efforts, decoupling | Working, tested; **one real ride** (Wahoo ELEMNT RIVAL) reconciled with the device's own numbers, see [ROADMAP](docs/ROADMAP.md) |
| Training zones: FTP, threshold and maximal heart rate, each with a chart of ride markers (best 20/5-min power, power at a heart rate, Zone 2 power, peak heart rates), a suggestion you can accept, and the zones they produce | Working, tested **with synthetic rides only** |
| Next workout: rule-based suggestion with explanation, evidence, alternatives, scheduling, and a decision log | Working, tested; rules not yet reviewed by a coach |
| Weightlifting: **+** → choose activity → pick exercises (7 in the catalog) → weight and reps on a detented dial; per-exercise charts (estimated 1RM, heaviest weight, volume; reps for bodyweight moves) and history | Working, tested |
| Progress tab: an 8-week training calendar (14 × 4, contributions-style, one blue scale by **effort points**: time × intensity × sport weight), links to History and Analyze, and per-sport analysis: cycling power by heart-rate zone as smooth toggleable curves, an FTP estimate, a zone 2 target, tips, and a power curve with a 5 s / 1 min / 5 min / 20 min fingerprint, running pace-vs-heart-rate explorer, weightlifting rep records and record timeline, triathlon discipline balance with brick workouts | Working, tested **with a synthetic year** (`manage.py load_synthetic_year`) |
| Analyze → Compare: any two training blocks side by side | Working, tested with a synthetic year |
| Analyze: saved benchmarks and Weekly review | Explained, but not built yet (Increments 2–3) |
| Benchmarks, check-ins, custom exercises, lifting CSV import | Not built yet; see [docs/ROADMAP.md](docs/ROADMAP.md) |
| Garmin / Wahoo automatic sync | Unavailable: both require developer approval we don't have |
| Mac app: the same screens with the server and every algorithm inside, as a DMG. Works offline, with a labelled sample athlete to explore | Working, tested on one Mac (Apple silicon, macOS 26). Not notarised by Apple, so the first launch needs allowing. Push-to-talk is **untested on a Mac** |
| Deployment: Docker image, gunicorn, HTTPS settings, health check | Ready and checked locally; **not deployed** (runs only on the development Mac) |

Docs: [Baseline 2.0 plan](docs/BASELINE_2.md) · [coach knowledge](docs/COACH_KNOWLEDGE.md) · [design rules](docs/DESIGN.md) · [original product brief](docs/PRODUCT.md) · [metric definitions](docs/METRICS.md) · [next-workout engine](docs/NEXT_WORKOUT_ENGINE.md) · [roadmap](docs/ROADMAP.md) · [iPhone and deployment](docs/DEPLOYMENT.md) · [decision log](docs/DECISIONS.md)

## Architecture

```mermaid
flowchart LR
    subgraph iPhone
        UI[SwiftUI screens] --> S[Session<br/>@MainActor]
        S --> C[APIClient]
        S --> K[(Keychain<br/>device token)]
    end
    C -- "HTTPS JSON<br/>Authorization: Token …" --> API
    subgraph Django["Django + DRF (Python)"]
        API[accounts + training views] --> R[progress.py, sports.py<br/>pure functions]
        API --> F[fit_import.py<br/>Garmin FIT SDK]
        API --> DB[(PostgreSQL / SQLite)]
        P[Password-reset web page] --> DB
    end
    Mail[Email link] --> P
```

- **One backend, one source of truth.** Django owns accounts, validation, and every derived value (for example, which sport views a person sees). The app displays what the server returns.
- **Authentication:** Django's password hashing and validators, plus per-device tokens from [django-rest-knox](https://github.com/jazzband/django-rest-knox). The server stores only a hash of each token; the app keeps the token in the iOS Keychain.
- **Analytics** are pure Python functions (`training/progress.py`) with no HTTP or database code. Every response carries its definition, unit, time zone, week start, and calculation version. See [docs/METRICS.md](docs/METRICS.md).
- **Imports** are parsed in memory with Garmin's FIT SDK and saved in one transaction: every session in a file, or none. The Mac app uses Baseline's own reader instead, because the SDK's licence doesn't allow passing it on.
- **Mac app:** the iPhone app's own SwiftUI code, built with Mac Catalyst, starts the Django server as a private process inside the app (`ios/Baseline/Mac/`, `backend/desktop/`, `mac/build-dmg.sh`). See decision 065.
- **Plans** are built by `training/planner.py`, pure Python that never touches the database, from sessions defined in `training/plan_templates.py`, and checked by `training/plan_checks.py`. `plan_service.py` handles saving. Rules are in [docs/METRICS.md](docs/METRICS.md#training-plan-planner-2-templates-2).
- **Coach knowledge** lives in `coach/library/` as plain files, searched by `coach/knowledge.py`. See [docs/COACH_KNOWLEDGE.md](docs/COACH_KNOWLEDGE.md).
- **Coach documents:** PDFs, Markdown, or text dropped into `coach/documents/` are read into passages by `coach/documents.py` (kept out of git). `coach/retrieval.py` finds the library entries and passages that match a message for the coach in conversation, and the reply cites them. Lift and FTP numbers come from `coach/training_math.py`. See decision 063.
- **Coach replies** beyond schedule changes (readiness, progress report, workouts, recovery, recent training) are written by `coach/conversation.py` from real data. The model only says which kind of question it is. See decision 058.

```
backend/
  config/               settings, URLs
  accounts/             users, profiles, auth, export
  training/             activities, FIT import, analytics, planner, fixtures
  desktop/              what only the Mac app uses: launcher, sample athlete, reset without email
mac/                    build-dmg.sh: builds the Mac app and its DMG
ios/                    Xcode project: Baseline (app) and BaselineTests
  Baseline/Networking   models, API client, Keychain, session state
  Baseline/Design       colours, type, buttons, chips, sport illustrations
  Baseline/Screens      welcome/auth, setup, Today, Plan, Progress, History, Add training, Analyze, Profile
docs/                   product brief, metrics, roadmap, decision log
```

## Run it locally

You need macOS with Xcode 26+ and Python 3.12+.

**1. Backend**

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp ../.env.example ../.env
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Leave it running. Emails, including password-reset links, print in this terminal.

**Optional: invented training data to explore with.** Sign up in the app first, then:

```bash
cd backend
.venv/bin/python manage.py make_fit_fixtures --out ../fixtures/fit
.venv/bin/python manage.py load_synthetic_activities --email you@example.com
```

Each activity is named "Synthetic …" and noted as invented. Remove them with `--remove`. The generated `.fit` files can also be imported one at a time through the app (drag one onto the simulator to put it in Files).

**2. iOS app**

Open `ios/Baseline.xcodeproj` in Xcode, choose an iPhone simulator, and press **Run** (⌘R). The Debug build talks to `http://localhost:8000`, which the simulator can reach directly.

To sign a simulator in without a password during development (Debug builds and `DJANGO_DEBUG=1` only; the token is an ordinary one, revoked by logging out):

```bash
TOKEN=$(cd backend && .venv/bin/python manage.py dev_token 5) && SIMCTL_CHILD_BASELINE_DEV_TOKEN="$TOKEN" xcrun simctl launch --terminate-running-process booted io.github.aryamanarora512.baseline
```

Or from the terminal:

```bash
xcodebuild -project ios/Baseline.xcodeproj -scheme Baseline -destination 'platform=iOS Simulator,name=iPhone 17 Pro' build
```

**On your own iPhone:** run `backend/scripts/serve-lan.sh` instead of `runserver`, connect the phone, enable Developer Mode, and press Run in Xcode with the phone selected. The Debug build reaches the Mac at `http://<Mac name>.local:8000`. Step-by-step instructions, including the network caveats, are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## The coach's model

The coach works without this: it falls back to its rules and says so. For the model:

```bash
brew install --cask ollama-app
```

```bash
ollama pull qwen3.5:9b
```

```bash
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 OLLAMA_KEEP_ALIVE=30m ollama serve
```

To score understanding against the test sentences (add `--holdout` only to report results, never to tune):

```bash
cd backend && .venv/bin/python manage.py coach_eval --model qwen3.5:9b
```

To score answers from the knowledge library, with and without the model:

```bash
cd backend && .venv/bin/python manage.py knowledge_eval --model qwen3.5:9b
```

To score the kind of reply to questions a triathlete asked, for an invented athlete:

```bash
cd backend && .venv/bin/python manage.py conversation_eval --model qwen3.5:9b
```

To score the coach in conversation (decisions 061 and 063): ten conversations, such as two Ironman targets, a pace with no unit, "I'm exhausted but don't want to miss intervals", and improving a squat and an FTP, checked for meaning, with every reply saved for reading. `--runs 3` repeats each, since replies vary; `--think` tries thinking mode; `--holdout` runs the four held back from tuning (now used once, so write new ones before fixing what they found):

```bash
cd backend && .venv/bin/python manage.py dialogue_eval --runs 3
```

To score how onboarding reads the open answer ("what are you really after?") into goals, dates, days, and limits:

```bash
cd backend && .venv/bin/python manage.py onboarding_eval --model qwen3.5:9b
```

To score whole plans against the rules from the library, for 180 invented athletes:

```bash
cd backend && .venv/bin/python manage.py plan_eval
```

To see what the coach can draw on from its documents folder, and what a question would find there and in the library (decision 063):

```bash
cd backend && .venv/bin/python manage.py coach_documents --search "how heavy should I squat"
```

To write fine-tuning prompts from the invented tuning conversations, exactly as the app sends them, for a person to answer (`--draft` adds the model's reply to correct):

```bash
cd backend && .venv/bin/python manage.py coach_sft_export sft.jsonl
```

The model's instructions are in `backend/coach/config/`. Settings: `COACH_PROVIDER` (`ollama` or `rules`), `COACH_MODEL` (default `qwen3.5:9b`), `OLLAMA_URL`, and `COACH_DOCUMENTS_DIR`.

## Tests

```bash
cd backend && .venv/bin/python manage.py test
```

590 tests, including:
- **Mac app (decision 065):** Baseline's FIT reader gives the same answer as Garmin's SDK on every kind of sample file, and its words are the SDK's words; big-endian files, developer fields, and compressed timestamps are read, and damaged ones refused; the sample athlete exists only in the Mac app, opens only for the app that started the server, is labelled throughout, and never touches a real account; the password-reset page opens without email, and nothing else can be opened that way.
- **Guidance and numbers for the coach (decision 063):** documents become passages with their page, minus running headers, footers, and page numbers; a new file is used from the next message, a removed one is gone, and an unchanged one isn't read again; a scan or empty file says why it can't be used; a two-part question finds guidance for both parts, a one-topic message isn't split, a vague one gets nothing loose, and a change of subject leaves the old guidance behind; only what was found can be cited; "100 kg for 5" gives a 117.5 kg estimate and 92.5–97.5 kg for sets of 4–6, by the app's own formula; FTP zones come from the planner's; a weight with no reps or unit, or no FTP, becomes a fact that says so; bold is removed and list lines survive a removed sentence.
- **The coach in conversation:** each of the seven conversations is talked through, never sent to a fixed reply, and changes nothing; a plain command still goes to rules with no model call; race targets reach the model worked out (40.0 km/h, 4:02 per km), legs of one race are never a choice, past results aren't targets, and a pace with no unit is flagged; a number with no source is rewritten or removed, as is praise for pushing through exhaustion, a verdict on a target, or a re-asked date; history is validated and never stored; talking about a goal offers a plan but builds nothing.
- **Onboarding as a conversation:** typed answers read by rules (a birth year works for an age, "4–5 hours" is 4, "weekdays except Wednesday"); under 13s are told Baseline isn't for them, and the age is never stored on the server; the setup it reads is one the forms would accept, and saving it starts a plan; two goals and no favourite asks which matters most; a model's goal, date, day, or session length is dropped unless the athlete's own words back it, a month it didn't name never becomes a race day, and days they *can* train are never taken as days they can't; safety comes from rules even when the model says nothing; nothing is saved, and the open answer is in no table afterwards.
- **Coach as a training partner:** "2 hours of soccer" is about legs, not time, and sleep hours aren't training minutes; a rest day is named and recovery offered; a hard day right after a big game is eased only with approval, and one days later stays; a short night never claims a second session; a designed workout swaps in only with approval and keeps its sport; the report draws real recordings; swims count but never reach the plan.
- **Knowledge library:** every entry and source loads and links up, a draft is never served, unknown sources and fields are refused, off-topic questions find nothing, a model's own words never reach the athlete (only the library's), and questions about their own plan or numbers skip the library.
- **Session library and planner-2:** every session fills its time at every length and week, ladders only add work, alternatives end somewhere a beginner can go, hard work grows across a block, runs stay within 10% of the longest recent one, sweet spot without an FTP becomes tempo and says so, and 600 random setups all pass every whole-plan check.
- **A plan from one sentence:** understood, built, and explained; nothing saved until it's started; the week it showed is the week that gets built.
- **Training path:** every day once, matching saved sessions; rest on the line; done, missed, and skipped told apart; recordings count; other athletes' never appear; the coach line stays about a goal and under 20 words.
- **Coach:** nothing changes until approved; approve then undo restores every field; a stale proposal is refused; invalid model output, impossible changes, and other athletes' sessions all change nothing; symptoms are handled before any model; invented numbers never reach the athlete; everything keeps working with the model down.
- **Changing a week:** lost time is never made up, finished sessions never move, hard sessions stay apart unless asked for, a lift outlasts an easy ride, and `validate` catches every kind of bad edit.
- **Goals:** each measure against known numbers, published thresholds, "too early" rather than a guess, and other athletes' data never counting.
- **Planner:** never over budget across hundreds of combinations of experience, time, goals, and days; only available days used; hard sessions never side by side; beginners with no hard sessions and few short ones; too little time or too few days said plainly; the same input giving the same week.
- **Plan journey:** setup → proposal (saves nothing) → plan → Today through the real endpoints; old goals and plans kept; finished sessions surviving a new plan; recorded activities completing sessions; missed sessions not made up; no invented lift targets or watts; other athletes' plans unreachable.
- **Accounts:** isolation, hashed tokens, per-device logout, expiry, rate limits, the reset-link lifecycle, deletion.
- **Import:** rest and drills excluded from swim time, damaged and wrong files rejected with nothing saved, re-importing the same file adds nothing, multisport legs counted once.
- **Ride analysis:** pauses never bridged, 5-second dropout limit, missing vs zero, time-weighted averages, weighted power and load against hand calculations, zones for any FTP, decoupling withheld for intervals.
- **Next workout:** every rule as a scenario (including a threshold ride yesterday → an easy ride today), the decision log written once per situation, accepted/dismissed responses, isolation between athletes.
- **Schedule and overview:** sessions ordered by time of day, done sessions skipped, plan-aware card lines (planned intervals swapped for recovery after two hard days, a long ride kept), sentences no longer than 20 words, FTP projection shown only for a believable rising trend.
- **Cycling power:** weeks pooled by time, not by ride; zone edges matching the heart-rate zones; weighted power pooled by the fourth power; too little time gives no value rather than zero; smoothing softens a spike but keeps the real number, never extends past the data, and crosses a gap whole or not at all; the FTP estimate recovering a known FTP from easy riding; tips short and first-match.
- **Lifting targets:** 190 × 7 → 190 × 8 → 200 × 6, a missed target tried again, load steps by lift and unit, bodyweight reps then load, holding or easing back after time away, the most due lift chosen.
- **Effort points:** the athlete's examples in order (2 h recovery < 2 h zone 2 < 1.5 h VO2max), swimming counting as much as twice the riding at the same effort, power preferred over heart rate, honest fallback when neither exists, lifting by sets, days adding up sessions, hardest first.
- **Training page:** the power curve never bridges a stop and matches per-ride peaks, fingerprint verdicts and their sentence, constellation levels (lifting counts without an invented duration) and streaks that survive until the week ends, running pace combined by time and distance within one heart-rate band, brick detection, block changes (faster pace counts as positive, unequal blocks compared per week), rep records from recorded lifts only.
- **Training zones:** power at a heart rate needs 5 minutes near it, Zone 2 power uses the threshold heart rate, a heart-rate spike isn't a maximum, zero heart rate is missing, suggestions use only recent rides, zone boundaries against hand calculations, threshold below maximum.
- **Weightlifting:** Epley estimate against hand calculations, no estimate above 10 reps or for bodyweight moves, missing values disclosed rather than zero, pounds round-tripping exactly, barbell sets needing a weight, unit mix-ups rejected, sets replaced and deleted with their session, other athletes' sets unreachable.
- **Deployment:** the health check answers platform probes over HTTP with an internal host, while every other URL still gets the host check and HTTPS redirect.
- **Progress:** week boundaries across time zones and daylight saving, missing values excluded rather than zero, elapsed time never used as moving time, weighted swim pace (100 yd/60 s + 200 yd/180 s = 1:20), pools never blended, edits and deletes moving the chart, other athletes' evidence unreachable.

```bash
xcodebuild test -project ios/Baseline.xcodeproj -scheme Baseline -destination 'platform=iOS Simulator,name=iPhone 17 Pro'
```

104 tests pin the app–server contract (including decoding responses recorded from the real API in `BaselineTests/Fixtures`), plus measurement validation, unit conversion, "Not sure" handling, per-account files, backup exclusion, the dial's snapping and set suggestions, Today's greeting fitting the day, onboarding's answers, setups, and race dates surviving edits in the setup flow, the conversation sent with each coach message, and replies citing pages of the coach's documents.

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the backend suite against PostgreSQL 16 and the iOS tests on a macOS runner on every push.

## Manual check

Build a plan first:

1. **Today → Get started** → choose Running and Weightlifting → **Run further** → set Weightlifting to Improve → **I train regularly** → choose your days and 5 h → **Full gym**.
2. **Your week** shows the sessions, the total (never over 5 h), and what was assumed. Nothing is saved yet: tap **Cancel**, and Today still offers to build a plan.
3. Go through it again and tap **Start this plan**. **Plan** shows the week, and the last week is lighter. Open a session to see its blocks or lifts.
4. On a day with a session, tap or hold a block in its shape to read it, then **Mark done**: today's marker on the path fills in. Tap any marker to see that day, and swipe the path to see other weeks. **Undo** brings it back. **History** gains nothing, because marking done doesn't invent an activity. Log the session with **+** instead, and it counts as done, with a link to what you recorded.
5. Tap the sphere and say or type "I have to work late on Friday. I can only train for 30 minutes." The blocks move, and nothing is saved until **Approve**. Hold **Hold to compare** to see the week as it is. **Plan** shows what moved, and **Undo** restores it exactly.
6. On **Plan**, hold a block and drag it to another day: the same proposal, the same approval.
7. **Your progress** opens with your goals. Every chart is still below, with **History** and **Analyze** one tap away.

Then the rest of the app:

1. **Get started** → a weak password shows Django's reasons → a valid one lands on *About you*.
2. Fill in your profile → choose **Triathlon** (Cycling and Running show "Included with Triathlon") → add Strength → continue.
3. **Continue to Baseline** → Today offers to build a plan; Progress shows Triathlon, Swimming, Cycling, … tabs with empty states.
4. Quit and relaunch the app: you stay signed in (Keychain token).
5. **Profile → Export my data** → saves a JSON file.
6. **Log out** → **Log in → Forgot your password?** → open the link printed in the Django terminal → set a new password → the old password no longer works.
7. **Add training → Import a FIT file** → pick a `.fit` file → preview (sessions, pool, pace, possible duplicates) → import. Import it again: it's recognised and nothing is added.
8. **Progress** → change sport, range, and metric; tap **View activities** for any week to see what counted and why not. Log a ride manually, then edit and delete it, and watch the week's total change.
9. **+** (top right of Progress) → **Weightlifting** → pick Squat and Pull-up → the dial opens: drag to a weight and reps → **Add set** twice → **Done** → save. **Progress → Weightlifting** shows both exercises; open Squat for its chart, switch metric and range, and tap a session to see its sets.
10. **Profile → Delete account…** → enter your password → back at the opening screen, and the server has no trace of the account.

## API

All endpoints are under `/api/` and use JSON. Authenticated endpoints need `Authorization: Token <token>`.

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `auth/signup/` | — | Create account → `{token, expiry, account}` |
| POST | `auth/login/` | — | → `{token, expiry, account}` |
| POST | `auth/logout/` | ✓ | Revoke this device's token |
| POST | `auth/password-reset/` | — | Email a reset link (same response whether or not the account exists) |
| GET | `account/` | ✓ | Signed-in account and profile |
| DELETE | `account/` | ✓ | Delete account; body `{password}` |
| GET | `account/export/` | ✓ | Download everything stored about the account |
| GET / PATCH | `profile/` | ✓ | Read or partially update the profile |
| GET / PUT | `training-setup/` | ✓ | Goals, availability, experience, weekly time, and equipment. Before saving, GET returns suggestions with `saved: false` |
| GET | `plan/proposal/` | ✓ | The week a new plan would have, with assumptions and notes. Saves nothing |
| GET / POST | `plan/?start=` | ✓ | One week of the active plan; POST saves a new plan and keeps the old one |
| POST | `plan/sessions/{id}/status/` | ✓ | `{status: completed\|skipped\|planned}`. Records what you said; never creates an activity |
| GET | `today/` | ✓ | Today's sessions, what's next, the block, every day of the training path, the primary goal, and one line on your goals |
| GET | `progress/goals/` | ✓ | Each goal's measure and verdict, and the block's moons |
| GET | `coach/` | ✓ | Whether the model is reachable, and suggestions. Loads the model in the background |
| POST | `coach/message/` | ✓ | `{text, context?, history?}` → a reply, and a proposal if it's a change. Changes nothing. `context` is the line they tapped to open the coach; `history` is the conversation so far (`[{role, text}]`, last 10 read), used for this reply and never stored |
| POST | `coach/move/` | ✓ | `{session_id, date}` → a proposal for moving that session |
| GET | `coach/onboarding/` | ✓ | The first conversation: its questions, tap answers, and the open question, and whether the model is running |
| POST | `coach/onboarding/answer/` | ✓ | `{key, text, days?}` → a typed answer to one question, read by rules, or a question to ask again |
| POST | `coach/onboarding/interpret/` | ✓ | `{answers, text, main_goal?, history?}` → the setup and profile it comes to, what was heard with the athlete's words behind each part, the coach's reply, and a status: `ready`, `conversation` (the coach asked something; the summary is ready too), or `choose_main` / `choose_goal` with answers to tap. Saves nothing, and neither the open answer nor the conversation is kept |
| POST | `coach/proposals/{id}/approve/` | ✓ | Applies a proposal after checking it again (409 if the plan changed first) |
| POST | `coach/proposals/{id}/decline/` | ✓ | Declines it |
| POST | `coach/proposals/{id}/undo/` | ✓ | Restores every session it changed (409 if they've changed since) |
| GET / POST | `activities/` | ✓ | List (optional `?sport=`) or log a manual ride/run/swim |
| GET / PATCH / PUT / DELETE | `activities/{id}/` | ✓ | Detail; correct name/notes/setting; replace a manual entry; delete |
| POST | `imports/fit/preview/` | ✓ | Parse a `.fit` upload and show what would be saved (saves nothing) |
| POST | `imports/fit/` | ✓ | Import a `.fit` file (409 if this exact file was already imported) |
| GET | `progress/?sport=&metric=&range=` | ✓ | Weekly series with definitions, headline, observation, availability |
| GET | `progress/week/?sport=&metric=&week=` | ✓ | Every activity in one week, whether it counted, and why not |
| GET | `activities/{id}/analysis/` | ✓ | Power/heart-rate charts, metrics, zones, classification, limits |
| GET / POST | `ftp/` | ✓ | FTP history; add a dated FTP |
| DELETE | `ftp/{id}/` | ✓ | Remove an FTP record |
| GET | `training/calendar/` | ✓ | Every day of the last year: sessions, minutes, level 0–4, main sport; streaks |
| GET | `cycling/power-curve/?range=&compare=previous\|records` | ✓ | Best power for 1 s–4 h, the fingerprint, and which ride set each point |
| GET | `running/explorer/?range=` | ✓ | Each run's moving pace and average heart rate; same-effort comparison |
| GET | `triathlon/balance/?range=` | ✓ | Weekly swim/bike/run minutes, the split, and brick workouts |
| GET | `blocks/compare/?a_start=&a_end=&b_start=&b_end=` | ✓ | Two periods side by side per sport, best efforts, and the sessions behind them |
| GET / PUT | `schedule/week/` | ✓ | The usual week; PUT replaces it |
| GET | `next-session/` | ✓ | The next scheduled session and one concrete target, such as "Squat 190 × 7" |
| GET | `overview/{sport}/` | ✓ | Two short sentences: the last 4 weeks, and what to do next |
| GET | `cycling/power-trend/?range=` | ✓ | Weekly power at zone 2 and zone 3+ heart rate and weighted power (real values and smoothed curves), FTP estimate, zone 2 target, tips |
| GET | `thresholds/` | ✓ | FTP, threshold and maximal heart rate, and the zones they produce |
| GET | `thresholds/{ftp\|threshold_hr\|max_hr}/?range=&hr=` | ✓ | Ride markers over time, the setting's history, and a suggestion from recent rides |
| GET | `next-workout/` | ✓ | Suggested workout, why, evidence, limits, alternatives, schedule |
| POST | `recommendations/{id}/response/` | ✓ | Record "Not this one" |
| GET | `workouts/{key}/?ftp=` | ✓ | A library workout with watts for a given FTP |
| GET / POST | `schedule/` | ✓ | Upcoming planned workouts; add one (optionally from a suggestion) |
| DELETE | `schedule/{id}/` | ✓ | Remove a planned workout |
| GET | `strength/exercises/` | ✓ | Exercise catalog, with your last session of each (to prefill the dial) |
| POST | `strength/sessions/` | ✓ | Log a weightlifting session: `{started_at, weight_unit, sets: [{exercise, weight, reps}]}` |
| PUT | `strength/sessions/{id}/` | ✓ | Replace a session's date, name, notes, and every set (delete it with `DELETE activities/{id}/`) |
| GET | `strength/progress/` | ✓ | Every exercise you've logged: latest value, last sets, sparkline |
| GET | `strength/progress/{exercise}/?metric=&range=` | ✓ | One exercise per session: headline, chart points, history, definitions |

Sign-up, login, and reset requests are limited to 10 per minute per IP; file uploads to 120 per hour per athlete.

## Put it on GitHub

```bash
git add .
git commit -m "Baseline: accounts, FIT import, and weekly progress charts"
gh repo create baseline --private --source=. --push
```

`.env`, the virtualenv, the SQLite database, and Xcode build output are git-ignored. Never commit secrets or real athlete files.

To release a new Mac version, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#releasing-the-mac-app).
