"""Runs Baseline's server for the Mac app, for as long as the app is open.

The app starts this with:
- file descriptor 3: a socket already listening on 127.0.0.1. The app picks the port, so
  nothing else can take it in between, and nothing outside this Mac can reach it.
- standard input: a pipe the app holds open. When the app goes away for any reason, the
  pipe closes and the server stops, so it's never left running.
- BASELINE_DATA_DIR: where this Mac's database, key, and the coach's documents live.
- BASELINE_DESKTOP_SECRET: made for this launch; only the app can ask for the sample athlete.

It's one process with threads, which is enough for one person. A deployed API runs on
gunicorn (scripts/start.sh).
"""

import logging
import os
import secrets
import socket
import sqlite3
import sys
import threading
from datetime import datetime
from pathlib import Path

SOCKET_FD = 3
BACKUPS_KEPT = 3


def configure(data: Path) -> None:
    """Settings for one person on one Mac, before Django reads them."""
    os.umask(0o077)  # the database holds training history: readable by this Mac user only
    data.mkdir(parents=True, exist_ok=True)
    (data / "Coach documents").mkdir(exist_ok=True)
    key = data / "secret-key"
    if not key.exists():
        key.write_text(secrets.token_urlsafe(50))
    os.environ.update({
        "BASELINE_DESKTOP": "1",
        "DJANGO_SETTINGS_MODULE": "config.settings",
        "DJANGO_SECRET_KEY": key.read_text().strip(),
        "DJANGO_DEBUG": "0",
        "DJANGO_ALLOWED_HOSTS": "127.0.0.1",
        "DJANGO_DATABASE_CACHE": "0",  # one process, so rate limits can be counted in memory
        "DJANGO_SECURE_COOKIES": "0",  # the reset page is plain HTTP on this Mac
        "DATABASE_URL": f"sqlite:///{data / 'baseline.sqlite3'}?timeout=20",
        "COACH_DOCUMENTS_DIR": str(data / "Coach documents"),
        "EMAIL_BACKEND": "desktop.mail.OpenInBrowser",
    })


def back_up(database: Path) -> None:
    """A copy from before a new version changes the database, keeping the last few."""
    folder = database.parent / "Backups"
    folder.mkdir(exist_ok=True)
    with sqlite3.connect(database) as source, sqlite3.connect(folder / f"{datetime.now():%Y-%m-%d-%H%M%S}.sqlite3") as copy:
        source.backup(copy)
    for old in sorted(folder.glob("*.sqlite3"))[:-BACKUPS_KEPT]:
        old.unlink()


def prepare(database: Path) -> None:
    from django.core.management import call_command
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    existed = database.exists()
    executor = MigrationExecutor(connection)
    if executor.migration_plan(executor.loader.graph.leaf_nodes()):
        if existed:
            back_up(database)
        call_command("migrate", interactive=False, verbosity=0)


def stop_with_the_app() -> None:
    sys.stdin.buffer.read()  # returns only when the app closes its end
    os._exit(0)


def main() -> None:
    data = Path(os.environ["BASELINE_DATA_DIR"])
    configure(data)
    threading.Thread(target=stop_with_the_app, daemon=True).start()

    import django
    django.setup()
    from django.core.servers.basehttp import ThreadedWSGIServer, WSGIRequestHandler
    from django.core.wsgi import get_wsgi_application

    prepare(data / "baseline.sqlite3")
    listening = socket.socket(fileno=SOCKET_FD)
    server = ThreadedWSGIServer(listening.getsockname(), WSGIRequestHandler, bind_and_activate=False)
    server.socket.close()
    server.socket = listening
    server.server_address = listening.getsockname()
    server.server_name, server.server_port = server.server_address
    server.setup_environ()
    server.daemon_threads = True
    server.set_app(get_wsgi_application())
    logging.getLogger("django.server").setLevel(logging.ERROR)  # not a line per request
    print("ready", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
