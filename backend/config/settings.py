"""
Django settings for the Baseline backend.

All deployment-specific values come from environment variables (see the
repository's .env.example). Defaults are safe: DEBUG is off and a secret key
is required unless DJANGO_DEBUG=1 is set explicitly for local development.
"""

import os
import sys
from datetime import timedelta
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Optional repo-root .env for local development; real environments set variables directly.
load_dotenv(BASE_DIR.parent / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"
    else:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is off.")

# Running privately inside the Mac app (desktop/server.py, decision 065), not as a deployed API.
DESKTOP = env_bool("BASELINE_DESKTOP", False)

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "knox",
    "accounts",
    "training",
    "coach",
]

MIDDLEWARE = [
    "config.health.HealthCheckMiddleware",  # first: skips the HTTPS redirect and host check
    "django.middleware.security.SecurityMiddleware",
    # Serves the admin's and reset page's static files without a separate web server.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Database: PostgreSQL in deployed environments via DATABASE_URL; SQLite is the
# zero-setup local fallback.
DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=60,
    )
}


# Authentication: email is the login identifier; passwords use Django's hashers.
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# The iOS app authenticates with per-device tokens (django-rest-knox). The
# server stores only a hash of each token; the app keeps the token in the iOS
# Keychain. A token stays valid while it is used at least once every 30 days.
REST_KNOX = {
    "TOKEN_TTL": timedelta(days=30),
    "AUTO_REFRESH": True,
}

# Browser sessions are used only by the Django admin and the password-reset web page.
# Cookies are HTTPS-only unless DEBUG is on; DJANGO_SECURE_COOKIES=0 is only for
# serving to a phone over plain HTTP on a local network (scripts/serve-lan.sh).
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", not DEBUG)
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE

PASSWORD_RESET_TIMEOUT = 60 * 60 * 3  # reset links expire after three hours


# HTTPS in deployed environments. Hosting platforms terminate TLS at a proxy and
# forward the original scheme in X-Forwarded-Proto; trust that header only when
# DJANGO_BEHIND_PROXY=1, because a client could otherwise set it themselves.
if env_bool("DJANGO_BEHIND_PROXY", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", False)
# Start small (e.g. 3600) and raise to 31536000 once HTTPS is confirmed working:
# browsers remember HSTS and refuse plain HTTP for that long.
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS", False)


REST_FRAMEWORK = {
    # Token auth sends no ambient cookies, so the API needs no CSRF protection.
    "DEFAULT_AUTHENTICATION_CLASSES": ["knox.auth.TokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    # Behind a proxy every request arrives from the proxy's address, so rate limits
    # need the client address from X-Forwarded-For. Set to the number of proxies.
    "NUM_PROXIES": int(os.environ["DJANGO_NUM_PROXIES"]) if os.environ.get("DJANGO_NUM_PROXIES") else None,
    # Only views that declare a throttle_scope are limited.
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {
        # Per client IP. Applied to login, sign-up, and password-reset endpoints.
        "auth": os.environ.get("AUTH_THROTTLE_RATE", "10/min"),
        # File uploads, per athlete. Generous for catching up on a backlog of exports.
        "imports": os.environ.get("IMPORT_THROTTLE_RATE", "120/hour"),
        # Coach messages, per athlete. Each can take a few seconds of model time.
        "coach": os.environ.get("COACH_THROTTLE_RATE", "240/hour"),
    },
}

# The coach's language model. It runs on this machine through Ollama and is only ever
# reached from here; if it can't be reached, the coach falls back to its rules and says so.
COACH_PROVIDER = os.environ.get("COACH_PROVIDER", "ollama")  # ollama or rules
COACH_MODEL = os.environ.get("COACH_MODEL", "qwen3.5:9b")  # decision 062
# PDFs, Markdown, or text the coach draws on when it answers (coach/documents.py, decision 063).
COACH_DOCUMENTS_DIR = Path(os.environ.get("COACH_DOCUMENTS_DIR", BASE_DIR / "coach" / "documents"))
if sys.argv[1:2] == ["test"]:  # tests always read the same invented documents, never yours
    COACH_DOCUMENTS_DIR = BASE_DIR / "coach" / "tests" / "documents"
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_TIMEOUT_SECONDS = float(os.environ.get("OLLAMA_TIMEOUT_SECONDS", "45"))


# Email: printed to the server console locally. Configure SMTP variables to send for real.
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "Baseline <no-reply@localhost>")


LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"  # storage and server time; each user's display zone lives on their profile
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # Hashed, compressed copies made by collectstatic. Locally (DEBUG) files are served as-is.
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if DEBUG
        else "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

# Rate limits are counted in the cache. Several server processes must share one
# count, so outside DEBUG the cache lives in the database (created by
# `manage.py createcachetable`, which scripts/start.sh runs; tests create it themselves).
CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "django_cache"}
        if env_bool("DJANGO_DATABASE_CACHE", not DEBUG)
        else {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}
    )
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Uploaded FIT files are read in memory and never written to disk or kept.
FILE_UPLOAD_MAX_MEMORY_SIZE = 11 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 11 * 1024 * 1024

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "loggers": {
        "accounts": {"handlers": ["console"], "level": os.environ.get("APP_LOG_LEVEL", "INFO")},
        "training": {"handlers": ["console"], "level": os.environ.get("APP_LOG_LEVEL", "INFO")},
    },
}
