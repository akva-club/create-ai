import json
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.test import Client, TestCase, override_settings

from backend.core.projects.models import Project
from backend.core.tests.helpers import csrf_headers, wav_bytes
from backend.core.tests.test_shared import brief_data


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RootIntegrationTests(TestCase):
    def setUp(self) -> None:
        """Create isolated fixtures for this test case."""
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        storage = override_settings(MEDIA_ROOT=self.directory.name)
        storage.enable()
        self.addCleanup(storage.disable)
        get_user_model().objects.create_user("demo", password="demo-pass")
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        response = self.client.get("/api/session/")
        self.assertEqual(response.status_code, 200, "Root URLConf must include session routes")

    def login(self) -> HttpResponse:
        """Login."""
        response = self.client.post(
            "/api/session/",
            data='{"password":"demo-pass"}',
            content_type="application/json",
            **csrf_headers(self.client),
        )
        self.assertEqual(response.status_code, 200)

    def graphql(self, query: str, variables: object = None) -> HttpResponse:
        """Graphql."""
        response = self.client.post(
            "/api/graphql/",
            data=json.dumps({"query": query, "variables": variables or {}}),
            content_type="application/json",
            **csrf_headers(self.client),
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_anonymous_domain_queries_and_file_requests_require_session(self) -> None:
        """Verify anonymous domain queries and file requests require session."""
        result = self.graphql("{ projects { id } }")
        self.assertEqual(result["errors"][0]["extensions"]["code"], "AUTH_REQUIRED")
        response = self.client.post(
            "/api/uploads/", {"file": SimpleUploadedFile("track.wav", wav_bytes())}
        )
        self.assertEqual(response.status_code, 401, "Upload auth must run before CSRF body parsing")

    def test_login_upload_project_brief_reload_and_logout(self) -> None:
        """Verify login upload project brief reload and logout."""
        self.login()
        self.assertEqual(self.graphql("{ projects { id } }")["data"]["projects"], [])
        uploaded = self.client.post(
            "/api/uploads/",
            {"file": SimpleUploadedFile("My track.wav", wav_bytes())},
            **csrf_headers(self.client),
        )
        self.assertEqual(uploaded.status_code, 200)
        upload_id = uploaded.json()["uploadId"]
        result = self.graphql(
            "mutation($input:CreateProjectInput!){createProject(input:$input){"
            "id uploadId filename brief{id} budget{remainingMinor}}}",
            {"input": {"title": "Track", "artist": "Artist", "tags": [], "uploadId": upload_id}},
        )
        self.assertNotIn("errors", result)
        project = result["data"]["createProject"]
        self.assertEqual(project["uploadId"], upload_id)
        self.assertEqual(project["filename"], "My track.wav")
        self.assertIsNone(project["brief"])
        self.assertIsNone(project["budget"])
        saved = self.graphql(
            "mutation($id:ID!,$input:BriefInput!){saveBrief(projectId:$id,input:$input){"
            "id version targetCountries}}",
            {"id": project["id"], "input": brief_data()},
        )
        self.assertNotIn("errors", saved)
        self.assertEqual(saved["data"]["saveBrief"]["version"], 1)
        reloaded = self.graphql(
            "query($id:ID!){project(id:$id){id title brief{version genre} briefs{id version} "
            "budget{currency reserveMinor remainingMinor}}}",
            {"id": project["id"]},
        )
        self.assertNotIn("errors", reloaded)
        self.assertEqual(reloaded["data"]["project"]["brief"]["genre"], "indie-pop")
        self.assertEqual(reloaded["data"]["project"]["budget"]["remainingMinor"], 9000)
        response = self.client.get(f"/api/uploads/{upload_id}/audio/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), wav_bytes())
        response = self.client.delete("/api/session/", **csrf_headers(self.client))
        self.assertEqual(response.json(), {"authenticated": False, "username": None})
        self.assertEqual(Project.objects.count(), 1)
