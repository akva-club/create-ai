import tempfile
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError
from django.http import HttpResponse
from django.test import Client, TestCase, override_settings

from backend.core.common.types import Identifier
from backend.core.errors import DomainError
from backend.core.tests.helpers import csrf_client, csrf_headers, wav_bytes
from backend.core.uploads.models import Upload
from backend.core.uploads.services import MAX_UPLOAD_BYTES, AudioStorage, original_filename


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class UploadTests(TestCase):
    def setUp(self) -> None:
        """Create isolated fixtures for this test case."""
        self.directory = tempfile.TemporaryDirectory()
        self.storage = AudioStorage(Path(self.directory.name))
        self.addCleanup(self.directory.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.directory.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.user = get_user_model().objects.create_user("owner", password="owner-pass")
        self.other = get_user_model().objects.create_user("other", password="other-pass")
        self.client = csrf_client(self.user)

    def upload(
        self,
        content: bytes | None = None,
        filename: str = "My track.wav",
        content_type: str = "application/octet-stream",
    ) -> HttpResponse:
        """Upload."""
        return self.client.post(
            "/api/uploads/",
            {
                "file": SimpleUploadedFile(
                    filename, wav_bytes() if content is None else content, content_type=content_type
                )
            },
            **csrf_headers(self.client),
        )

    def audio(self, upload_id: Identifier, client: Client | None = None) -> HttpResponse:
        """Audio."""
        return (client or self.client).get(f"/api/uploads/{upload_id}/audio/")

    def test_real_wav_original_metadata_safe_uuid_path_and_persistence(self) -> None:
        """Verify real wav original metadata safe uuid path and persistence."""
        response = self.upload()
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["filename"], "My track.wav")
        self.assertAlmostEqual(payload["duration"], 0.1)
        self.assertEqual(payload["tags"], {})
        record = Upload.objects.get(pk=payload["uploadId"])
        self.assertEqual(record.owner, self.user)
        self.assertEqual(record.file_path, f"tracks/{record.id}.wav")
        self.assertNotIn("My track", record.file_path)
        restored = csrf_client(self.user)
        audio = self.audio(record.id, restored)
        self.assertEqual(audio.status_code, 200)
        self.assertEqual(audio["Content-Type"], "audio/wav")
        self.assertEqual(audio["Cache-Control"], "private,no-store")
        self.assertEqual(b"".join(audio.streaming_content), wav_bytes())

    def test_real_mp3_is_detected_from_bytes_and_tags_are_read(self) -> None:
        """Verify real mp3 is detected from bytes and tags are read."""
        content = (Path(__file__).parent / "fixtures/silence.mp3").read_bytes()
        response = self.upload(content, filename="track.wav", content_type="text/plain")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(response.json()["duration"], 0)
        self.assertEqual(
            response.json()["tags"],
            {
                "title": "Audio fixture",
                "artist": "AKVA tests",
                "genre": "Test",
            },
        )
        record = Upload.objects.get(pk=response.json()["uploadId"])
        self.assertTrue(record.file_path.endswith(".mp3"))
        audio = self.audio(record.id)
        self.assertEqual(audio["Content-Type"], "audio/mpeg")
        self.assertEqual(b"".join(audio.streaming_content), content)

    def test_invalid_empty_and_truncated_audio_are_rejected_without_files(self) -> None:
        """Verify invalid empty and truncated audio are rejected without files."""
        for content in [b"", b"not audio", b"ID3" + b"\0" * 100, wav_bytes()[:50], wav_bytes(0)]:
            with self.subTest(content_size=len(content)):
                response = self.upload(content, filename="fake.mp3", content_type="audio/mpeg")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "VALIDATION_ERROR")
        self.assertEqual(Upload.objects.count(), 0)
        self.assertEqual(list(Path(self.directory.name).rglob("*.*")), [])

    def test_exact_20_mib_is_accepted_and_larger_http_file_is_rejected(self) -> None:
        """Verify exact 20 mib is accepted and larger http file is rejected."""
        content = wav_bytes(MAX_UPLOAD_BYTES - 44, sample_width=1)
        self.assertEqual(len(content), MAX_UPLOAD_BYTES)
        record = self.storage.store(self.user, SimpleUploadedFile("boundary.wav", content))
        self.assertEqual(
            (Path(self.directory.name) / record.file_path).stat().st_size, MAX_UPLOAD_BYTES
        )
        response = self.upload(content + b"x")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "VALIDATION_ERROR")
        self.assertEqual(Upload.objects.count(), 1)

    def test_actual_size_is_counted_even_if_declared_size_lies(self) -> None:
        """Verify actual size is counted even if declared size lies."""

        class ForgedUpload:
            name, size = "forged.wav", 1

            def chunks(self, chunk_size: int) -> Iterator[bytes]:
                """Yield more bytes than declared to exercise the actual upload limit."""
                for _ in range(MAX_UPLOAD_BYTES // chunk_size + 1):
                    yield b"\0" * chunk_size

        with self.assertRaises(DomainError) as error:
            self.storage.store(self.user, ForgedUpload())
        self.assertEqual(error.exception.code, "VALIDATION_ERROR")
        self.assertEqual(Upload.objects.count(), 0)
        self.assertEqual(list(Path(self.directory.name).rglob("*.*")), [])

    def test_anonymous_requests_are_401_before_file_processing(self) -> None:
        """Verify anonymous requests are 401 before file processing."""
        anonymous = csrf_client()
        response = anonymous.post(
            "/api/uploads/", {"file": SimpleUploadedFile("x.wav", wav_bytes())}
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "AUTH_REQUIRED")
        self.assertEqual(anonymous.get(f"/api/uploads/{uuid4()}/audio/").status_code, 401)
        self.assertEqual(Upload.objects.count(), 0)
        self.assertEqual(list(Path(self.directory.name).rglob("*")), [])

    def test_authenticated_upload_requires_csrf_and_rejects_bad_origin(self) -> None:
        """Verify authenticated upload requires csrf and rejects bad origin."""
        response = self.client.post(
            "/api/uploads/", {"file": SimpleUploadedFile("x.wav", wav_bytes())}
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CSRF_FAILED")
        response = self.client.post(
            "/api/uploads/",
            {"file": SimpleUploadedFile("x.wav", wav_bytes())},
            **csrf_headers(self.client),
            HTTP_ORIGIN="https://untrusted.example",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Upload.objects.count(), 0)

    def test_foreign_and_missing_resources_are_identical_and_bad_uuid_is_400(self) -> None:
        """Verify foreign and missing resources are identical and bad uuid is 400."""
        record = self.storage.store(self.user, SimpleUploadedFile("track.wav", wav_bytes()))
        other_client = csrf_client(self.other)
        foreign = self.audio(record.id, other_client)
        missing = self.audio(uuid4(), other_client)
        self.assertEqual(foreign.status_code, 404)
        self.assertEqual(
            (foreign.status_code, foreign.json()), (missing.status_code, missing.json())
        )
        bad = self.audio("not-a-uuid")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["code"], "VALIDATION_ERROR")

    def test_missing_file_and_path_traversal_are_404(self) -> None:
        """Verify missing file and path traversal are 404."""
        record = self.storage.store(self.user, SimpleUploadedFile("track.wav", wav_bytes()))
        actual = Path(self.directory.name) / record.file_path
        actual.unlink()
        self.assertEqual(self.audio(record.id).status_code, 404)
        record.file_path = "../secret.wav"
        record.save(update_fields=["file_path"])
        self.assertEqual(self.audio(record.id).status_code, 404)

    def test_symlink_cannot_escape_storage(self) -> None:
        """Verify symlink cannot escape storage."""
        record = self.storage.store(self.user, SimpleUploadedFile("track.wav", wav_bytes()))
        actual = Path(self.directory.name) / record.file_path
        actual.unlink()
        with tempfile.TemporaryDirectory() as external:
            secret = Path(external) / "secret.wav"
            secret.write_bytes(wav_bytes())
            actual.symlink_to(secret)
            self.assertEqual(self.audio(record.id).status_code, 404)

    def test_db_failure_removes_file_and_http_error_does_not_expose_exception(self) -> None:
        """Verify db failure removes file and http error does not expose exception."""
        with patch(
            "backend.core.uploads.services.Upload.objects.create",
            side_effect=DatabaseError("private db detail"),
        ):
            with self.assertLogs("backend.core.uploads.views", level="ERROR"):
                response = self.upload()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private db detail", response.content.decode())
        self.assertEqual(list(Path(self.directory.name).rglob("*.*")), [])

    def test_exactly_one_multipart_file_and_methods(self) -> None:
        """Verify exactly one multipart file and methods."""
        for fields in [
            {},
            {"other": SimpleUploadedFile("x.wav", wav_bytes())},
            {
                "file": [
                    SimpleUploadedFile("a.wav", wav_bytes()),
                    SimpleUploadedFile("b.wav", wav_bytes()),
                ]
            },
        ]:
            response = self.client.post("/api/uploads/", fields, **csrf_headers(self.client))
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/api/uploads/").status_code, 405)
        response = self.client.post(
            "/api/uploads/", data="{}", content_type="application/json", **csrf_headers(self.client)
        )
        self.assertEqual(response.status_code, 400)

    def test_filename_sanitization_keeps_display_name_separate_from_storage(self) -> None:
        """Verify filename sanitization keeps display name separate from storage."""
        self.assertEqual(original_filename("C:\\tracks\\My track.wav"), "My track.wav")
        self.assertEqual(original_filename("../../safe\r\n.wav"), "safe.wav")
