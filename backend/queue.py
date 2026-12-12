"""The configured durable task transport; PostgreSQL retains authoritative job state."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
app = Celery("akva", include=["backend.core.browser.tasks"])
app.config_from_object("django.conf:settings", namespace="CELERY")
