"""Exercise the real HTTP server with isolated persisted session fixtures."""

import tempfile
from http.cookiejar import Cookie
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.test import Client, LiveServerTestCase, override_settings

from backend.core.application import credit_ledger, provider_keys
from backend.core.tests.helpers import wav_bytes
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

    @override_settings(SCRAPECREATORS_API_KEYS=("isolated-ledger-only",))
    def test_guest_sessions_support_repeated_links_and_isolate_resources(self) -> None:
        """Use real session cookies across project, upload, chat, browser and credit requests."""
        for cached in (credit_ledger, provider_keys):
            cached.cache_clear()
            self.addCleanup(cached.cache_clear)
        path = "/api/session/guest/"
        self.assertEqual(self.http.request(path).status, 405)
        self.assertEqual(self.http.request(path, method="POST", csrf=False).status, 403)
        injected = self.http.request(path, method="POST", payload={"guestId": str(self.owner.pk)})
        self.assertEqual(injected.status, 400)
        self.assertEqual(User.objects.count(), 2)
        workspace = self.http.request(path, method="POST")
        self.assertEqual(workspace.status, 200)
        self.assertFalse(workspace.body["authenticated"])
        self.assertIsNone(workspace.body["user"])
        guest_id = workspace.body["guestId"]
        self.assertFalse(User.objects.get(pk=guest_id).has_usable_password())
        self.assertEqual(self.http.request(path, method="POST").body, workspace.body)
        self.assertEqual(self.http.request("/api/session/").body, workspace.body)
        self.assertEqual(User.objects.count(), 3)
        for index in range(6):
            project = self.http.request(
                "/api/graphql/",
                method="POST",
                payload={
                    "query": "mutation($i:CreateProjectInput!){createProject(input:$i){id}}",
                    "variables": {
                        "i": {
                            "title": f"Track {index}",
                            "artist": "Artist",
                            "tags": [],
                            "sourceUrl": f"https://example.com/track/{index}",
                        }
                    },
                },
            )
            self.assertNotIn("errors", project.body)
        query = {"query": "{ projects { id } providerQuota { creditsCharged } }"}
        data = self.http.request("/api/graphql/", method="POST", payload=query).body["data"]
        self.assertEqual(len(data["projects"]), 6)
        self.assertEqual(data["providerQuota"]["creditsCharged"], 0)
        upload = self.http.upload(
            "/api/uploads/",
            field="file",
            filename="song.wav",
            content=wav_bytes(),
            content_type="audio/wav",
        )
        audio = f"/api/uploads/{upload.body['uploadId']}/audio/"
        self.assertEqual(self.http.download(audio).content, wav_bytes())
        chat = self.http.request("/api/conversations/", method="POST", payload={"messages": []})
        self.assertEqual(chat.status, 201)
        job = self.http.request(
            "/api/browser/",
            method="POST",
            payload={"target": "https://example.com/", "key": str(uuid4())},
        )
        self.assertEqual(job.status, 202)
        resources = [f"/api/browser/{job.body['id']}/", f"/api/conversations/{chat.body['id']}/"]
        other = HttpClient(self.live_server_url)
        other.request("/api/session/")
        self.assertNotEqual(other.request(path, method="POST").body["guestId"], guest_id)
        for resource in resources:
            self.assertEqual(self.http.request(resource).status, 200)
            self.assertEqual(other.request(resource).status, 404)
        self.assertEqual(other.download(audio).status, 404)
        self.assertEqual(
            other.request("/api/graphql/", method="POST", payload=query).body["data"]["projects"],
            [],
        )
        ended = self.http.request("/api/session/", method="DELETE")
        self.assertNotIn("guestId", ended.body)
        self.assertNotEqual(self.http.request(path, method="POST").body["guestId"], guest_id)
        self.assertEqual(self.http.download(audio).status, 404)

    def test_guest_start_preserves_an_existing_account(self) -> None:
        """Never replace a Google session if another tab already completed sign-in."""
        owner = self.account_http(self.owner)
        state = owner.request("/api/session/guest/", method="POST").body
        self.assertEqual(state["user"]["id"], str(self.owner.pk))
        self.assertNotIn("guestId", state)
        self.assertEqual(User.objects.count(), 2)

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
