# Engineering decision log

Each entry records what we chose, why, and what would make us change it. Newest first.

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

### 011 · Light appearance only (for now)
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

- Rate limiting uses Django's in-process cache, so limits are per process. Production with several workers needs a shared cache such as Redis.
- Email is printed to the server console. No real email is sent until SMTP settings are configured.
- The Garmin and Wahoo help links in the app couldn't be fetched automatically (both sites block bots). Check them by hand before a pilot.
- The CI workflow is written but hasn't run yet; it runs on the first push to GitHub.
