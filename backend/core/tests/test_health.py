import json
from unittest.mock import Mock, patch

from django.conf import settings
from django.db import OperationalError, connection
from django.http import HttpResponse
from django.test import Client, SimpleTestCase, TestCase

from backend.core.database import database_connected


class DatabaseFailureTests(SimpleTestCase):
    @patch("backend.core.database.connection")
    def test_select_one_and_connection_failure(self, database: Mock) -> None:
        """Verify select one and connection failure."""
        cursor = database.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (1,)
        self.assertTrue(database_connected())
        cursor.execute.assert_called_once_with("SELECT 1")
        cursor.execute.side_effect = OperationalError("private connection details")
        self.assertFalse(database_connected())
        database.close.assert_called_once()


class HttpContractTests(SimpleTestCase):
    def setUp(self) -> None:
        """Create isolated fixtures for this test case."""
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")

    def graphql(self, query: str = "{ health }", **headers: object) -> HttpResponse:
        """Graphql."""
        return self.client.post(
            "/api/graphql/",
            data=json.dumps({"query": query}),
            content_type="application/json",
            **headers,
        )

    def csrf_token(self) -> str:
        """Csrf token."""
        with patch("backend.core.health.database_connected", return_value=True):
            self.client.get("/api/health/")
        return self.client.cookies["csrftoken"].value

    @patch("backend.core.health.database_connected", return_value=True)
    def test_health_connected_without_auth(self, _: Mock) -> None:
        """Verify health connected without auth."""
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "OK", "database": "CONNECTED"})
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertIn("csrftoken", response.cookies)
        self.assertNotIn("sessionid", response.cookies)

    @patch("backend.core.health.database_connected", return_value=False)
    def test_health_database_down_is_sanitized_503(self, _: Mock) -> None:
        """Verify health database down is sanitized 503."""
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "ERROR", "database": "UNAVAILABLE"})

    def test_graphql_requires_csrf_even_for_health(self) -> None:
        """Verify graphql requires csrf even for health."""
        response = self.graphql()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CSRF_FAILED")
        self.assertEqual(response["Cache-Control"], "private,no-store")

    @patch("backend.core.health.database_connected", return_value=True)
    def test_graphql_public_health_with_valid_csrf(self, _: Mock) -> None:
        """Verify graphql public health with valid csrf."""
        response = self.graphql(HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"data": {"health": "OK"}})

    @patch("backend.core.health.database_connected", return_value=False)
    def test_graphql_health_database_down(self, _: Mock) -> None:
        """Verify graphql health database down."""
        response = self.graphql(HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertEqual(response.json(), {"data": {"health": "ERROR"}})

    def test_graphql_rejects_untrusted_origin(self) -> None:
        """Verify graphql rejects untrusted origin."""
        response = self.graphql(
            HTTP_X_CSRFTOKEN=self.csrf_token(), HTTP_ORIGIN="https://untrusted.example"
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CSRF_FAILED")

    def test_graphql_rejects_non_json(self) -> None:
        """Verify graphql rejects non json."""
        response = self.client.post(
            "/api/graphql/",
            data="query={health}",
            content_type="text/plain",
            HTTP_X_CSRFTOKEN=self.csrf_token(),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "VALIDATION_ERROR")

    def test_graphql_invalid_query_reports_errors(self) -> None:
        """Verify graphql invalid query reports errors."""
        response = self.graphql("{ nonexistent }", HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertIn("errors", response.json())
        self.assertNotIn("traceback", response.content.decode().lower())

    def test_graphql_invalid_json_and_envelopes_are_400(self) -> None:
        """Verify graphql invalid json and envelopes are 400."""
        token = self.csrf_token()
        for body in [
            "invalid json",
            b"\xff",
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
                self.assertEqual(response["Cache-Control"], "private,no-store")

    def test_graphql_oversized_request_has_a_public_error(self) -> None:
        """Reject a request over the Django body limit before executing the query."""
        token = self.csrf_token()
        with self.settings(DATA_UPLOAD_MAX_MEMORY_SIZE=8):
            response = self.graphql(HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {"code": "VALIDATION_ERROR", "message": "Invalid JSON request body."},
        )

    def test_methods_and_unknown_paths(self) -> None:
        """Verify methods and unknown paths."""
        response = self.client.get("/api/graphql/")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "POST")
        response = self.client.put("/api/health/", HTTP_X_CSRFTOKEN=self.csrf_token())
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "GET")
        self.assertEqual(self.client.get("/api/projects/").status_code, 404)

    def test_loopback_hosts_and_postgresql_settings(self) -> None:
        """Verify loopback hosts and postgresql settings."""
        self.assertEqual(self.client.get("/api/health/", HTTP_HOST="example.org").status_code, 400)
        self.assertEqual(settings.DATABASES["default"]["ENGINE"], "django.db.backends.postgresql")
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, "Lax")


class PostgreSQLIntegrationTests(TestCase):
    def test_real_postgresql_and_health(self) -> None:
        """Verify real postgresql and health."""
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
