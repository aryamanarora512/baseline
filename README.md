# Baseline

A multisport training journal for iPhone: bring your cycling, running, swimming, and strength training together, and compare the sessions you repeat across training blocks with the evidence visible.

*Baseline is a working title. This is an early prototype: there are no users, interviews, or results yet.*

## Status

| Area | State |
| --- | --- |
| Account: sign up, log in, log out, password reset, delete account | Working, tested |
| Profile: name, time zone, units, goal (editable) | Working, tested |
| Sport selection: 2 × 2 cards, main + additional sports, powerlifting emphasis | Working, tested |
| Data export (JSON): account, profile, activities, file provenance | Working, tested |
| FIT import (rides, runs, pool/open-water swims, multisport) with preview and duplicate checks | Working, tested **with synthetic files only**; real device exports not yet tried |
| Manual rides, runs, swims; edit and delete | Working, tested |
| Progress: weekly cycling/running/swim/triathlon charts, evidence per week, table view | Working, tested |
| Body measurements (height, weight, birth year, resting HR, inseam, bike, crank): **stored only on the iPhone**, never sent to the server | Working, tested |
| Ride analysis from FIT samples: power and heart-rate charts, zones, weighted power, intensity, load, best efforts, decoupling | Working, tested; **one real ride** (Wahoo ELEMNT RIVAL) reconciled with the device's own numbers, see [ROADMAP](docs/ROADMAP.md) |
| Training zones: FTP, threshold and maximal heart rate, each with a chart of ride markers (best 20/5-min power, power at a heart rate, Zone 2 power, peak heart rates), a suggestion you can accept, and the zones they produce | Working, tested **with synthetic rides only** |
| Next workout: rule-based suggestion with explanation, evidence, alternatives, scheduling, and a decision log | Working, tested; rules not yet reviewed by a coach |
| Weightlifting: **+** → choose activity → pick exercises (7 in the catalog) → weight and reps on a detented dial; per-exercise charts (estimated 1RM, heaviest weight, volume; reps for bodyweight moves) and history | Working, tested |
| Main page "Your training": an 8-week training calendar (14 × 4, contributions-style, one blue scale by **effort points**: time × intensity × sport weight), the next session from your weekly schedule with a concrete target ("Squat 190 × 7"), and per-sport analysis: cycling power by heart-rate zone as smooth toggleable curves, an FTP estimate, a zone 2 target, tips, and a power curve with a 5 s / 1 min / 5 min / 20 min fingerprint, running pace-vs-heart-rate explorer, weightlifting rep records and record timeline, triathlon discipline balance with brick workouts | Working, tested **with a synthetic year** (`manage.py load_synthetic_year`) |
| Analyze → Compare: any two training blocks side by side | Working, tested with a synthetic year |
| Analyze: saved benchmarks and Weekly review | Explained, but not built yet (Increments 2–3) |
| Benchmarks, check-ins, custom exercises, lifting CSV import | Not built yet; see [docs/ROADMAP.md](docs/ROADMAP.md) |
| Garmin / Wahoo automatic sync | Unavailable: both require developer approval we don't have |
| Deployment: Docker image, gunicorn, HTTPS settings, health check | Ready and checked locally; **not deployed** (runs only on the development Mac) |

Docs: [product brief](docs/PRODUCT.md) · [metric definitions](docs/METRICS.md) · [next-workout engine](docs/NEXT_WORKOUT_ENGINE.md) · [roadmap](docs/ROADMAP.md) · [iPhone and deployment](docs/DEPLOYMENT.md) · [decision log](docs/DECISIONS.md)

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
- **Imports** are parsed in memory with Garmin's FIT SDK and saved in one transaction: every session in a file, or none.

```
backend/
  config/               settings, URLs
  accounts/             users, profiles, auth, export
  training/             activities, FIT import, progress analytics, fixtures
ios/                    Xcode project: Baseline (app) and BaselineTests
  Baseline/Networking   models, API client, Keychain, session state
  Baseline/Design       colours, type, buttons, chips, sport illustrations
  Baseline/Screens      welcome/auth, setup, Progress, Activities, Add training, Analyze, Profile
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

Or from the terminal:

```bash
xcodebuild -project ios/Baseline.xcodeproj -scheme Baseline -destination 'platform=iOS Simulator,name=iPhone 17 Pro' build
```

**On your own iPhone:** run `backend/scripts/serve-lan.sh` instead of `runserver`, connect the phone, enable Developer Mode, and press Run in Xcode with the phone selected. The Debug build reaches the Mac at `http://<Mac name>.local:8000`. Step-by-step instructions, including the network caveats, are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Tests

```bash
cd backend && .venv/bin/python manage.py test
```

244 tests, including:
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

47 tests pin the app–server contract (including decoding responses recorded from the real API in `BaselineTests/Fixtures`), plus measurement validation, unit conversion, "Not sure" handling, per-account files, backup exclusion, and the dial's snapping and set suggestions.

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the backend suite against PostgreSQL 16 and the iOS tests on a macOS runner on every push.

## Manual check

1. **Get started** → a weak password shows Django's reasons → a valid one lands on *About you*.
2. Fill in your profile → choose **Triathlon** (Cycling and Running show "Included with Triathlon") → add Strength → continue.
3. **Continue to Baseline** → Progress shows Triathlon, Swimming, Cycling, … tabs with empty states.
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
