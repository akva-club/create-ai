"""Local, PostgreSQL-only settings."""

import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY is required; run ./setup.sh first.")
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"]
CSRF_TRUSTED_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "backend.core.apps.CoreConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "backend.core.uploads.middleware.UploadRequestMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "backend.urls"
WSGI_APPLICATION = "backend.wsgi.application"
ASGI_APPLICATION = "backend.asgi.application"
APPEND_SLASH = False

database_url = os.environ.get("DATABASE_URL", "").strip()
try:
    parsed_url = urlsplit(database_url)
    if parsed_url.scheme not in {"postgres", "postgresql"}:
        raise ValueError
    if not parsed_url.hostname or not parsed_url.path.strip("/"):
        raise ValueError
    database_config = dj_database_url.parse(database_url, conn_max_age=0)
except (ValueError, KeyError):
    raise ImproperlyConfigured(
        "Set DATABASE_URL to a valid PostgreSQL URL; run ./setup.sh first. SQLite is unsupported."
    ) from None
database_config.setdefault("OPTIONS", {}).setdefault("connect_timeout", 3)
DATABASES = {"default": database_config}

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = os.environ.get("DJANGO_COOKIE_SECURE", "0") == "1"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
CSRF_FAILURE_VIEW = "backend.core.api.http.csrf_failure"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

CACHE_TTL_SECONDS = int(os.environ.get("CACHE_TTL_SECONDS", "300"))
MEDIA_ROOT = BASE_DIR / "data/uploads"
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "")
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:4b")

SCRAPECREATORS_API_KEYS = tuple(
    key for key in re.split(r"[\s,;]+", os.environ.get("SCRAPECREATORS_API_KEYS", "")) if key
)
try:
    CREDIT_SPEND_LIMIT = int(os.environ.get("CREDIT_SPEND_LIMIT", "80"))
    DEMO_CREDIT_RESERVE = int(os.environ.get("DEMO_CREDIT_RESERVE", "20"))
    initial_credits = os.environ.get("PROVIDER_INITIAL_CREDITS", "").strip()
    PROVIDER_INITIAL_CREDITS = int(initial_credits) if initial_credits else None
except ValueError:
    raise ImproperlyConfigured("Provider credit settings must be whole numbers.") from None
if CREDIT_SPEND_LIMIT < 0 or DEMO_CREDIT_RESERVE < 0 or (PROVIDER_INITIAL_CREDITS or 0) < 0:
    raise ImproperlyConfigured("Provider credit settings must not be negative.")
