from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import UUID, uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from backend.core.briefs import services as briefs
from backend.core.briefs.contracts import BriefData
from backend.core.briefs.models import BriefRevision
from backend.core.common import operations
from backend.core.common.models import OperationLock
from backend.core.creators import budget as creator_budget
from backend.core.creators.models import Creator, ShortlistItem
from backend.core.errors import DomainError
from backend.core.integrations.models import ApiCall
from backend.core.projects import services as projects
from backend.core.projects.contracts import ProjectData
from backend.core.projects.models import Project
from backend.core.uploads.models import Upload


def project_data(**extra: object) -> ProjectData:
    """Project data."""
    return {
        "title": "My track",
        "artist": "Artist",
        "tags": [],
        "sourceUrl": "https://example.com/track",
        "uploadId": None,
        **extra,
    }


def brief_data(**extra: object) -> BriefData:
    """Brief data."""
    return {
        "freeText": "Confirmed request",
        "genre": "indie-pop",
        "keywords": ["music"],
        "languages": ["uk"],
        "targetCountries": ["UA"],
        "targetRegion": "Kyiv",
        "budgetMinor": 10000,
        "reserveBps": 1000,
        "startDate": "2026-12-12",
        **extra,
    }


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SharedDomainTests(TestCase):
    def setUp(self) -> None:
        """Create isolated fixtures for this test case."""
        self.user = get_user_model().objects.create_user("owner")
        self.other = get_user_model().objects.create_user("other")
        self.project = projects.create_project(self.user, project_data())

    def test_owner_auth_uuid_and_foreign_missing_equivalence(self) -> None:
        """Verify owner auth uuid and foreign missing equivalence."""
        self.assertEqual(projects.owned(self.user, str(self.project.id)), self.project)
        for user, identifier, code in [
            (AnonymousUser(), self.project.id, "AUTH_REQUIRED"),
            (self.user, "invalid", "VALIDATION_ERROR"),
            (self.other, self.project.id, "VALIDATION_ERROR"),
            (self.other, uuid4(), "VALIDATION_ERROR"),
        ]:
            with (
                self.subTest(user=user, identifier=identifier),
                self.assertRaises(DomainError) as error,
            ):
                projects.owned(user, identifier)
            self.assertEqual(error.exception.code, code)
        messages = []
        for identifier in [self.project.id, uuid4()]:
            with self.assertRaises(DomainError) as error:
                projects.owned(self.other, identifier)
            messages.append(error.exception.message)
        self.assertEqual(messages[0], messages[1])

    def test_create_project_requires_one_valid_source_and_bounded_fields(self) -> None:
        """Verify create project requires one valid source and bounded fields."""
        for data in [
            project_data(sourceUrl=None),
            project_data(uploadId=str(uuid4())),
            project_data(sourceUrl="file:///etc/passwd"),
            project_data(sourceUrl=""),
            project_data(title=" "),
            project_data(artist="x" * 201),
            project_data(tags=[str(index) for index in range(16)]),
        ]:
            with self.subTest(data=data), self.assertRaises(DomainError):
                projects.create_project(self.user, data)
        self.assertEqual(Project.objects.count(), 1)

    def test_upload_binding_is_once_and_owner_only(self) -> None:
        """Verify upload binding is once and owner only."""
        upload = Upload.objects.create(
            owner=self.user, file_path="tracks/local.wav", filename="local.wav", duration=1
        )
        for user in [self.other]:
            with self.assertRaises(DomainError):
                projects.create_project(user, project_data(sourceUrl=None, uploadId=str(upload.id)))
        project = projects.create_project(
            self.user, project_data(sourceUrl=None, uploadId=str(upload.id))
        )
        self.assertEqual(project.upload_id, upload.id)
        self.assertIsNone(project.source_url)
        with self.assertRaises(DomainError):
            projects.create_project(
                self.user, project_data(sourceUrl=None, uploadId=str(upload.id))
            )

    def test_genre_and_at_least_one_confirmed_value_are_required(self) -> None:
        """Verify genre and at least one confirmed value are required."""
        for changes in [
            {"genre": ""},
            {"keywords": [], "languages": [], "targetCountries": []},
        ]:
            with self.subTest(changes=changes), self.assertRaises(DomainError):
                briefs.save_brief(
                    self.user,
                    self.project.id,
                    brief_data(**changes),
                )
        self.assertEqual(BriefRevision.objects.count(), 0)

    def test_each_confirmed_list_can_supply_the_single_required_value(self) -> None:
        """Verify each confirmed list can supply the single required value."""
        for field, value in [
            ("keywords", ["music"]),
            ("languages", ["uk"]),
            ("targetCountries", ["UA"]),
        ]:
            with self.subTest(field=field):
                data = brief_data(keywords=[], languages=[], targetCountries=[])
                data[field] = value
                brief = briefs.save_brief(self.user, self.project.id, data)
                self.assertEqual(brief.data[field], value)

    def test_versions_preserve_old_revision_and_all_confirmed_values(self) -> None:
        """Verify versions preserve old revision and all confirmed values."""
        data = brief_data(keywords=[" music ", "music", "hook"], freeText=" Original text ")
        first = briefs.save_brief(self.user, self.project.id, data)
        second = briefs.save_brief(self.user, self.project.id, brief_data(genre="pop"))
        self.assertEqual([second.version, first.version], [2, 1])
        first.refresh_from_db()
        self.assertEqual(first.data["genre"], "indie-pop")
        self.assertEqual(first.data["freeText"], " Original text ")
        self.assertEqual(first.data["keywords"], ["music", "hook"])
        self.assertEqual(list(self.project.briefs.values_list("version", flat=True)), [2, 1])

    def test_iso_dates_countries_keywords_and_money_limits(self) -> None:
        """Verify iso dates countries keywords and money limits."""
        for values in [
            {"targetCountries": ["ZZ"]},
            {"targetCountries": ["uk"]},
            {"startDate": "20261212"},
            {"startDate": "2026-02-30"},
            {"budgetMinor": -1},
            {"budgetMinor": 100_000_001},
            {"budgetMinor": True},
            {"reserveBps": 10001},
            {"keywords": [str(i) for i in range(21)]},
        ]:
            with self.subTest(values=values), self.assertRaises(DomainError):
                briefs.save_brief(self.user, self.project.id, brief_data(**values))

    def test_budget_change_cannot_bypass_known_costs_and_ceil_reserve(self) -> None:
        """Verify budget change cannot bypass known costs and ceil reserve."""
        first = briefs.save_brief(self.user, self.project.id, brief_data())
        creator = Creator.objects.create(
            provider_id="9007199254740993", handle="artist", profile_url="https://example.com/a"
        )
        ShortlistItem.objects.create(project=self.project, creator=creator, rate_minor=1)
        with self.assertRaises(DomainError):
            briefs.save_brief(self.user, self.project.id, brief_data(budgetMinor=1, reserveBps=1))
        self.assertEqual(self.project.briefs.count(), 1)
        self.assertEqual(self.project.briefs.first().id, first.id)
        valid = briefs.save_brief(
            self.user, self.project.id, brief_data(budgetMinor=2, reserveBps=1)
        )
        budget = creator_budget.budget_for(valid, [1, None, 0])
        self.assertEqual(budget["reserveMinor"], 1)
        self.assertEqual(budget["unknownRates"], 1)
        self.assertEqual(budget["remainingMinor"], 0)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ConcurrentEditsAndLocksTests(TransactionTestCase):
    def setUp(self) -> None:
        """Create isolated fixtures for this test case."""
        self.user = get_user_model().objects.create_user("owner")
        self.project = projects.create_project(self.user, project_data())

    def test_concurrent_briefs_get_unique_sequential_versions(self) -> None:
        """Verify concurrent briefs get unique sequential versions."""
        barrier = Barrier(2)

        def save() -> int:
            """Save a brief concurrently and return its committed revision number."""
            close_old_connections()
            try:
                user = get_user_model().objects.get(pk=self.user.id)
                barrier.wait(timeout=10)
                return briefs.save_brief(user, self.project.id, brief_data()).version
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(save) for _ in range(2)]
            versions = [future.result(timeout=20) for future in futures]
        self.assertEqual(sorted(versions), [1, 2])
        self.assertEqual(self.project.briefs.count(), 2)

    def test_concurrent_upload_binding_creates_exactly_one_project(self) -> None:
        """Verify concurrent upload binding creates exactly one project."""
        upload = Upload.objects.create(
            owner=self.user, file_path="tracks/one.wav", filename="one.wav", duration=1
        )
        barrier = Barrier(2)

        def create() -> str:
            """Compete for one upload binding and return the committed outcome."""
            close_old_connections()
            try:
                user = get_user_model().objects.get(pk=self.user.id)
                barrier.wait(timeout=10)
                try:
                    projects.create_project(
                        user, project_data(sourceUrl=None, uploadId=str(upload.id))
                    )
                    return "created"
                except DomainError as error:
                    return error.code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create) for _ in range(2)]
            results = [future.result(timeout=20) for future in futures]
        self.assertEqual(sorted(results), ["VALIDATION_ERROR", "created"])
        self.assertEqual(Project.objects.filter(upload=upload).count(), 1)

    def test_operation_rejects_duplicate_and_yields_uuid_without_open_transaction(self) -> None:
        """Verify operation rejects duplicate and yields uuid without open transaction."""
        with operations.operation(self.project) as operation_id:
            self.assertIsInstance(operation_id, UUID)
            self.assertFalse(connection.in_atomic_block)
            self.assertTrue(OperationLock.objects.filter(operation_id=operation_id).exists())
            with self.assertRaises(DomainError) as error:
                with operations.operation(self.project):
                    self.fail("Duplicate operation must not execute")
            self.assertEqual(error.exception.code, "OPERATION_IN_PROGRESS")
            call = ApiCall.objects.create(
                project=self.project, endpoint="fixture", estimated=1, operation_id=operation_id
            )
            self.assertEqual(call.operation_id, operation_id)
        self.assertEqual(OperationLock.objects.count(), 0)

    def test_lock_releases_on_exception_and_never_steals_or_deletes_other_operation(self) -> None:
        """Verify lock releases on exception and never steals or deletes other operation."""
        with self.assertRaises(RuntimeError), operations.operation(self.project):
            raise RuntimeError("fixture failure")
        self.assertEqual(OperationLock.objects.count(), 0)
        orphan = OperationLock.objects.create(key=f"project:{self.project.id}")
        OperationLock.objects.filter(pk=orphan.key).update(
            created_at=timezone.now() - timedelta(days=1)
        )
        with self.assertRaises(DomainError):
            with operations.operation(self.project):
                self.fail("No automatic orphan lock stealing")
        orphan.delete()
        replacement_id = uuid4()
        with operations.operation(self.project):
            OperationLock.objects.filter(key=f"project:{self.project.id}").update(
                operation_id=replacement_id
            )
        self.assertTrue(OperationLock.objects.filter(operation_id=replacement_id).exists())
