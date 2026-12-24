# Running Baseline on an iPhone, and deploying it

## Where the data lives today

Accounts are real accounts in a real SQL database. Passwords are hashed with Django's PBKDF2 hasher, and each signed-in device gets its own token, which the server keeps only as a hash. The app keeps its token in the iOS Keychain. Profiles, activities, ride samples, FTP history, the schedule and the decision log are database rows.

On the development Mac, that database is one SQLite file, `backend/db.sqlite3`, served by the Mac itself. So:

- It works only while the Mac is awake and running the server, and only for devices that can reach the Mac.
- It's plain HTTP, has no backups, and sends no real email (reset links print in the server terminal).

Body measurements are the exception: they never reach the server at all (decision 026).

The code is the same in production. What changes is where it runs: a hosted server with HTTPS, a managed PostgreSQL database with backups, and an email provider. Everything below is ready in the repository; nothing has been deployed or paid for.

## Put the app on your iPhone (development)

The Debug build on a real iPhone connects to `http://Aryamans-MacBook-Pro-9.local:8000`, the Mac's Bonjour name. That name comes from the `BASELINE_DEV_HOST` build setting; `scutil --get LocalHostName` prints the current one. The simulator still uses `http://localhost:8000`.

macOS renames the Mac (`-8` became `-9` in November 2026) when it sees another device using the same name on a network, and the iPhone then can't find it. To stop that, give the Mac a name of its own in **System Settings → General → Sharing → Local hostname → Edit**, then set `BASELINE_DEV_HOST` to match.

**1. Serve the API to your network** (stop `runserver` first; this also serves `localhost`, so the simulator keeps working):

```bash
backend/scripts/serve-lan.sh
```

This runs the production server (gunicorn) with DEBUG **off**, so a stranger on a shared network never sees a debug page. It's still plain HTTP on your local network: use it on Wi-Fi you trust and stop it with Ctrl-C when you're done. It uses the same `db.sqlite3`, so your existing account works.

**2. Install from Xcode** (free Apple ID, Personal Team already selected):

1. Connect the iPhone with a cable and unlock it. Tap **Trust** on the phone if asked.
2. On the iPhone: **Settings → Privacy & Security → Developer Mode → On**. The phone restarts.
3. In Xcode, pick the iPhone as the run destination (top bar) and press **Run** (⌘R). Xcode registers the device and creates the signing profile automatically. If it says the bundle identifier is taken, change it under *Signing & Capabilities*.
4. The first launch may fail with "Untrusted Developer". On the iPhone, open **Settings → General → VPN & Device Management**, tap your Apple ID, and choose **Trust**.
5. When Baseline asks to find devices on your local network, tap **Allow**. Without it, the app can't reach the Mac. You can change it later in **Settings → Privacy & Security → Local Network**.

**3. Same network.** The phone and Mac must be on the same network, and that network must let devices talk to each other. University and public Wi-Fi often blocks this ("client isolation"), and then the app reports that it can't reach the server. Instead, join the Mac to the iPhone's **Personal Hotspot**, which usually works, or use home Wi-Fi. To check from the phone, open Safari at `http://Aryamans-MacBook-Pro-9.local:8000/healthz`; it should show `{"status": "ok"}`.

**Limits of a free Apple ID:** the app stops opening after 7 days, so run it again from Xcode. TestFlight and the App Store need the paid Apple Developer Program.

## Deploying the API

### What's in the repository

| Piece | File |
| --- | --- |
| Container image (Python 3.13, non-root user, gunicorn) | `backend/Dockerfile`, `backend/.dockerignore` |
| Start command: migrate, create the rate-limit cache table, collect static files, start gunicorn on `$PORT` | `backend/scripts/start.sh` |
| Health check: `GET /healthz` → `200 {"status": "ok"}` when the database is reachable, `503` when it isn't. It skips the HTTPS redirect and host check, because platforms call it internally. | `backend/config/health.py` |
| Static files for the admin, served by WhiteNoise (no separate web server) | `config/settings.py` |
| Rate limits shared across server processes (database cache outside DEBUG) | `config/settings.py` |

Verified locally: `manage.py check --deploy` passes with the settings below. The only remaining warning is HSTS preload, which is an opt-in for later. `scripts/start.sh` boots gunicorn and serves the health check, the API, and static files. The test suite passes with DEBUG off. Docker isn't installed on the development Mac, so **the image itself hasn't been built yet**. The first build happens on the hosting platform, or locally after installing Docker.

### Environment variables

| Variable | Production value | Why |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | 50+ random characters, stored as a platform secret | Signs password-reset links and sessions. Never commit it. |
| `DATABASE_URL` | from the managed PostgreSQL service | Without it the server would use a SQLite file that disappears on redeploy. |
| `DJANGO_ALLOWED_HOSTS` | `api.yourdomain.com` (plus the platform's own hostname if you use it) | Rejects requests for other hostnames. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://api.yourdomain.com` | The password-reset page and admin submit forms over HTTPS. |
| `DJANGO_BEHIND_PROXY` | `1` | The platform terminates HTTPS. Trust its `X-Forwarded-Proto` header. |
| `DJANGO_SECURE_SSL_REDIRECT` | `1` | Plain-HTTP requests are redirected to HTTPS. |
| `DJANGO_HSTS_SECONDS` | `3600` at first, then `31536000` | Browsers then refuse plain HTTP. Start low, because it's hard to undo. |
| `DJANGO_NUM_PROXIES` | usually `1`; check the platform's docs | Rate limits by the real client address, not the proxy's. Too high lets clients spoof their address; unset means every user shares one limit. |
| `WEB_CONCURRENCY` | `2` for a small instance | gunicorn worker processes. Raise it with memory. |
| `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | from an email provider (SMTP) | Password-reset emails. Until set, they print to the server log. |
| `PORT` | set by the platform | `start.sh` listens on it. |

Never set `DJANGO_DEBUG` or `DJANGO_SECURE_COOKIES=0` in production.

### Steps, once a provider is chosen

1. Create a PostgreSQL database with **automated daily backups**. Do a test restore once, before real data is in it.
2. Create a web service from `backend/Dockerfile` (build context `backend`), set the variables above, and set its health check path to `/healthz`.
3. Point a domain at it (e.g. `api.yourdomain.com`). The platform issues the HTTPS certificate.
4. Create an admin account: `python manage.py createsuperuser` in the platform's shell.
5. In Xcode, set `BASELINE_PRODUCTION_API_URL` (project build settings) to `https://api.yourdomain.com`. Release builds (Archive, TestFlight) use it, and plain HTTP is refused by iOS, as it should be.
6. Add an uptime check on `/healthz` and error reporting (e.g. Sentry). Without these you hear about outages from users.

Migrations run on every start. That's fine with one instance. With several, run `manage.py migrate` as a separate release step instead.

## Before other people use it

**Apple**
- Apple Developer Program ($99/year) for TestFlight and the App Store.
- A privacy policy URL, and the App Store privacy answers. Collected and linked to the account: email, profile, and fitness data (activities, power, heart rate). Body measurements aren't collected; they stay on the phone. Baseline has no tracking or ads.
- In-app account deletion is required, and it's already built.

**Product gaps**
- Sign-up doesn't verify the email address yet.
- There's no terms page.
- Imports run during the request. That's fine for single FIT files, but bulk history import would need a background worker.

**Data**
- Ride files can contain GPS. Baseline currently stores no location from them, and the privacy policy should say so.
- Athletes can already export everything (`account/export/`).

## Choosing a host

Anything that runs a Docker image next to managed PostgreSQL works: Render, Railway, Fly.io, or Google Cloud Run with Cloud SQL. For a first deployment, Render or Railway are the simplest (web service + database + HTTPS from one dashboard). Fly.io is cheaper at small scale but more hands-on. Free tiers tend to sleep the server or expire the database, which would lose data. An always-on service with a persistent, backed-up database costs a small monthly amount; check current pricing before choosing.

## Releasing the Mac app

```bash
mac/build-dmg.sh
```

This builds the app, puts the server inside, refuses to go on if it finds a database, a key, an activity file, or this Mac's paths in there, signs it, and writes `mac/build/Baseline-mac-apple-silicon.dmg`. The first run downloads the redistributable Python it carries and checks its hash.

1. Raise `MARKETING_VERSION` (both app configurations in the Xcode project) and build.
2. Open the DMG, copy the app out, and check it: the sample athlete, the coach, a `.fit` import, and that quitting leaves no `baseline-server` running.
3. Publish it with the same file name, so the README's download link keeps working:

```bash
gh release create v0.1.0 mac/build/Baseline-mac-apple-silicon.dmg --title "Baseline 0.1.0 for Mac" --notes-file docs/releases/0.1.0.md
```

**Without a paid Apple developer account** ($99 a year) the app is signed "ad hoc". It runs, but macOS makes each person allow it once in System Settings. With one, set `SIGN_IDENTITY` and `NOTARY_PROFILE` (see the script) and it's signed and notarised, and opens normally. That path is written but hasn't been run.
