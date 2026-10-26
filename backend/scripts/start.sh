#!/bin/sh
# Starts the API the way a deployed environment runs it: apply migrations, create
# the rate-limit cache table, collect static files, then serve with gunicorn.
# Requires DJANGO_SECRET_KEY and (in production) DATABASE_URL.
set -eu
cd "$(dirname "$0")/.."

python manage.py migrate --noinput
python manage.py createcachetable
python manage.py collectstatic --noinput --verbosity 0

exec gunicorn config.wsgi:application \
  --bind "${BIND_ADDRESS:-0.0.0.0}:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --timeout 60 \
  --access-logfile - \
  "$@"
