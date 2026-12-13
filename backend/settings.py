"""Docker runtime configuration with PostgreSQL-owned durable operation state."""

import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from backend.core.sessions.configuration import SocialAuthConfiguration

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY is required; run ./setup.sh first.")
DEBUG = os.environ.get("DJANGO_DEBUG", "0") == "1"
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"]
SOCIAL_AUTH = SocialAuthConfiguration.from_environment(os.environ)
ALLOWED_HOSTS.extend(
    urlsplit(value).hostname for value in (SOCIAL_AUTH.backend_origin, SOCIAL_AUTH.frontend_origin)
)
CSRF_TRUSTED_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    SOCIAL_AUTH.backend_origin,
    SOCIAL_AUTH.frontend_origin,
]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.headless",
    "backend.core.apps.CoreConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "backend.core.uploads.middleware.UploadRequestMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "backend.urls"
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
SESSION_COOKIE_DOMAIN = SOCIAL_AUTH.cookie_domain
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_DOMAIN = SOCIAL_AUTH.cookie_domain
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = os.environ.get("DJANGO_COOKIE_SECURE", "0") == "1"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
SECURE_PROXY_SSL_HEADER = (
    ("HTTP_X_FORWARDED_PROTO", "https")
    if os.environ.get("DJANGO_TRUST_PROXY", "0") == "1"
    else None
)
if SOCIAL_AUTH.backend_origin.startswith("https://") and not SESSION_COOKIE_SECURE:
    raise ImproperlyConfigured("HTTPS authentication requires DJANGO_COOKIE_SECURE=1.")
CSRF_FAILURE_VIEW = "backend.core.api.http.csrf_failure"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

AUTHENTICATION_BACKENDS = ["backend.core.sessions.backends.SocialSessionBackend"]
SOCIALACCOUNT_ONLY = True
HEADLESS_ONLY = True
HEADLESS_CLIENTS = ["browser"]
HEADLESS_FRONTEND_URLS = {
    "socialaccount_login_error": f"{SOCIAL_AUTH.frontend_origin}/auth/callback",
}
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*"]
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_EMAIL_NOTIFICATIONS = False
ACCOUNT_DEFAULT_HTTP_PROTOCOL = urlsplit(SOCIAL_AUTH.backend_origin).scheme
SOCIALACCOUNT_AUTO_SIGNUP = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = False
SOCIALACCOUNT_STORE_TOKENS = False
SOCIALACCOUNT_REQUESTS_TIMEOUT = 10
SOCIALACCOUNT_ADAPTER = "backend.core.sessions.adapter.SocialAccountAdapter"
SOCIALACCOUNT_PROVIDERS = SOCIAL_AUTH.provider_settings()

CACHE_TTL_SECONDS = int(os.environ.get("CACHE_TTL_SECONDS", "300"))
BROWSER_STREAM_REDIS_URL = os.environ.get("BROWSER_STREAM_REDIS_URL", "redis://redis-stream:6379/0")
BROWSER_EGRESS_PROXY = os.environ.get("BROWSER_EGRESS_PROXY", "http://egress:8080")
BROWSER_QUEUE = os.environ.get("BROWSER_QUEUE", "browser")
BROWSER_SESSION_SECONDS = 180
BROWSER_MAX_PENDING = 20
BROWSER_MAX_RUNNING = 2
BROWSER_ARTIFACT_ROOT = Path(os.environ.get("BROWSER_ARTIFACT_ROOT", BASE_DIR / "data/browser"))
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0")
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_BROKER_CONNECTION_TIMEOUT = 3
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 240, "socket_timeout": 3}
CELERY_TASK_SOFT_TIME_LIMIT = 195
CELERY_TASK_TIME_LIMIT = 210
MEDIA_ROOT = BASE_DIR / "data/uploads"
MEDIA_URL = "/media/"
STATIC_URL = "/static/"
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:4b")
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "ollama")
if LLM_PROVIDER not in {"ollama", "claude"}:
    raise ImproperlyConfigured("LLM_PROVIDER must be ollama or claude.")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")
FFMPEG_PATH = os.environ.get("FFMPEG_PATH", "ffmpeg")
VIDEO_FONT_PATH = os.environ.get(
    "VIDEO_FONT_PATH", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
)
RENDER_TIMEOUT_SECONDS = 150.0
# Shared secret of the GPU worker on the artist's PC; empty disables the worker API.
VIDEO_WORKER_TOKEN = os.environ.get("VIDEO_WORKER_TOKEN", "").strip()

SCRAPECREATORS_API_KEYS = tuple(
    key for key in re.split(r"[\s,;]+", os.environ.get("SCRAPECREATORS_API_KEYS", "")) if key
)
try:
    CREDIT_SPEND_LIMIT = int(os.environ.get("CREDIT_SPEND_LIMIT", "80"))
    CREDIT_RESERVE = int(os.environ.get("CREDIT_RESERVE", "20"))
    initial_credits = os.environ.get("PROVIDER_INITIAL_CREDITS", "").strip()
    PROVIDER_INITIAL_CREDITS = int(initial_credits) if initial_credits else None
except ValueError:
    raise ImproperlyConfigured("Provider credit settings must be whole numbers.") from None
if CREDIT_SPEND_LIMIT < 0 or CREDIT_RESERVE < 0 or (PROVIDER_INITIAL_CREDITS or 0) < 0:
    raise ImproperlyConfigured("Provider credit settings must not be negative.")
