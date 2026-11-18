#!/bin/sh
# Serves the API to your iPhone over your Wi-Fi during development.
#
# The iPhone build of the app (Debug) connects to http://<this Mac>.local:8000.
# This runs with DEBUG off, so a stranger on a shared network never sees debug
# pages, but it is still plain HTTP on your local network: use it on networks you
# trust, and stop it (Ctrl-C) when you're done. Data stays in backend/db.sqlite3.
set -eu
cd "$(dirname "$0")/.."
# Anything the server creates (the database if it's new, SQLite's journal) is readable by
# you alone, not by other accounts on this Mac.
umask 077

HOST="$(scutil --get LocalHostName).local"
SECRET_FILE=".lan-secret-key"  # gitignored; keeps password-reset links valid across restarts
if [ ! -s "$SECRET_FILE" ]; then
  (umask 077 && .venv/bin/python -c "import secrets; print(secrets.token_urlsafe(50))" > "$SECRET_FILE")
fi

export DJANGO_DEBUG=0
export DJANGO_SECRET_KEY="$(cat "$SECRET_FILE")"
export DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1,$HOST"
export DJANGO_SECURE_COOKIES=0  # plain HTTP, so cookies can't be HTTPS-only
export PATH="$PWD/.venv/bin:$PATH"

echo "Serving Baseline at http://$HOST:${PORT:-8000} (health check: http://$HOST:${PORT:-8000}/healthz)"
exec scripts/start.sh --reload "$@"
