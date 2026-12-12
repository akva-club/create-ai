import io
import json

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.management import CommandError, call_command
from django.http import HttpResponse
from django.test import TestCase, override_settings

from backend.core.projects.models import Project
from backend.core.tests.helpers import csrf_client, csrf_headers
from backend.core.uploads.models import Upload

TEST_SETTINGS = {
    "PASSWORD_HASHERS": ["django.contrib.auth.hashers.MD5PasswordHasher"],
}


@override_settings(**TEST_SETTINGS)
class SessionTests(TestCase):
    def setUp(self) -> None:
        """Create isolated fixtures for this test case."""
        self.user = get_user_model().objects.create_user("demo", password="demo-pass")
        self.client = csrf_client()

    def login(self, password: str = "demo-pass", **extra: object) -> HttpResponse:
        """Login."""
        return self.client.post(
            "/api/session/",
            data=json.dumps({"password": password}),
            content_type="application/json",
            **csrf_headers(self.client),
            **extra,
        )

    def test_anonymous_get_sets_csrf_without_creating_session_or_product(self) -> None:
        """Verify anonymous get sets csrf without creating session or product."""
        response = self.client.get("/api/session/")
        self.assertEqual(response.json(), {"authenticated": False, "username": None})
        self.assertIn("csrftoken", response.cookies)
        self.assertEqual(response["Cache-Control"], "private,no-store")
        self.assertEqual(Session.objects.count(), 0)
        self.assertEqual(Project.objects.count(), 0)
        self.assertEqual(Upload.objects.count(), 0)

    def test_login_rotates_csrf_and_session_persists_across_client(self) -> None:
        """Verify login rotates csrf and session persists across client."""
        old_token = self.client.cookies["csrftoken"].value
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"authenticated": True, "username": "demo"})
        self.assertNotEqual(self.client.cookies["csrftoken"].value, old_token)
        cookie = response.cookies["sessionid"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertFalse(cookie["secure"])
        restored = csrf_client()
        restored.cookies["sessionid"] = self.client.cookies["sessionid"].value
        self.assertTrue(restored.get("/api/session/").json()["authenticated"])

    def test_wrong_password_and_inactive_demo_are_401(self) -> None:
        """Verify wrong password and inactive demo are 401."""
        response = self.login("wrong")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "AUTH_REQUIRED")
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(Session.objects.count(), 0)

    def test_missing_demo_is_not_created_by_login(self) -> None:
        """Verify missing demo is not created by login."""
        self.user.delete()
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_login_csrf_and_origin_are_enforced(self) -> None:
        """Verify login csrf and origin are enforced."""
        response = self.client.post(
            "/api/session/", data='{"password":"demo-pass"}', content_type="application/json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CSRF_FAILED")
        self.assertEqual(self.login(HTTP_ORIGIN="https://untrusted.example").status_code, 403)

    def test_logout_requires_current_csrf_and_clears_session(self) -> None:
        """Verify logout requires current csrf and clears session."""
        old_token = self.client.cookies["csrftoken"].value
        self.login()
        response = self.client.delete("/api/session/", HTTP_X_CSRFTOKEN=old_token)
        self.assertEqual(response.status_code, 403)
        response = self.client.delete("/api/session/", **csrf_headers(self.client))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"authenticated": False, "username": None})
        self.assertFalse(self.client.get("/api/session/").json()["authenticated"])
        self.assertEqual(Session.objects.count(), 0)

    def test_invalid_json_and_password_shape_are_400(self) -> None:
        """Verify invalid json and password shape are 400."""
        for body in [
            "null",
            "[]",
            "{}",
            "invalid",
            '{"password":1}',
            '{"password":"demo-pass","username":"other"}',
        ]:
            with self.subTest(body=body):
                response = self.client.post(
                    "/api/session/",
                    data=body,
                    content_type="application/json",
                    **csrf_headers(self.client),
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "VALIDATION_ERROR")
        response = self.client.post(
            "/api/session/",
            data="password=demo-pass",
            content_type="text/plain",
            **csrf_headers(self.client),
        )
        self.assertEqual(response.status_code, 400)

    def test_unsupported_method_is_405(self) -> None:
        """Verify unsupported method is 405."""
        response = self.client.put("/api/session/", **csrf_headers(self.client))
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "GET, POST, DELETE")


@override_settings(**TEST_SETTINGS)
class DemoCommandTests(TestCase):
    def test_explicit_creation_and_idempotence_never_seed_product(self) -> None:
        """Verify explicit creation and idempotence never seed product."""
        output = io.StringIO()
        with override_settings(DEMO_PASSWORD="private-password"):
            call_command("setup_demo", stdout=output)
        user = get_user_model().objects.get(username="demo")
        self.assertTrue(user.check_password("private-password"))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        with override_settings(DEMO_PASSWORD="new-private-password"):
            call_command("setup_demo", stdout=output)
        user.refresh_from_db()
        self.assertTrue(user.check_password("private-password"))
        self.assertEqual(get_user_model().objects.count(), 1)
        self.assertEqual(Project.objects.count(), 0)
        self.assertEqual(Upload.objects.count(), 0)
        self.assertNotIn("private-password", output.getvalue())

    def test_password_is_required_and_reset_is_explicit(self) -> None:
        """Reject absent configuration and reset only when explicitly requested."""
        with override_settings(DEMO_PASSWORD=""), self.assertRaises(CommandError):
            call_command("setup_demo", stdout=io.StringIO())
        self.assertFalse(get_user_model().objects.exists())
        with override_settings(DEMO_PASSWORD="configured-password"):
            call_command("setup_demo", stdout=io.StringIO())
        user = get_user_model().objects.get(username="demo")
        self.assertTrue(user.check_password("configured-password"))
        with override_settings(DEMO_PASSWORD="new-password"):
            call_command("setup_demo", reset_password=True, stdout=io.StringIO())
        user.refresh_from_db()
        self.assertTrue(user.check_password("new-password"))
