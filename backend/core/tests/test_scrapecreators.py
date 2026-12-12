"""ScrapeCreators requests, transport, key rotation, parsing, provenance and quota."""

import io
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import Message
from http.client import RemoteDisconnected
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request

from django.test import SimpleTestCase
from pydantic import JsonValue

from backend.core.common.types import JsonObject
from backend.core.errors import DomainError
from backend.core.integrations.scrapecreators.client import (
    ApiKey,
    KeyPool,
    ProviderCallError,
    ScrapeCreatorsClient,
    non_negative_int,
)
from backend.core.integrations.scrapecreators.parsing import FieldParser, ResponseParser
from backend.core.integrations.scrapecreators.provenance import Provenance
from backend.core.integrations.scrapecreators.quota import (
    LedgerRow,
    LedgerStatus,
    QuotaCalculator,
    QuotaStatus,
)
from backend.core.integrations.scrapecreators.requests import Endpoints, ProviderRequest

FIXTURES = Path(__file__).parent / "fixtures" / "scrapecreators"
SECRET = "test-secret-key-never-printed"
KEY_A, KEY_B, KEY_C = "key-a-secret", "key-b-secret", "key-c-secret"
ID_A, ID_B, ID_C = (ApiKey(k).key_id for k in (KEY_A, KEY_B, KEY_C))
OK_BODY: JsonObject = {"success": True, "credits_charged": 1, "credits_remaining": 50, "users": []}


def fixture(name: str) -> JsonObject:
    """Load a synthetic vendor payload."""
    return json.loads((FIXTURES / f"{name}.json").read_text())


class FakeClock:
    """Monotonic clock advancing a fixed step per reading."""

    def __init__(self, step: float = 0.25) -> None:
        """Start at an arbitrary instant."""
        self.now = 100.0
        self.step = step

    def __call__(self) -> float:
        """Advance and return the time."""
        self.now += self.step
        return self.now


class FakeResponse:
    """In-memory HTTP response with the subset of the interface the client reads."""

    def __init__(self, status: int, body: bytes) -> None:
        """Hold a status and a raw body."""
        self.status = status
        self.body = body

    def __enter__(self) -> "FakeResponse":
        """Enter the response context."""
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Leave the response context."""

    def read(self, limit: int = -1) -> bytes:
        """Return up to ``limit`` bytes of the body."""
        return self.body if limit < 0 else self.body[:limit]


def reply(status: int, body: JsonValue | bytes) -> FakeResponse:
    """Return a response, or raise HTTPError like urllib does for 4xx/5xx."""
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    if status >= 400:
        raise HTTPError("https://api.test/", status, "error", Message(), io.BytesIO(raw))
    return FakeResponse(status, raw)


type Handler = Callable[[Request], FakeResponse]


class StubOpener:
    """Replace only the network: route each request to a handler."""

    def __init__(self, handler: Handler) -> None:
        """Bind the handler and record requests."""
        self.handler = handler
        self.requests: list[Request] = []

    def open(self, request: Request, timeout: float) -> FakeResponse:
        """Record the request and answer it."""
        self.requests.append(request)
        return self.handler(request)


def make_client(handler: Handler, keys: tuple[str, ...] = (SECRET,)) -> ScrapeCreatorsClient:
    """Build a client whose HTTP opener is replaced by ``handler``."""
    client = ScrapeCreatorsClient(KeyPool(keys), clock=FakeClock())
    client.opener = StubOpener(handler)
    return client


def raising(error: Exception) -> Handler:
    """Return a handler that raises ``error``."""

    def handler(request: Request) -> FakeResponse:
        """Raise the configured transport error."""
        raise error

    return handler


class ProviderRequestTests(SimpleTestCase):
    def test_documented_params(self) -> None:
        """Send the documented params and never request the vendor cache."""
        self.assertEqual(
            ProviderRequest.users_search("  indie   pop ").params, {"query": "indie pop"}
        )
        self.assertEqual(
            ProviderRequest.profile_videos("@fixture.creator1").params,
            {"handle": "fixture.creator1", "sort_by": "latest", "include_pinned": "false"},
        )
        self.assertEqual(
            ProviderRequest.references("pop").params,
            {"query": "pop", "date_posted": "this-week", "sort_by": "relevance"},
        )
        research = ProviderRequest.research("pop", 30)
        self.assertEqual(research.params["date_posted"], "this-month")
        self.assertEqual(research.params["sort_by"], "most-liked")
        self.assertEqual(ProviderRequest.credit_balance().params, {})
        for factory in (ProviderRequest.profile, ProviderRequest.audience):
            self.assertNotIn("cache_max_age", factory("handle").params)

    def test_validation(self) -> None:
        """Reject invalid queries, handles and windows with VALIDATION_ERROR."""
        calls: list[Callable[[], ProviderRequest]] = [
            lambda: ProviderRequest.users_search("   "),
            lambda: ProviderRequest.users_search("x" * 201),
            lambda: ProviderRequest.users_search(None),
            lambda: ProviderRequest.research("x" * 181, 7),
            lambda: ProviderRequest.research("pop", 14),
            lambda: ProviderRequest.research("pop", True),
            lambda: ProviderRequest.profile("bad handle"),
            lambda: ProviderRequest.profile("../etc"),
            lambda: ProviderRequest.profile(None),
        ]
        for call in calls:
            with self.assertRaises(DomainError) as raised:
                call()
            self.assertEqual(raised.exception.code, "VALIDATION_ERROR")

    def test_cache_key(self) -> None:
        """Normalize params and separate projects and endpoints."""
        a = ProviderRequest.users_search("Indie  POP").cache_key("project-1")
        b = ProviderRequest.users_search("indie pop").cache_key("project-1")
        c = ProviderRequest.users_search("indie pop").cache_key("project-2")
        d = ProviderRequest.references("indie pop").cache_key("project-1")
        self.assertEqual(a, b)
        self.assertNotEqual(b, c)
        self.assertNotEqual(b, d)

    def test_source_urls(self) -> None:
        """Point provenance at the public TikTok page."""
        self.assertEqual(
            ProviderRequest.users_search("indie pop").source_url(),
            "https://www.tiktok.com/search/user?q=indie%20pop",
        )
        self.assertEqual(
            ProviderRequest.audience("a.b_c").source_url(), "https://www.tiktok.com/@a.b_c"
        )


class TransportTests(SimpleTestCase):
    def assert_call_error(
        self, handler: Handler, code: str, outcome: str, charged: int | None
    ) -> ProviderCallError:
        """Assert the classification of a failed call and that the key stays secret."""
        with self.assertRaises(ProviderCallError) as raised:
            make_client(handler).get(ProviderRequest.profile("x"))
        error = raised.exception
        self.assertEqual(
            (error.code, error.outcome, error.credits_charged), (code, outcome, charged)
        )
        self.assertNotIn(SECRET, str(error))
        return error

    def test_success(self) -> None:
        """Send the key as a header and report credits and latency."""
        client = make_client(lambda request: reply(200, fixture("users_search")))
        response = client.get(ProviderRequest.users_search("indie pop"))
        request = client.opener.requests[0]
        self.assertEqual(request.get_header("X-api-key"), SECRET)
        self.assertEqual(
            request.full_url,
            "https://api.scrapecreators.com/v1/tiktok/search/users?query=indie+pop",
        )
        self.assertEqual((response.credits_charged, response.credits_remaining), (1, 98))
        self.assertEqual((response.latency_ms, response.key_id), (250, ApiKey(SECRET).key_id))

    def test_configuration(self) -> None:
        """Reject missing keys and invalid endpoints without network I/O."""
        with self.assertRaises(DomainError) as raised:
            KeyPool(["  "])
        self.assertEqual(raised.exception.code, "PROVIDER_NOT_CONFIGURED")
        for base_url in ("ftp://api.test", "https://", "https://api.test/?x=1"):
            with self.assertRaises(DomainError) as raised:
                ScrapeCreatorsClient(KeyPool([SECRET]), base_url=base_url)
            self.assertEqual(raised.exception.code, "CONFIGURATION_ERROR")

    def test_http_status_mapping(self) -> None:
        """Map vendor HTTP errors to domain codes; errors are never charged."""
        cases = {
            400: "SCHEMA_CHANGED",
            401: "PROVIDER_NOT_CONFIGURED",
            402: "QUOTA_EXCEEDED",
            403: "PROVIDER_NOT_CONFIGURED",
            404: "UPSTREAM_UNAVAILABLE",
            429: "RATE_LIMITED",
            500: "UPSTREAM_UNAVAILABLE",
            503: "UPSTREAM_UNAVAILABLE",
        }
        for status, code in cases.items():
            with self.subTest(status=status):
                error = self.assert_call_error(
                    lambda request, status=status: reply(status, b"<html>"), code, "ERROR", 0
                )
                self.assertEqual(error.http_status, status)

    def test_error_body_credits(self) -> None:
        """Keep credits reported in an error body."""
        error = self.assert_call_error(
            lambda request: reply(401, fixture("error_401")), "PROVIDER_NOT_CONFIGURED", "ERROR", 0
        )
        self.assertEqual(error.credits_remaining, 100)

    def test_invalid_success_responses(self) -> None:
        """Treat a 200 without a valid envelope as an error; unknown charge means UNKNOWN."""
        cases: list[tuple[JsonValue | bytes, str, str, int | None]] = [
            ({"success": False, "credits_charged": 1}, "UPSTREAM_UNAVAILABLE", "ERROR", 1),
            ({"success": False}, "UPSTREAM_UNAVAILABLE", "UNKNOWN", None),
            ([1, 2], "UPSTREAM_UNAVAILABLE", "UNKNOWN", None),
            ({}, "SCHEMA_CHANGED", "UNKNOWN", None),
            ({"user": {}, "credits_charged": 1}, "SCHEMA_CHANGED", "ERROR", 1),
            ({"success": "true"}, "UPSTREAM_UNAVAILABLE", "UNKNOWN", None),
            (b"<html>gateway</html>", "UPSTREAM_UNAVAILABLE", "UNKNOWN", None),
        ]
        for body, code, outcome, charged in cases:
            with self.subTest(body=body):
                self.assert_call_error(
                    lambda request, body=body: reply(200, body), code, outcome, charged
                )
        self.assert_call_error(
            lambda request: reply(204, b""), "UPSTREAM_UNAVAILABLE", "UNKNOWN", None
        )

    def test_oversized_body_is_not_parsed(self) -> None:
        """Refuse to decode a body above the size limit."""
        client = make_client(lambda request: reply(200, OK_BODY))
        client.MAX_RESPONSE_BYTES = 10
        with self.assertRaises(ProviderCallError) as raised:
            client.get(ProviderRequest.profile("x"))
        self.assertEqual(raised.exception.outcome, "UNKNOWN")

    def test_network_failures(self) -> None:
        """Failures before sending cost nothing; failures after sending have unknown cost."""
        self.assert_call_error(
            raising(URLError(ConnectionRefusedError())), "UPSTREAM_UNAVAILABLE", "ERROR", 0
        )
        self.assert_call_error(raising(URLError(TimeoutError())), "UPSTREAM_TIMEOUT", "ERROR", 0)
        self.assert_call_error(raising(TimeoutError()), "UPSTREAM_TIMEOUT", "UNKNOWN", None)
        self.assert_call_error(
            raising(RemoteDisconnected()), "UPSTREAM_UNAVAILABLE", "UNKNOWN", None
        )
        self.assert_call_error(
            raising(ConnectionResetError()), "UPSTREAM_UNAVAILABLE", "UNKNOWN", None
        )

    def test_invalid_credit_fields(self) -> None:
        """Ignore credit fields that are not non-negative integers."""
        body = {"success": True, "credits_charged": "1", "credits_remaining": -5, "users": []}
        response = make_client(lambda request: reply(200, body)).get(
            ProviderRequest.users_search("x")
        )
        self.assertIsNone(response.credits_charged)
        self.assertIsNone(response.credits_remaining)
        self.assertIsNone(non_negative_int(True))


def keyed(statuses: dict[str, tuple[int, JsonValue]], log: list[str]) -> Handler:
    """Answer per API key: ``statuses[key] -> (status, body)``."""

    def handler(request: Request) -> FakeResponse:
        """Log the key used and answer with its configured response."""
        key = str(request.get_header("X-api-key"))
        log.append(key)
        return reply(*statuses[key])

    return handler


class KeyPoolTests(SimpleTestCase):
    def test_keys_and_ids(self) -> None:
        """Keep unique keys in order and never expose a secret in repr."""
        pool = KeyPool([f" {KEY_A}", KEY_B, KEY_C, KEY_A, ""])
        self.assertEqual(pool.key_ids, (ID_A, ID_B, ID_C))
        self.assertEqual(len(ID_A), 12)
        self.assertNotIn(KEY_A, repr(pool.key(ID_A)))
        with self.assertRaises(ValueError):
            pool.key("missing")

    def test_retire_and_exhausted_code(self) -> None:
        """Skip retired keys and report why the pool is empty."""
        pool = KeyPool([KEY_A, KEY_B])
        pool.retire(ID_A, "PROVIDER_NOT_CONFIGURED")
        active = pool.active()
        self.assertEqual(active.key_id if active else None, ID_B)
        pool.retire(ID_B)
        self.assertIsNone(pool.active())
        self.assertEqual(pool.exhausted_code(), "QUOTA_EXCEEDED")
        rejected = KeyPool([KEY_A])
        rejected.retire(ID_A, "PROVIDER_NOT_CONFIGURED")
        self.assertEqual(rejected.exhausted_code(), "PROVIDER_NOT_CONFIGURED")


class KeyRotationTests(SimpleTestCase):
    def rotating_client(
        self,
        statuses: dict[str, tuple[int, JsonValue]],
        log: list[str],
        keys: tuple[str, ...] = (KEY_A, KEY_B, KEY_C),
    ) -> ScrapeCreatorsClient:
        """Build a client whose responses depend on the key used."""
        return make_client(keyed(statuses, log), keys)

    def test_rotates_on_exhausted_key_and_stays_rotated(self) -> None:
        """Move to the next key after 402 and keep using it."""
        log: list[str] = []
        statuses = {KEY_A: (402, {"message": "no credits"}), KEY_B: (200, OK_BODY)}
        client = self.rotating_client(statuses, log, (KEY_A, KEY_B))
        response = client.get(ProviderRequest.users_search("pop"))
        self.assertEqual((response.key_id, response.skipped_keys), (ID_B, (ID_A,)))
        self.assertEqual(client.get(ProviderRequest.users_search("rock")).skipped_keys, ())
        self.assertEqual(log, [KEY_A, KEY_B, KEY_B])
        self.assertEqual(client.keys.retired(), {ID_A: "QUOTA_EXCEEDED"})

    def test_rotates_on_rejected_keys(self) -> None:
        """Move past keys rejected with 401 or 403."""
        statuses: dict[str, tuple[int, JsonValue]] = {
            KEY_A: (401, {}),
            KEY_B: (403, {}),
            KEY_C: (200, OK_BODY),
        }
        response = self.rotating_client(statuses, []).get(ProviderRequest.profile("x"))
        self.assertEqual((response.key_id, response.skipped_keys), (ID_C, (ID_A, ID_B)))

    def test_zero_remaining_retires_without_extra_call(self) -> None:
        """Retire a key that reports zero credits left without probing it again."""
        log: list[str] = []
        spent = {**OK_BODY, "credits_remaining": 0}
        client = self.rotating_client(
            {KEY_A: (200, spent), KEY_B: (200, OK_BODY)}, log, (KEY_A, KEY_B)
        )
        self.assertEqual(client.get(ProviderRequest.profile("x")).key_id, ID_A)
        self.assertEqual(client.get(ProviderRequest.profile("x")).key_id, ID_B)
        self.assertEqual(log, [KEY_A, KEY_B])

    def test_all_keys_exhausted(self) -> None:
        """Raise the last key error as QUOTA_EXCEEDED and stop calling the vendor."""
        log: list[str] = []
        client = self.rotating_client({KEY_A: (402, {}), KEY_B: (402, {})}, log, (KEY_A, KEY_B))
        with self.assertRaises(ProviderCallError) as raised:
            client.get(ProviderRequest.profile("x"))
        error = raised.exception
        self.assertEqual(
            (error.code, error.outcome, error.credits_charged), ("QUOTA_EXCEEDED", "ERROR", 0)
        )
        self.assertEqual(
            (error.key_id, error.skipped_keys, error.http_status), (ID_B, (ID_A,), 402)
        )
        with self.assertRaises(ProviderCallError):
            client.get(ProviderRequest.profile("x"))
        self.assertEqual(log, [KEY_A, KEY_B])

    def test_all_keys_rejected(self) -> None:
        """Report PROVIDER_NOT_CONFIGURED when no key ran out of credits."""
        client = self.rotating_client({KEY_A: (401, {})}, [], (KEY_A,))
        with self.assertRaises(ProviderCallError) as raised:
            client.get(ProviderRequest.profile("x"))
        self.assertEqual(raised.exception.code, "PROVIDER_NOT_CONFIGURED")

    def test_ambiguous_and_other_failures_do_not_rotate(self) -> None:
        """Never rotate after a possibly charged failure or a rate limit."""
        client = make_client(raising(TimeoutError()), (KEY_A, KEY_B))
        with self.assertRaises(ProviderCallError) as raised:
            client.get(ProviderRequest.profile("x"))
        self.assertEqual((raised.exception.outcome, raised.exception.key_id), ("UNKNOWN", ID_A))
        log: list[str] = []
        busy = self.rotating_client({KEY_A: (429, {}), KEY_B: (200, OK_BODY)}, log, (KEY_A, KEY_B))
        with self.assertRaises(ProviderCallError) as raised:
            busy.get(ProviderRequest.profile("x"))
        self.assertEqual(raised.exception.code, "RATE_LIMITED")
        self.assertEqual((log, busy.keys.retired()), ([KEY_A], {}))

    def test_pinned_key(self) -> None:
        """Use exactly the requested key."""
        log: list[str] = []
        client = self.rotating_client(
            {KEY_A: (200, OK_BODY), KEY_B: (200, OK_BODY)}, log, (KEY_A, KEY_B)
        )
        response = client.get(ProviderRequest.credit_balance(), key_id=ID_B)
        self.assertEqual((response.key_id, log), (ID_B, [KEY_B]))


class FieldParserTests(SimpleTestCase):
    def test_external_ids_and_counters(self) -> None:
        """Keep large IDs exact and reject non-numeric values."""
        self.assertEqual(FieldParser.external_id(9007199254740993), "9007199254740993")
        for bad in [0, -1, True, "0", "00", "12a", 1.0, None]:
            self.assertIsNone(FieldParser.external_id(bad))
        self.assertEqual(FieldParser.counter(0), "0")
        self.assertEqual(FieldParser.counter("0012"), "12")
        for bad in [-1, True, 1.0, "1.5", None]:
            self.assertIsNone(FieldParser.counter(bad))

    def test_share(self) -> None:
        """Convert percentages to shares within 0-1."""
        self.assertEqual(str(FieldParser.share("15.96%")), "0.1596")
        self.assertEqual(str(FieldParser.share(" 100 % ")), "1")
        for bad in ["101%", "-1%", "abc", True, None, float("nan"), "1e2%"]:
            with self.subTest(bad=bad):
                self.assertIsNone(FieldParser.share(bad))


class ResponseParserTests(SimpleTestCase):
    parser = ResponseParser()

    def assert_schema_changed(
        self, call: Callable[[JsonObject], object], payload: JsonObject
    ) -> None:
        """Assert that the payload is rejected as schema drift."""
        with self.assertRaises(DomainError) as raised:
            call(payload)
        self.assertEqual(raised.exception.code, "SCHEMA_CHANGED")

    def test_users(self) -> None:
        """Normalize search rows and report missing fields."""
        creators = self.parser.users(fixture("users_search"))
        self.assertEqual(
            [c["providerId"] for c in creators],
            ["6881290705605477381", "9007199254740993", "7000000000000000002"],
        )
        first, second, third = creators
        self.assertEqual(first["profileUrl"], "https://www.tiktok.com/@fixture.creator1")
        self.assertEqual((first["followerCount"], first["bio"]), ("12000", ""))
        self.assertEqual(first["missingFields"], ["bio"])
        self.assertEqual((second["followerCount"], second["displayName"]), ("0", "fixture_two"))
        self.assertEqual(second["missingFields"], ["displayName"])
        self.assertIsNone(third["followerCount"])

    def test_users_branches(self) -> None:
        """Accept both documented envelopes and reject unknown ones."""
        self.assertEqual(self.parser.users({"users": []}), [])
        bare: JsonObject = {"user_list": [{"id": 42, "uniqueId": "bare_row", "nickname": "Bare"}]}
        self.assertEqual(self.parser.users(bare)[0]["providerId"], "42")
        for payload in [{"data": []}, {"users": None}, {"users": [{"user_info": {"nick": 1}}]}]:
            with self.subTest(payload=payload):
                self.assert_schema_changed(self.parser.users, payload)

    def test_profile(self) -> None:
        """Read the profile envelope with its stats."""
        creator = self.parser.profile(fixture("profile"))
        self.assertEqual(creator["providerId"], "6659752019493208069")
        self.assertEqual(creator["followerCount"], "4100000")
        self.assertEqual(creator["missingFields"], [])
        no_stats: JsonObject = {
            "user": {"id": "1", "uniqueId": "x", "nickname": "X", "signature": ""}
        }
        self.assertEqual(self.parser.profile(no_stats)["missingFields"], ["followerCount"])
        self.assert_schema_changed(self.parser.profile, {"userInfo": {}})

    def test_profile_videos(self) -> None:
        """Normalize, deduplicate and count a profile video page."""
        page = self.parser.profile_videos(fixture("profile_videos"), "fixture.creator1")
        self.assertEqual((page.returned_count, page.duplicate_count, page.invalid_count), (4, 1, 1))
        first, zero, broken = page.videos
        self.assertEqual(first["views"], "9007199254740993")
        self.assertEqual(first["publishedAt"], "2025-12-10T20:53:20Z")
        self.assertEqual(first["creatorId"], "6659752019493208069")
        self.assertEqual(
            first["url"], "https://www.tiktok.com/@fixture.creator1/video/7450000000000000001"
        )
        self.assertEqual(first["missingFields"], [])
        self.assertEqual([zero[k] for k in ("views", "likes", "comments", "shares")], ["0"] * 4)
        self.assertEqual(broken["views"], "10")
        self.assertEqual(
            broken["missingFields"],
            ["creatorId", "caption", "publishedAt", "likes", "comments", "shares"],
        )

    def test_video_page_bounds(self) -> None:
        """Keep at most 30 videos and treat null as an empty page."""
        rows: list[JsonValue] = [{"aweme_id": str(10**18 + i), "desc": "x"} for i in range(45)]
        page = self.parser.profile_videos({"aweme_list": rows})
        self.assertEqual((page.returned_count, len(page.videos)), (30, 30))
        self.assertEqual(self.parser.profile_videos({"aweme_list": None}).videos, [])
        self.assert_schema_changed(self.parser.profile_videos, {"itemList": []})
        self.assert_schema_changed(self.parser.profile_videos, {"aweme_list": [{"desc": "no id"}]})

    def test_keyword_videos(self) -> None:
        """Unwrap keyword search rows and build video URLs."""
        page = self.parser.keyword_videos(fixture("keyword_search"))
        self.assertEqual(
            [v["providerVideoId"] for v in page.videos],
            ["7460000000000000001", "7460000000000000002"],
        )
        self.assertEqual(page.duplicate_count, 1)
        self.assertEqual(
            page.videos[0]["url"],
            "https://www.tiktok.com/@fixture.keyword1/video/7460000000000000001",
        )
        self.assertEqual(
            page.videos[1]["url"], "https://www.tiktok.com/@/video/7460000000000000002"
        )
        self.assert_schema_changed(self.parser.keyword_videos, {"aweme_list": []})

    def test_audience(self) -> None:
        """Report a partial provider estimate ordered by share."""
        data = self.parser.audience(fixture("audience"))
        self.assertEqual(
            data["countries"],
            [
                {"countryCode": "RO", "share": 0.1596},
                {"countryCode": "GB", "share": 0.095},
                {"countryCode": "MD", "share": 0.01},
            ],
        )
        self.assertEqual(
            (data["coverage"], data["completeness"], data["verification"]),
            ("UNKNOWN", "PARTIAL", "PROVIDER_ESTIMATE"),
        )
        self.assertIsNone(data["measurementWindow"])
        self.assertEqual(data["missingFields"], ["countries.invalidRows"])

    def test_audience_conflicts_and_drift(self) -> None:
        """Drop conflicting duplicates and reject totals above 100%."""
        conflict: JsonObject = {
            "audienceLocations": [
                {"countryCode": "RO", "percentage": "10%"},
                {"countryCode": "RO", "percentage": "20%"},
                {"countryCode": "GB", "percentage": "5%"},
            ]
        }
        data = self.parser.audience(conflict)
        countries = data["countries"]
        self.assertIsInstance(countries, list)
        self.assertEqual([c["countryCode"] for c in countries if isinstance(c, dict)], ["GB"])
        self.assertIn("countries.conflictingDuplicates", data["missingFields"])
        over: JsonObject = {
            "audienceLocations": [
                {"countryCode": "RO", "percentage": "70%"},
                {"countryCode": "GB", "percentage": "40%"},
            ]
        }
        self.assert_schema_changed(self.parser.audience, over)
        self.assert_schema_changed(self.parser.audience, {"audience": []})
        self.assertEqual(self.parser.audience({"audienceLocations": []})["countries"], [])

    def test_credit_balance(self) -> None:
        """Read creditCount strictly."""
        self.assertEqual(self.parser.credit_balance(fixture("credit_balance")), 333)
        for payload in [{"creditCount": -1}, {"creditCount": "333"}, {"credits_remaining": 3}]:
            self.assert_schema_changed(self.parser.credit_balance, payload)


class ProvenanceTests(SimpleTestCase):
    def test_stored_and_presented(self) -> None:
        """Store provenance without flags and compute them on a copy."""
        retrieved = datetime(2026, 12, 12, 12, tzinfo=UTC)
        stored = Provenance.for_request(
            ProviderRequest.profile("fixture.creator1"),
            retrieved_at=retrieved,
            snapshot_id="00000000-0000-0000-0000-000000000001",
            missing_fields=["bio"],
        ).to_dict()
        self.assertEqual(stored["retrievedAt"], "2026-12-12T12:00:00Z")
        self.assertIsNone(stored["providerObservedAt"])
        self.assertEqual(stored["sourceUrl"], "https://www.tiktok.com/@fixture.creator1")
        self.assertEqual(stored["missingFields"], ["bio"])
        ttl = timedelta(seconds=300)
        fresh = Provenance.presented(stored, now=retrieved + ttl, stale_after=ttl, is_cached=True)
        stale = Provenance.presented(
            stored, now=retrieved + ttl + timedelta(seconds=1), stale_after=ttl, is_cached=False
        )
        self.assertEqual((fresh["isCached"], fresh["isStale"]), (True, False))
        self.assertTrue(stale["isStale"])
        self.assertFalse(stored["isCached"])
        with self.assertRaises(ValueError):
            Provenance.presented(
                stored, now=datetime(2026, 12, 12), stale_after=ttl, is_cached=False
            )


BAL = Endpoints.CREDIT_BALANCE.path
SEARCH = Endpoints.USERS_SEARCH.path
AUD = Endpoints.AUDIENCE.path


def row(
    endpoint: str,
    estimated: int,
    charged: int | None,
    remaining: int | None,
    status: LedgerStatus,
    key_id: str = "",
) -> LedgerRow:
    """Build a ledger row."""
    return LedgerRow(endpoint, estimated, charged, remaining, status, key_id)


class QuotaCalculatorTests(SimpleTestCase):
    def status(self, rows: list[LedgerRow], manual: int | None = None) -> QuotaStatus:
        """Compute quota with an 80-credit limit and a 20-credit reserve."""
        calculator = QuotaCalculator(spend_limit=80, demo_reserve=20, manual_initial_credits=manual)
        return calculator.status(rows)

    def test_unknown_balance_blocks_spending(self) -> None:
        """Allow no spending while B0 is unknown."""
        status = self.status([])
        self.assertIsNone(status.credits_remaining)
        self.assertEqual(status.available_to_spend, 0)
        self.assertFalse(status.can_spend(1))
        self.assertEqual(self.status([row(BAL, 0, 0, None, "ERROR")]).available_to_spend, 0)

    def test_manual_initial_credits(self) -> None:
        """Use confirmed initial credits when no balance was read."""
        status = self.status([], manual=50)
        self.assertEqual((status.credits_remaining, status.available_to_spend), (50, 30))

    def test_outstanding_reserves(self) -> None:
        """Count unresolved reserves against both limits."""
        rows = [
            row(BAL, 0, 0, 100, "SUCCESS"),
            row(SEARCH, 1, 1, 99, "SUCCESS"),
            row(AUD, 26, None, None, "RESERVED"),
            row(SEARCH, 1, None, None, "UNKNOWN"),
            row(SEARCH, 1, 0, 99, "ERROR"),
        ]
        self.assertEqual(
            self.status(rows).to_dto(),
            {
                "creditsCharged": 1,
                "creditsCommitted": 28,
                "creditsRemaining": 72,
                "spendLimit": 80,
                "demoReserve": 20,
                "availableToSpend": 52,
                "unresolvedCalls": 2,
            },
        )

    def test_later_balance_never_raises_b0(self) -> None:
        """Let later balances lower, never raise, the floor."""
        base = [row(BAL, 0, 0, 100, "SUCCESS"), row(SEARCH, 1, 1, 99, "SUCCESS")]
        lower = self.status([*base, row(BAL, 0, 0, 60, "SUCCESS")])
        self.assertEqual((lower.credits_remaining, lower.available_to_spend), (60, 40))
        higher = self.status([*base, row(BAL, 0, 0, 500, "SUCCESS")])
        self.assertEqual((higher.credits_remaining, higher.available_to_spend), (99, 79))

    def test_balance_after_paid_rows_is_not_b0(self) -> None:
        """Ignore a first balance read after paid calls."""
        rows = [row(SEARCH, 1, 1, None, "SUCCESS"), row(BAL, 0, 0, 90, "SUCCESS")]
        self.assertIsNone(self.status(rows).credits_remaining)
        self.assertEqual(self.status(rows, manual=100).credits_remaining, 90)

    def test_spend_limit_caps_available(self) -> None:
        """Cap spending by the limit and by the reserve."""
        rows = [row(BAL, 0, 0, 1000, "SUCCESS"), row(AUD, 26, 26, 974, "SUCCESS")]
        self.assertEqual(self.status(rows).available_to_spend, 54)
        low = [row(BAL, 0, 0, 25, "SUCCESS"), row(SEARCH, 1, 1, 24, "SUCCESS")]
        self.assertEqual(self.status(low).available_to_spend, 4)

    def test_sums_keys(self) -> None:
        """Sum per-key floors and skip keys without B0."""
        rows = [
            row(BAL, 0, 0, 100, "SUCCESS", "a"),
            row(BAL, 0, 0, 30, "SUCCESS", "b"),
            row(AUD, 26, 26, 74, "SUCCESS", "a"),
            row(SEARCH, 1, None, None, "UNKNOWN", "b"),
            row(SEARCH, 1, 1, None, "SUCCESS", "c"),
        ]
        status = self.status(rows)
        self.assertEqual(dict(status.remaining_by_key), {"a": 74, "b": 29, "c": None})
        self.assertEqual(status.credits_remaining, 103)
        self.assertEqual(status.credits_committed, 28)
        self.assertEqual(status.available_to_spend, 52)
        self.assertNotIn("remainingByKey", status.to_dto())

    def test_manual_credits_apply_per_configured_key(self) -> None:
        """Apply confirmed initial credits to each configured key."""
        calculator = QuotaCalculator(spend_limit=500, demo_reserve=20, manual_initial_credits=100)
        status = calculator.status([row(SEARCH, 1, 1, 99, "SUCCESS", "a")], key_ids=["a", "b"])
        self.assertEqual(dict(status.remaining_by_key), {"a": 99, "b": 100})
        self.assertEqual(status.available_to_spend, 179)
