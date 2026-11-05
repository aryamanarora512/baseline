# Engineering decision log

Each entry records what we chose, why, and what would make us change it. Newest first.

---

### 043 · Cycling power as smooth curves by heart-rate zone
**Chose (athlete's request, 4 Nov 2026):** the cycling tab's chart becomes one combined graph: average power at zone 2 heart rate, average power at zone 3+ heart rate, and weighted power as a wash behind them. Toggles work like Desmos: filled circle shown, hollow hidden, and the choice is remembered. Below it: an FTP estimate, the zone 2 target, and up to two tips. This replaces average power per ride.
**Why:** power at a fixed heart rate is the clearest sign of aerobic fitness, and it separates easy from hard riding, which a plain average mixes together.
**Curves:** the athlete asked for smooth curves with no dots, so each week is smoothed on the server with a time-weighted Gaussian kernel, then drawn with a Catmull-Rom spline. A spline alone would just draw noise more prettily, and a moving average of weekly means would let ten minutes count as much as ten hours. Honesty is kept by reporting each week's real number beside its curve value, shown on tap, and by never drawing a curve past the data or across a long gap.
**Stored data:** each ride summary gains power by heart rate at 1-bpm resolution (calculation `ride-4`), following decision 028: any heart-rate zone can be computed exactly later without rereading samples.
**FTP estimate:** 95% of the best 20 minutes read 129 W on the athlete's real ride against the Wahoo's 200 W, because most riding isn't an all-out 20 minutes. So there's now a second reading from heart rate, and the higher one is used. It deliberately has no new constants: it uses the app's own zone tables. Training zones and this chart share one estimator, so they can't disagree. Tested against one real ride only.
**Label:** "Weighted", not "Normalized": same formula, but in-app labels avoid the trademark.
**Revisit:**
- correcting for heart-rate lag after hard efforts (it pulls zone 3+ power down);
- per-sport threshold heart rates;
- replacing the tip rules with a coach-reviewed set.

### 042 · Concrete targets, and Progress on the first screen
**Chose (athlete's request, 3 Nov 2026):** the main page drops "How effort is counted" and "Compare training blocks", and the Next session card shrinks to one concrete line, such as "Squat 190 × 7". The goal is that Progress is visible with barely any scrolling. Lifting targets use double progression, with 6–8 reps; the athlete's example, 190 × 7 → 190 × 8 → 200 × 6, is exactly what the rule produces.
**Why:** a number to aim for is more useful in the gym than general advice. Targets come from what was actually lifted, so a missed target is tried again rather than the plan drifting from reality. Dropping back by estimated 1RM means a heavier weight is about as hard as the set that earned it.
**Kept reachable:** the block comparison moved to Analyze → Compare. Each session on a tapped day still says how it was scored, and the full definition is in METRICS.md. The card names the day when the session isn't today, so it can't be misread as today's.
**Revisit:**
- targets per exercise (the card names only the most due lift), and prefilling the dial with them;
- rep ranges that follow the athlete's phase, since 6–8 doesn't suit a block of heavy triples;
- whether a hard target should hold back after a poor session, once check-ins exist.

### 041 · A weekly schedule, a next session, and a two-sentence overview per sport
**Chose (athlete's request, 30 Oct 2026):**
- The main page's **Suggested** button gives way to a **Next session** card, read from the athlete's usual week. The week is set in a calendar-like editor: each weekday holds sessions with sport, focus, minutes, and time of day.
- Each sport opens with a two-sentence **overview**: how the last 4 weeks went, and what the next session should be.
- Cycling leads with **average power per ride**, then the current FTP and a projection.
**Why:** the athlete plans by the week, so the next session should come from their plan, not appear from nowhere. Advice starts from the plan and only changes it when recent training says so, e.g. two hard days turn planned intervals into a recovery ride. The ride logic is the existing next-workout engine; the run, swim, and lift rules are new, short, and tested.

The overview is written by rules from numbers Baseline already shows, so it's labelled "Overview", not "AI". This is step 2 of the coach plan: facts first, then an on-device language model may reword the same facts behind a number check.

The FTP projection is shown only when the trend is believable, and is worded as a trend.
**Also fixed:** the main page's header collapsed its "Welcome" line continuously with scroll position. That changed the header's height, which changed the measured position, which at some offsets looped forever and froze the app at 100% CPU. It now collapses in one step, with a gap between the collapse and expand points.
**Revisit:**
- runs and swims in the next-workout engine itself;
- dated exceptions to the usual week (travel, races);
- feeding the effort points into a fitness and fatigue model.

### 040 · One colour, 8 weeks, and effort points
**Chose (athlete's request, 30 Oct 2026):** the training calendar shows the last 8 weeks in one blue scale, as 4 rows of two weeks (14 squares wide), with last week's hours and the streak above it. A day's brightness is its effort points, added up over its sessions. A session's points come from:
- training load from power (hours × intensity² × 100), else
- time in heart-rate zones at matched points per hour, else
- an assumed endurance effort (labelled as assumed), or
- 3 points per lifting set.

Each is then multiplied by a sport weight: swimming × 2, running × 1.5, cycling and lifting × 1. Tapping a day lists its sessions hardest first, each saying how it was scored.
**Why:** colour by sport and brightness by minutes made a 2-hour recovery spin look like a 2-hour hard ride, and an hour in the pool look like a short ride. The power formula is the standard training-load definition, so a ride scores the same as it does everywhere else in Baseline. Heart-rate points are calibrated to it, so sessions with and without a power meter share a scale. The sport weights are the athlete's: an hour of swimming or running is more demanding than an hour of riding.
**Revisit:**
- separate threshold heart rates for running and cycling (running usually sits higher);
- swim intensity from pace (CSS) once there's a swim threshold;
- per-exercise loads for lifting;
- making the weights editable.

### 039 · A synthetic year for designing the app
**Chose (athlete's request, 30 Oct 2026):** `manage.py load_synthetic_year` writes a year of invented training (base, build, a race season with two triathlons, an easier autumn, a two-week break, skipped sessions). Endurance sessions are genuine FIT files imported through `save_import`; lifting is logged sessions. Everything is named "Synthetic …", carries a note saying so, and `load_synthetic_activities --remove` deletes all of it.
**Why:** the training page's charts only make sense with months of history, and the athlete wants to finish the design before adding real data. Going through the real import path means the synthetic year also exercises it.
**Revisit:** remove it from any account before real use; never load it into a shared or production database.

### 038 · The main page becomes "Your training"
**Chose:** the first tab is restructured after the athlete's sketch. From the top:
- a header with **Suggested →** (the next-workout explanation) and **+**;
- the training constellation (a year of days, contributions-style), with streaks;
- a link to the block time machine;
- Progress by sport. Each sport leads with its own analysis: power curve and fingerprint, pace-versus-heart-rate explorer, rep records and record timeline, or discipline balance and bricks. Weekly volume follows.

The Next workout card moves behind **Suggested**.
**Why:** consistency is what motivates, and a year of squares shows it at a glance. Each sport's progress has a natural shape: duration versus power for cycling, pace at a given effort for running, rep-specific records for lifting. Every number still comes from Python on the server, names the sessions behind it, and leaves missing data out rather than drawing a zero. Records are recorded lifts only, kept apart from estimated strength.
**Revisit:** interval-consistency views and saved running routes need lap detection and route matching first.

### 037 · Training zones show ride markers and may suggest a value; the athlete decides
**Chose (athlete's request, 28 Oct 2026):** Training zones lists FTP, LTHR, MHR, and heart-rate zones, each with a blue arrow to its own screen. Each screen shows, in order:
- the current value;
- a chart of ride markers, such as best 20-minute power, power at a chosen heart rate, Zone 2 power, highest 20-minute heart rate, and highest heart rate;
- a suggestion from recent rides with its source ride;
- the editor;
- the zones the setting produces.

MHR is a new profile field.
**Why:** the athlete wants to see progress in the numbers behind the analysis, computed from riding data. This revises decision 029's "never estimates FTP from rides": Baseline now *suggests*, with the ride it came from and when the estimate is valid, but still never changes a setting itself. Markers are descriptive; a flat 20-minute line on endurance rides isn't lost fitness, and the definitions say so.
**Revisit:** store markers in the ride summary if computing them per request gets slow; use MHR in analysis (e.g. a %-of-max zone option); add threshold run pace.

### 036 · Inter replaces Baskerville
**Chose:** Inter, bundled as Google Fonts' single variable font (877 KB, SIL Open Font License, license in `Design/Fonts/Inter-OFL.txt`). Every style lives in `Typeface`, so the switch was one file plus registration in Info.plist. Sizes run about 1–4 pt smaller than Baskerville's, because Inter's x-height is much taller.
**Why:** the athlete finds it easier to read. One variable file gives every weight without a file per weight.

### 035 · Logging lifts with a + chooser and a detented dial
**Chose (athlete's request, 26 Oct 2026):** a round **+** at the top right of Progress opens "What did you do?". Weightlifting opens a multi-select exercise picker; selection order becomes session order. Next, a sheet with two ruler dials appears: weight in the profile's unit (2.5 lb / 0.5 kg steps), and reps (1–50). Each snaps to a step with a selection haptic. "Add set" keeps the dial open with the same numbers for the next set. Every set can be reopened on the dial, edited, or deleted. Every existing "Add training" button opens the same chooser.
**Why:** typing numbers between sets is slow with sweaty hands; a dial that starts from last time's set means most sets are one tap. The dial also has −/+ buttons and works as a VoiceOver adjustable control (swipe up/down), so it doesn't depend on fine dragging.
**Revisit:** a rest timer, warm-up and RPE marks, and custom exercises.

### 034 · Estimated 1RM by Epley, only up to 10 reps; none for bodyweight moves
**Chose:** each session's best Epley estimate (weight × (1 + reps ÷ 30)) from sets of 10 or fewer reps, as the default metric for loaded exercises. Heaviest weight and volume are alternatives. Bodyweight exercises default to most reps and never get an estimated max.
**Why:** a set of 5 at 185 lb and a set of 3 at 200 lb can't be compared on weight alone; an estimate puts them on one scale. Rep-max formulas drift as reps rise, so long sets are excluded, and the session says why instead of showing 0. A bodyweight max needs body weight, which by the athlete's rule stays on the phone. Labels say "estimated" and "not a tested max".
**Revisit:** if the athlete logs tested singles, show them as their own series.

### 033 · A weightlifting session is an Activity with ordered set rows
**Chose:** `Activity(sport="strength")` with `StrengthSet` rows (position, exercise key, kilograms, reps). The exercise catalog is a versioned Python module (`training/exercises.py`, `exercises-1`) that says what each exercise's weight means: bar plus plates, one dumbbell, or load added to body weight. Exercise names carry the equipment ("Shoulder press (dumbbell)").
**Why:** sessions then appear in Activities, delete with their sets, and are in the data export, with no new plumbing. Sets as rows (not a JSON blob) make per-exercise queries simple. Distance and durations stay empty rather than invented. Naming the equipment prevents "135 lb" meaning two different loads for the same exercise.
**Revisit:** custom exercises need a per-athlete exercise table; lifting isn't yet part of weekly totals or the next-workout engine.

### 032 · The phone build talks to the Mac by its Bonjour name, with DEBUG off
**Chose:** Debug builds for a physical iPhone use `http://$(BASELINE_DEV_HOST):8000`, where `BASELINE_DEV_HOST` is the Mac's `.local` name. The simulator keeps `localhost`, and Release builds use `BASELINE_PRODUCTION_API_URL`. `scripts/serve-lan.sh` serves the same SQLite database through gunicorn with DEBUG off, a persistent local secret key, and the Mac's name in `ALLOWED_HOSTS`. The app declares why it needs local-network access.
**Why:** a `.local` name survives the Mac's IP address changing between networks. ATS already allows `.local` over HTTP (`NSAllowsLocalNetworking`), so no general HTTP exception is needed. Running `runserver` on `0.0.0.0` with DEBUG on would show tracebacks, including local variables, to anyone on a shared network.
**Revisit:** once the API is deployed, the phone should use the HTTPS server for daily use and keep the LAN mode for development.

### 031 · Deployment as one container behind the platform's HTTPS proxy
**Chose:** a provider-neutral `Dockerfile` (gunicorn, non-root), a start script (migrate, cache table, collectstatic), WhiteNoise for static files, a `/healthz` middleware that answers before the host check and HTTPS redirect, a database-backed cache so rate limits are shared across gunicorn workers, and HTTPS settings switched on by environment variables (`DJANGO_BEHIND_PROXY`, `DJANGO_SECURE_SSL_REDIRECT`, `DJANGO_HSTS_SECONDS`, `DJANGO_NUM_PROXIES`).
**Why:** any host that runs containers and offers managed PostgreSQL works, so the choice of provider (and its cost) stays open. The database cache avoids adding Redis just for a few rate-limit counters. HTTPS settings are opt-in, because they depend on how the platform's proxy behaves, and a wrong `NUM_PROXIES` either lets clients spoof their address or puts every user in one rate limit.
**Revisit:** add Redis if caching grows beyond rate limits, and move migrations to a release step when running more than one instance.

### 030 · Planning heuristics are versioned rules, logged for a future model
**Chose:** a deterministic rule engine (`next-1`) with seven named rules, each returning a workout, two alternatives, a plain-language reason, the rides it used, data support, and limits. Every situation is logged once (`Recommendation`, unique per input digest) with the athlete's response, and the log is exported.
**Why:** there's no labelled data to train a classifier on, and a model trained on nothing is a less transparent rule set. Rules can be explained in an interview and checked by a coach; the log turns use into training data. See docs/NEXT_WORKOUT_ENGINE.md.
**Revisit:** once there are several months of logged decisions with check-in outcomes, a model can predict effort or completion to inform (not replace) the rules.

### 029 · FTP and threshold heart rate live on the server
**Chose:** FTP as a dated history (`FtpRecord`: watts, effective date, entered/test) and threshold heart rate on the profile, both on the server.
**Why:** they anchor zones, intensity, and load, which are computed server-side. They're training settings rather than the body measurements the athlete asked to keep on the phone (decision 026). The engine uses neither body measurements nor resting heart rate.
**Revisit:** if the athlete wants these on-device too, analytics needing them must move to the phone.

### 028 · Samples as arrays in one row; FTP-independent summary at import
**Chose:** `ActivityStream` holds `offsets`, `power`, `heart_rate`, and `cadence` arrays (one row per activity, ≈ 7,000 samples per 2 h). `Activity.analysis_summary` holds FTP-independent values: averages, weighted power, peaks, decoupling, and 1-W / 1-bpm histograms.
**Why:** no millions of per-sample rows, and a histogram lets zone times be recomputed exactly for any FTP without rereading samples. The recommender reads only summaries; charts read the stream. Changing a formula bumps `CALCULATION_VERSION`, and `recompute_ride_summaries` rebuilds every summary from the stored samples.
**Revisit:** if ride files get long (12 h+) or numerous, move streams to compressed blobs or object storage.

### 027 · A dropout is held for at most 5 seconds
**Chose:** the same 5-second allowance for a missing record and for a record without a value; after 5 s the value is missing. Pauses longer than 5 s split the ride.
**Why:** power meters routinely drop single samples. Treating each as a hole made most 20-minute bests unavailable on realistic data (found while generating fixtures), while 5 s is too short to invent effort. Tests cover both sides of the limit.

---

### 026 · Body measurements stay on the device
**Chose (athlete's requirement, 21 Oct 2026):** height, weight, birth year, resting heart rate, inseam, bike type, and crank length are stored in one JSON file per account under Application Support. The file is encrypted with Data Protection `.complete` (unreadable while locked), excluded from iCloud and computer backups, and named by a SHA-256 of the email. Nothing is sent to the API; the server log was checked after saving. The app's own data export adds them as `device_only_measurements`; deleting the account or tapping "Delete measurements" removes the file.
**Why:** the athlete wants these used only by Baseline's own models, never shared. Keeping them off the server makes that true by construction, rather than by policy.
**Design choices:** birth year instead of age, so age stays right over time. Every question is required, but "Not sure" is an explicit answer stored as `not_sure`, never filled with a typical value, so models can tell unknown from known. Bike questions appear only for cycling or triathlon athletes. A launch gate asks for measurements on any device that doesn't have them, and setup has a fourth step.
**Consequences to plan for:** (1) Measurements don't follow the athlete to a new phone; they're asked again. (2) Any analysis that uses them must run **on the device**: the Python analytics on the server can't see them. When the improvement algorithm is designed, either it runs in Swift on the phone, or the athlete explicitly consents to sending specific values. That's a product decision to make before building it. (3) Resting heart rate is health data: present it as context, never as a diagnosis.

### 025 · Progressive blur under a pinned header
**Chose:** root tabs pin their title (and Progress's sport tabs) in a `safeAreaBar`. Content scrolling under it is blurred by a two-pass Gaussian Metal shader (`ProgressiveBlur.metal`) whose radius rises from 0 at the header's bottom edge to 16 pt about 20 pt above it, then fades out before the title. "Welcome, …" collapses as you scroll.
**Why:** iOS 26's built-in soft scroll edge only applies its blur in a short band at the top of the screen. The design asks for content to visibly melt into the header. The shader runs per content element (`BlurStack`), so each blurred layer stays small. Elements containing UIKit-backed controls (text fields, menus, spinners) can't go through a shader, so they get a uniform blur chosen from their midpoint (`.scrollBlur(.uniform)`).
**Elsewhere:** screens without a pinned header (setup, measurements, sign-in) use a gradient strip behind the status bar plus the system soft edge; pushed screens use the system blur under a transparent navigation bar. iOS 17 falls back to fading.

### 024 · Custom tab bar instead of the system one
**Chose:** the system `TabView` keeps each tab's navigation state, but its bar is hidden and replaced by `BaselineTabBar`: a floating `#1E4F63` capsule over blur, with a white 16% pill behind the selected tab.
**Why:** iOS 26's Liquid Glass bar tints itself from the content behind it. Over the teal gradient it rendered bright cyan (`#257C9C` against the reference's `#1E4F63`), and its colour can't be set.
**Cost:** selection and accessibility traits are implemented by hand (tested with labels and the `isSelected` trait). It doesn't automatically pick up future system tab bar features.

### 023 · Weekly chart is a connected line, not bars
**Chose (athlete's design decision, 21 Oct 2026):** straight segments between weekly values with hollow navy-centred points, a dashed line and labelled filled point for the selected week, and an orange fill under the line.
**Honesty rules kept:** segments are straight (no smoothing that invents values between weeks). The line **breaks** at weeks with nothing recorded instead of bridging them or dropping to zero. The week in progress is a faded, unconnected point, so a partial week can't read as a decline. The fill is drawn only for volume metrics; pace has no meaningful zero, so it gets no fill and its axis fits the data.
**How the fill works:** Swift Charts' area gradient spans the whole chart, but the reference fades with distance below the line. So the fill is drawn in a `Canvas` behind the chart as 2-pt bands that follow the line, clipped to the area under it.

### 022 · Dark gradient identity, fitted to the reference
**Chose:** a dark, warm-to-teal gradient with warm-white Baskerville, replacing the off-white page. The app is forced into dark appearance so system controls, keyboards, and sheets match.
**Why:** the athlete supplied a reference design and asked for exact colours. Rather than eyeballing, the colours were sampled from the image and the gradient parameters were fitted by least squares (mean error about 3/255). Every colour lives in `Design/Theme.swift` and `Design/Background.swift`.
**Revisit:** a light theme would need its own palette; contrast of secondary text over the brightest orange area should be checked with real users.

---

### 021 · Synthetic fixtures are real FIT binaries, clearly labelled as invented
**Chose:** `make_fit_fixtures` writes files with Garmin's own encoder (device "development", names `synthetic-…`). `load_synthetic_activities` imports them into one account through the normal save path, naming each "Synthetic …" with a note; `--remove` deletes them.
**Why:** it exercises the real parser end to end without committing anyone's private training files. The labels stop invented sessions from being mistaken for real ones.
**Limit:** passing on synthetic files is **not** evidence that a specific watch's export imports correctly. Real exports are still needed (Increment 1 gate).

### 020 · The server formats every displayed number
**Chose:** API responses carry `display` strings ("1:20 /100 yd", "42.5 km", "2 h 35 min") next to raw values.
**Why:** one implementation of unit conversion, rounding, and pace formatting. The app can't drift from the backend's definitions, which is the brief's "backend is the source of analytics truth".
**Revisit:** localisation would move formatting to the client, driven by the raw values and unit metadata already in the response.

### 019 · Compare became Analyze (Compare + Weekly review)
**Chose:** the third tab is "Analyze", with two sections. There are still four tabs and no chat tab.
**Why:** the review plan adds a weekly review next to benchmark comparisons; both are analysis of the same evidence.

### 018 · Swim pace is weighted, per pool setup, from per-length data
**Chose:** Σ active seconds / Σ eligible distance × 100. Active time comes from `active` FIT lengths minus drills. Pace is only computed within one pool length and unit; open water is excluded.
**Why:** averaging session paces is mathematically wrong (the 1:20 vs 1:15 example is a test), and turn frequency differs between 25 yd and 50 m pools. Pool-session timer time includes rest, so it can't be used.
**Revisit:** stroke-specific pace once stroke data is reliable across devices.

### 017 · An activity belongs to the week of its local start date
**Chose:** convert `started_at` to the athlete's IANA time zone, take the date, and group by week start (Monday default). Never split.
**Why:** simple, consistent between the chart, the evidence sheet, and the table, and correct across daylight-saving changes (tested).
**Revisit:** if athletes do many midnight-spanning events and want time apportioned by day.

### 016 · Uploaded files are parsed in memory and not kept
**Chose:** store provenance (name, SHA-256, size, device, parser version, time) and the derived activity, but not the raw bytes.
**Why:** no private file storage to secure or delete yet. The hash still blocks duplicate imports.
**Revisit:** keep raw files in private object storage when re-parsing after a parser fix becomes necessary (Increment 2 laps will likely need it).

### 015 · Garmin's official FIT SDK for decoding
**Chose:** `garmin-fit-sdk` (decoder plus CRC check). Any decoding error rejects the whole file. There are size limits (10 MB) and an upload throttle (120/hour).
**Why:** the format owner's maintained parser handles scale/offset and message definitions correctly.
**Licence:** the FIT Protocol License grants use "for internal business purposes" and restricts redistributing the SDK. Running it on our own server doesn't redistribute it, but **read the licence before a commercial launch**.

### 014 · Training data in a new `training` app; legs instead of a parent activity
**Chose:** `ImportedFile` (provenance, unique per owner+hash) and `Activity` (sport, three explicit durations, SI units, environment, swim fields, quality flags). Multisport legs share a `multisport_group` UUID. Edits allow name/notes/setting on imports and everything on manual entries.
**Why:** the smallest model that supports the Increment 1 metrics. No parent row means weekly totals can't double-count a triathlon.
**Revisit:** laps/intervals, check-ins, benchmarks, and FTP records are added in later increments, as needed.

### 013 · Honest placeholders instead of hidden or faked features
**Chose:** unbuilt options (file import, manual logging, sample data) appear with "Not available yet". Empty screens explain what *will* appear, with no invented numbers.
**Why:** the brief forbids fake imports and pretend insights. Showing the roadmap honestly also tells pilot users what's coming.
**Revisit:** as each feature ships, its placeholder is removed.

### 012 · Root tabs draw their own large serif title
**Chose:** Progress, Activities, Compare, and Profile hide the navigation bar and render the title inside the page. Pushed screens keep a standard inline title and back button.
**Why:** UIKit's large navigation title didn't render with the custom Baskerville appearance on iOS 26 (space was reserved, no text drawn). An in-page title gives full typographic control and matches the editorial design. A paper strip behind the status bar stops scrolled content from showing through.
**Revisit:** if we adopt a design that relies on the system large-title collapse behaviour.

### 011 · Light appearance only (for now) — *superseded by 022*
**Chose:** `UIUserInterfaceStyle = Light`.
**Why:** the required identity is a warm off-white page. A dark palette needs its own contrast work.
**Revisit:** a dark theme is a real accessibility and comfort feature; plan it once the core screens settle.

### 010 · Baskerville from the system; no bundled font
**Chose:** `Font.custom("Baskerville", size:, relativeTo:)`.
**Why:** Baskerville ships with iOS, so there's no licensing question and nothing to bundle. `relativeTo:` makes every size follow Dynamic Type.
**Revisit:** if we ship to a platform without it (Android, web), use Libre Baskerville (SIL OFL).

### 009 · Hand-written Xcode project using synchronized folders
**Chose:** `project.pbxproj` with `PBXFileSystemSynchronizedRootGroup` (Xcode 16+). Any file in `ios/Baseline/` is part of the app automatically. A shared scheme is checked in for CI.
**Why:** no generator tool (XcodeGen/Tuist) to install or explain. Adding files never produces merge conflicts in the project file.
**Revisit:** if we need many targets, or build settings that are painful to keep in one file.

### 008 · Swift 6 language mode with strict concurrency
**Chose:** `SWIFT_VERSION = 6.0` and Approachable Concurrency. `Session` is `@MainActor @Observable`; `APIClient` is a `Sendable` struct; models are plain `Sendable` value types.
**Why:** the compiler proves there are no data races. All UI state lives on the main actor, and networking `await`s without blocking it.
**Revisit:** never for the mode itself. The split would change if imports move to background parsing on device.

### 007 · Password reset via a Django-rendered web page
**Chose:** the app requests a reset; the email links to Django's built-in `PasswordResetConfirmView` (styled to match), which revokes every device token on success.
**Why:** it uses Django's audited token checking and password validators. Opening the app directly from the email (universal links) needs a paid Apple Developer account and a public domain.
**Revisit:** when the app is on TestFlight with a real domain, add universal links so the link opens the app.

### 006 · Per-device API tokens (django-rest-knox) instead of browser sessions
**Chose:** login returns a token; the app stores it in the iOS Keychain (`AfterFirstUnlockThisDeviceOnly`) and sends `Authorization: Token …`. Tokens last 30 days and renew on use. Logout revokes only that device; a password reset or account deletion revokes all.
**Why:** cookies plus CSRF suit browsers. A native client is better served by an explicit header: there's no ambient credential, so the API needs no CSRF protection. Knox stores only a SHA-512 hash, so a database leak doesn't expose usable tokens.
**Revisit:** if we add a web client again, keep tokens for iOS and add session auth with CSRF for the browser.

### 005 · iOS (SwiftUI) client; React web client removed
**Chose (user decision, 17 Oct 2026):** iOS only for now, keeping the Django backend.
**Why:** native iOS is the product the user wants. It also makes file import from the share sheet and future HealthKit work natural. The backend and its tests were reused unchanged apart from authentication.
**Revisit:** a web client if pilot users need desktop review of comparisons.

### 004 · Sport selection stored as main + additional; views derived on the server
**Chose:** `primary_sport` plus `additional_sports`. The server computes `views` (Triathlon expands to triathlon, swimming, cycling, running) in one pure function, `accounts/sports.py`.
**Why:** one source of truth for navigation. The iOS app shows what the server says rather than reimplementing rules. The same principle will apply to analytics.
**Revisit:** if personalization grows beyond navigation (per-sport settings), move sports to their own table.

### 003 · Email-based custom user model from day one
**Chose:** `accounts.User` with email as the login identifier, stored lowercased; the profile lives on a separate `Profile` model.
**Why:** Django recommends a custom user model at project start, since swapping later is painful. Lowercasing makes `Sam@x.com` and `sam@x.com` one account.
**Revisit:** unlikely. Adding Sign in with Apple would add an identity table, not change this model.

### 002 · SQLite locally, PostgreSQL via `DATABASE_URL` elsewhere
**Chose:** `dj-database-url` reads `DATABASE_URL`; the default is SQLite. CI runs the test suite against PostgreSQL 16.
**Why:** Docker and PostgreSQL aren't installed on the development Mac, and SQLite needs zero setup. Nothing yet depends on PostgreSQL-only features.
**Revisit:** before Milestone 2's concurrent-import tests (row locking behaves differently), run PostgreSQL locally via Homebrew or Docker.

### 001 · Django 5.2 LTS + Django REST Framework
**Chose:** Django 5.2 (supported to April 2028) over the newer 6.x releases.
**Why:** mature authentication, password hashing, migrations, and admin, with Python for the analytics the brief requires. LTS means fewer forced upgrades during the project.
**Revisit:** move to the next LTS (6.2, expected 2027) once it's released and dependencies support it.

---

## Known limitations

- Locally (DEBUG on), rate limits use the in-process cache, so they reset when the server restarts. Deployed, they use the database cache (decision 031).
- Email is printed to the server console. No real email is sent until SMTP settings are configured.
- The API isn't deployed yet: it runs only on the development Mac. See docs/DEPLOYMENT.md.
- The Garmin and Wahoo help links in the app couldn't be fetched automatically (both sites block bots). Check them by hand before a pilot.
