import json
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.db import OperationalError, connection
from django.test import Client, SimpleTestCase, TestCase

from backend.core.database import database_connected


class DatabaseFailureTests(SimpleTestCase):
    @patch("backend.core.database.connection")
    def test_select_one_and_connection_failure(self, database):
        cursor = database.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (1,)
        self.assertTrue(database_connected())
        cursor.execute.assert_called_once_with("SELECT 1")
        cursor.execute.side_effect = OperationalError("private connection details")
        self.assertFalse(database_connected())
        database.close.assert_called_once()


class HttpContractTests(SimpleTestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")

    def graphql(self, query="{ health }", **headers):
        return self.client.post(
            "/api/graphql/",
            data=json.dumps({"query": query}),
            content_type="application/json",
            **headers,
        )

    def csrf_token(self):
        with patch("backend.core.views.database_connected", return_value=True):
            self.client.get("/api/health/")
        return self.client.cookies["csrftoken"].value

    @patch("backend.core.views.database_connected", return_value=True)
    def test_health_connected_without_auth(self, _):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "OK", "database": "CONNECTED"})
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertIn("csrftoken", response.cookies)
        self.assertNotIn("sessionid", response.cookies)

    @patch("backend.core.views.database_connected", return_value=False)
    def test_health_database_down_is_sanitized_503(self, _):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "ERROR", "database": "UNAVAILABLE"})

    def test_graphql_requires_csrf_even_for_health(self):
        response = self.graphql()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CSRF_FAILED")

    @patch("backend.core.schema.database_connected", return_value=True)
    def test_graphql_public_health_with_valid_csrf(self, _):
        response = self.graphql(HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"data": {"health": "OK"}})

    @patch("backend.core.schema.database_connected", return_value=False)
    def test_graphql_health_database_down(self, _):
        response = self.graphql(HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertEqual(response.json(), {"data": {"health": "ERROR"}})

    def test_graphql_rejects_untrusted_origin(self):
        response = self.graphql(
            HTTP_X_CSRFTOKEN=self.csrf_token(), HTTP_ORIGIN="https://untrusted.example"
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CSRF_FAILED")

    def test_graphql_rejects_non_json(self):
        response = self.client.post(
            "/api/graphql/",
            data="query={health}",
            content_type="text/plain",
            HTTP_X_CSRFTOKEN=self.csrf_token(),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "VALIDATION_ERROR")

    def test_graphql_invalid_query_reports_errors(self):
        response = self.graphql("{ nonexistent }", HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertIn("errors", response.json())
        self.assertNotIn("traceback", response.content.decode().lower())

    def test_graphql_invalid_json_and_envelopes_are_400(self):
        token = self.csrf_token()
        for body in [
            "invalid json",
            "null",
            "[]",
            "{}",
            '{"query":1}',
            '{"query":"{health}","variables":[]}',
            '{"query":"{health}","operationName":{}}',
        ]:
            with self.subTest(body=body):
                response = self.client.post(
                    "/api/graphql/",
                    data=body,
                    content_type="application/json",
                    HTTP_X_CSRFTOKEN=token,
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "VALIDATION_ERROR")

    def test_methods_and_unknown_paths(self):
        response = self.client.get("/api/graphql/")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "POST")
        response = self.client.put("/api/health/", HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "GET")
        self.assertEqual(self.client.get("/api/projects/").status_code, 404)

    def test_loopback_hosts_and_empty_core(self):
        self.assertEqual(self.client.get("/api/health/", HTTP_HOST="example.org").status_code, 400)
        self.assertEqual(list(apps.get_app_config("core").get_models()), [])
        self.assertEqual(settings.DATABASES["default"]["ENGINE"], "django.db.backends.postgresql")
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, "Lax")


class PostgreSQLIntegrationTests(TestCase):
    def test_real_postgresql_and_health(self):
        self.assertEqual(connection.vendor, "postgresql")
        self.assertTrue(170000 <= connection.pg_version < 180000)
        self.assertTrue(database_connected())
        client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        self.assertEqual(client.get("/api/health/").json()["database"], "CONNECTED")
        response = client.post(
            "/api/graphql/",
            data=json.dumps({"query": "{ health }"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(response.json(), {"data": {"health": "OK"}})
