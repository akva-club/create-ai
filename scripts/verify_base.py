#!/usr/bin/env python3
"""Read-only BASE acceptance check against the configured, real PostgreSQL database."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")

import django  # noqa: E402

django.setup()

from django.apps import apps  # noqa: E402
from django.contrib.auth.models import Group, User  # noqa: E402
from django.contrib.sessions.models import Session  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client  # noqa: E402

SERVICE_TABLES = {
    "auth_group",
    "auth_group_permissions",
    "auth_permission",
    "auth_user",
    "auth_user_groups",
    "auth_user_user_permissions",
    "django_content_type",
    "django_migrations",
    "django_session",
}


def verify() -> dict:
    call_command("check")
    call_command("migrate", check=True, verbosity=0)
    call_command("makemigrations", check=True, dry_run=True, verbosity=0)
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1, current_database(), current_setting('server_version')")
        one, database, version = cursor.fetchone()
        if one != 1 or not 170000 <= connection.pg_version < 180000:
            raise RuntimeError("Expected a real PostgreSQL 17 connection.")
        cursor.execute("SELECT DISTINCT app FROM django_migrations ORDER BY app")
        migration_apps = [row[0] for row in cursor.fetchall()]
    tables = set(connection.introspection.table_names())
    if tables != SERVICE_TABLES:
        raise RuntimeError("Database contains unexpected or missing tables.")
    if migration_apps != ["auth", "contenttypes", "sessions"]:
        raise RuntimeError("Unexpected applied migration applications.")
    if list(apps.get_app_config("core").get_models()):
        raise RuntimeError("Product models are forbidden during BASE.")
    counts = {
        "users": User.objects.count(),
        "groups": Group.objects.count(),
        "sessions": Session.objects.count(),
    }
    if any(counts.values()):
        raise RuntimeError("BASE must not create users, groups or sessions.")
    client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
    response = client.get("/api/health/")
    if response.status_code != 200 or response.json() != {"status": "OK", "database": "CONNECTED"}:
        raise RuntimeError("HTTP health contract failed.")
    token = client.cookies["csrftoken"].value
    graphql = client.post(
        "/api/graphql/",
        data=json.dumps({"query": "{ health }"}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    if graphql.status_code != 200 or graphql.json() != {"data": {"health": "OK"}}:
        raise RuntimeError("GraphQL health contract failed.")
    return {
        "status": "BASE_READY",
        "database": database,
        "postgresql": version,
        "tables": sorted(tables),
        "migrationApps": migration_apps,
        "productModels": 0,
        **counts,
        "httpHealth": 200,
        "graphqlHealth": "OK",
    }


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
