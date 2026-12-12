"""Exercise the real HTTP server with isolated persisted session fixtures."""

import tempfile
from http.cookiejar import Cookie

from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.test import Client, LiveServerTestCase, override_settings

from scripts.http_client import HttpClient


class AccountHttpTests(LiveServerTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        """Isolate filesystem state before Django starts its actual HTTP server."""
        storage = tempfile.TemporaryDirectory()
        cls.addClassCleanup(storage.cleanup)
        configuration = override_settings(MEDIA_ROOT=storage.name)
        configuration.enable()
        cls.addClassCleanup(configuration.disable)
        super().setUpClass()

    def setUp(self) -> None:
        """Create isolated users; these fixtures are not successful external OAuth logins."""
        self.owner = get_user_model().objects.create_user("owner", email="owner@example.com")
        self.other = get_user_model().objects.create_user("other", email="other@example.com")
        self.http = HttpClient(self.live_server_url)
        self.http.request("/api/session/")

    def account_http(self, user: User) -> HttpClient:
        """Seed a persisted Django session fixture and use it over the real HTTP socket."""
        fixture = Client()
        fixture.force_login(user)
        client = HttpClient(self.live_server_url)
        client.cookies.set_cookie(
            Cookie(
                version=0,
                name="sessionid",
                value=fixture.cookies["sessionid"].value,
                port=None,
                port_specified=False,
                domain="localhost.local",
                domain_specified=False,
                domain_initial_dot=False,
                path="/",
                path_specified=True,
                secure=False,
                expires=None,
                discard=True,
                comment=None,
                comment_url=None,
                rest={"HttpOnly": None},
            )
        )
        client.request("/api/session/")
        return client

    def test_persisted_sessions_keep_account_ownership_and_logout_over_http(self) -> None:
        """Exercise real project writes and ownership without a password or fake OAuth route."""
        owner = self.account_http(self.owner)
        self.assertEqual(owner.request("/api/session/").body["user"]["id"], str(self.owner.pk))
        created = owner.request(
            "/api/graphql/",
            method="POST",
            payload={
                "query": "mutation($input:CreateProjectInput!){createProject(input:$input){id}}",
                "variables": {
                    "input": {
                        "title": "HTTP project",
                        "artist": "Account owner",
                        "tags": [],
                        "sourceUrl": "https://example.com/track",
                    }
                },
            },
        )
        self.assertNotIn("errors", created.body)
        project_id = created.body["data"]["createProject"]["id"]
        other = self.account_http(self.other)
        projects = other.request(
            "/api/graphql/", method="POST", payload={"query": "{ projects { id } }"}
        )
        self.assertEqual(projects.body, {"data": {"projects": []}})
        denied = other.request(
            "/api/graphql/",
            method="POST",
            payload={
                "query": "query($id:ID!){project(id:$id){id}}",
                "variables": {"id": project_id},
            },
        )
        self.assertEqual(denied.body["errors"][0]["extensions"]["code"], "VALIDATION_ERROR")
        self.assertFalse(owner.request("/api/session/", method="DELETE").body["authenticated"])
        self.assertFalse(owner.request("/api/session/").body["authenticated"])

    def test_removed_password_flow_is_rejected_over_real_http(self) -> None:
        """Reject credential submissions without creating accounts or authentication state."""
        denied = self.http.request(
            "/api/session/", method="POST", payload={"username": "owner", "password": "rejected"}
        )
        self.assertEqual(denied.status, 405)
        self.assertFalse(self.http.request("/api/session/").body["authenticated"])
        self.assertEqual(get_user_model().objects.count(), 2)

    def test_real_provider_start_requires_csrf_before_authentication(self) -> None:
        """Reject missing tokens and untrusted origins on actual OAuth start requests."""
        denied = self.http.request("/api/session/google/", method="POST", csrf=False)
        self.assertEqual(denied.status, 403)
        denied = self.http.request(
            "/api/session/google/",
            method="POST",
            headers={"Origin": "https://untrusted.example"},
        )
        self.assertEqual(denied.status, 403)
