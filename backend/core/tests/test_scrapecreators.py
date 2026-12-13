"""ScrapeCreators requests, transport, keys, parsing, provenance and quota."""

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
    ProviderResponse,
    ScrapeCreatorsClient,
    non_negative_int,
)
from backend.core.integrations.scrapecreators.errors import ProviderCallError
from backend.core.integrations.scrapecreators.keys import ApiKey, KeyPool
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
KEY = ApiKey(SECRET)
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


def make_client(handler: Handler) -> ScrapeCreatorsClient:
    """Build a client whose HTTP opener is replaced by ``handler``."""
    client = ScrapeCreatorsClient(clock=FakeClock())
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
            make_client(handler).send(ProviderRequest.profile("x"), KEY)
        error = raised.exception
        self.assertEqual(
            (error.code, error.outcome, error.credits_charged), (code, outcome, charged)
        )
        self.assertNotIn(SECRET, str(error))
        return error

    def test_success(self) -> None:
        """Send the key as a header and report credits and latency."""
        client = make_client(lambda request: reply(200, fixture("users_search")))
        response = client.send(ProviderRequest.users_search("indie pop"), KEY)
        request = client.opener.requests[0]
        self.assertEqual(request.get_header("X-api-key"), SECRET)
        self.assertEqual(
            request.full_url,
            "https://api.scrapecreators.com/v1/tiktok/search/users?query=indie+pop",
        )
        self.assertEqual((response.credits_charged, response.credits_remaining), (1, 98))
        self.assertEqual((response.latency_ms, response.key_id), (250, KEY.key_id))

    def test_configuration(self) -> None:
        """Reject missing keys and invalid endpoints without network I/O."""
        with self.assertRaises(DomainError) as raised:
            KeyPool(["  "])
        self.assertEqual(raised.exception.code, "PROVIDER_NOT_CONFIGURED")
        for base_url in ("ftp://api.test", "https://", "https://api.test/?x=1"):
            with self.assertRaises(DomainError) as raised:
                ScrapeCreatorsClient(base_url=base_url)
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
            client.send(ProviderRequest.profile("x"), KEY)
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
        response = make_client(lambda request: reply(200, body)).send(
            ProviderRequest.users_search("x"), KEY
        )
        self.assertIsNone(response.credits_charged)
        self.assertIsNone(response.credits_remaining)
        self.assertIsNone(non_negative_int(True))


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
        self.assertEqual([key.key_id for key in pool.active()], [ID_B])
        pool.retire(ID_B)
        self.assertEqual(pool.active(), ())
        self.assertEqual(pool.exhausted_code(), "QUOTA_EXCEEDED")
        rejected = KeyPool([KEY_A])
        rejected.retire(ID_A, "PROVIDER_NOT_CONFIGURED")
        self.assertEqual(rejected.exhausted_code(), "PROVIDER_NOT_CONFIGURED")


class KeyStateTests(SimpleTestCase):
    def failure(self, handler: Handler) -> ProviderCallError:
        """Return the error of one failed call with key A."""
        with self.assertRaises(ProviderCallError) as raised:
            make_client(handler).send(ProviderRequest.profile("x"), ApiKey(KEY_A))
        self.assertEqual(raised.exception.key_id, ID_A)
        return raised.exception

    def test_only_key_refusals_reject_the_key(self) -> None:
        """401, 402 and 403 reject the key; rate limits, outages and timeouts do not."""
        for status in (401, 402, 403):
            with self.subTest(status=status):
                self.assertTrue(self.failure(lambda request, s=status: reply(s, {})).rejects_key)
        for status in (429, 500):
            with self.subTest(status=status):
                self.assertFalse(self.failure(lambda request, s=status: reply(s, {})).rejects_key)
        self.assertFalse(self.failure(raising(TimeoutError())).rejects_key)

    def test_zero_remaining_exhausts_the_key(self) -> None:
        """Report key exhaustion only when the vendor says zero credits remain."""
        spent = {**OK_BODY, "credits_remaining": 0}
        client = make_client(lambda request: reply(200, spent))
        self.assertTrue(client.send(ProviderRequest.profile("x"), KEY).exhausts_key)
        unknown = make_client(lambda request: reply(200, {"success": True, "user": {}}))
        self.assertFalse(unknown.send(ProviderRequest.profile("x"), KEY).exhausts_key)

    def test_balance_reports_credit_count_as_remaining(self) -> None:
        """Read the balance endpoint's creditCount as remaining credits; it charges nothing."""
        client = make_client(lambda request: reply(200, fixture("credit_balance")))
        response = client.send(ProviderRequest.credit_balance(), KEY)
        self.assertEqual((response.credits_remaining, response.credits_charged), (333, None))
        self.assertEqual(response.credits_spent, 0)

    def test_credits_spent_falls_back_to_the_estimate(self) -> None:
        """Use the endpoint estimate when the vendor reports no charge."""
        request = ProviderRequest.audience("x")
        response = ProviderResponse(request, ID_A, {}, 200, 1, None, None)
        self.assertEqual(response.credits_spent, 26)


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
        self.assertEqual(first["avatarUrl"], "https://cdn.invalid/thumb.jpeg")
        self.assertIsNone(second["avatarUrl"])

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
        self.assertEqual(creator["followingCount"], "10")
        self.assertEqual(creator["likeCount"], "5")
        self.assertIs(creator["verified"], False)
        self.assertEqual(creator["missingFields"], [])
        self.assertEqual(creator["avatarUrl"], "https://cdn.invalid/medium.jpeg")
        no_stats: JsonObject = {
            "user": {"id": "1", "uniqueId": "x", "nickname": "X", "signature": ""}
        }
        self.assertEqual(self.parser.profile(no_stats)["missingFields"], ["followerCount"])
        self.assert_schema_changed(self.parser.profile, {"userInfo": {}})

    def test_profile_display_fields_distinguish_zero_from_unknown(self) -> None:
        """Only explicit booleans verify an account and counters retain integer precision."""
        creator = self.parser.profile(
            {
                "user": {"id": 1, "uniqueId": "studio", "verified": "true"},
                "stats": {"followingCount": 0, "heart": 9007199254740993},
            }
        )
        self.assertIsNone(creator["verified"])
        self.assertEqual(creator["followingCount"], "0")
        self.assertEqual(creator["likeCount"], "9007199254740993")
        unknown = self.parser.profile({"user": {"id": 1, "uniqueId": "studio"}})
        self.assertIsNone(unknown["followingCount"])
        self.assertIsNone(unknown["likeCount"])

    def test_cover_urls_are_optional_and_prefer_static_https_images(self) -> None:
        """Keep one cover per post, including slideshows, without exposing playback URLs."""
        still = {"url_list": ["https://cdn.invalid/still.jpg"]}
        dynamic = {"url_list": ["https://cdn.invalid/preview.webp"]}
        unsafe = {"url_list": ["http://cdn.invalid/image.jpg"]}
        page = self.parser.profile_videos(
            {
                "aweme_list": [
                    {"aweme_id": 1, "video": {"cover": still, "dynamic_cover": dynamic}},
                    {"aweme_id": 2, "video": {"cover": unsafe, "dynamic_cover": dynamic}},
                    {"aweme_id": 3, "image_post_info": {"images": [{"thumbnail": still}]}},
                    {"aweme_id": 4, "video": {"cover": unsafe, "play_addr": still}},
                ]
            }
        )
        self.assertEqual(
            [video["coverUrl"] for video in page.videos],
            [
                "https://cdn.invalid/still.jpg",
                "https://cdn.invalid/preview.webp",
                "https://cdn.invalid/still.jpg",
                None,
            ],
        )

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

    def test_private_account_has_no_video_page(self) -> None:
        """Report a private account explicitly instead of schema drift."""
        with self.assertRaises(DomainError) as raised:
            self.parser.profile_videos(fixture("profile_videos_private"), "fixture.private")
        self.assertEqual(raised.exception.code, "ACCOUNT_PRIVATE")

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
        """Drop conflicting duplicates and scale totals above 100% back to 100%."""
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
        scaled = self.parser.audience(over)
        self.assertEqual(
            [(c["countryCode"], round(c["share"], 4)) for c in scaled["countries"]],
            [("RO", 0.6364), ("GB", 0.3636)],
        )
        self.assertEqual(scaled["missingFields"], ["countries.normalizedTotal"])
        self.assert_schema_changed(self.parser.audience, {"audience": []})
        self.assertEqual(self.parser.audience({"audienceLocations": []})["countries"], [])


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
    key_id: str = "a",
) -> LedgerRow:
    """Build a ledger row."""
    return LedgerRow(endpoint, estimated, charged, remaining, status, key_id)


class QuotaCalculatorTests(SimpleTestCase):
    def status(self, rows: list[LedgerRow], manual: int | None = None) -> QuotaStatus:
        """Compute quota with an 80-credit limit and a 20-credit reserve."""
        calculator = QuotaCalculator(
            spend_limit=80, credit_reserve=20, manual_initial_credits=manual
        )
        return calculator.status(rows, ["a"])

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
                "creditReserve": 20,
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
        calculator = QuotaCalculator(spend_limit=80, credit_reserve=20)
        status = calculator.status(rows, ["a", "b", "c"])
        self.assertEqual(dict(status.remaining_by_key), {"a": 74, "b": 29, "c": None})
        self.assertEqual(status.credits_remaining, 103)
        self.assertEqual(status.credits_committed, 28)
        self.assertEqual(status.available_to_spend, 52)
        self.assertNotIn("remainingByKey", status.to_dto())

    def test_unconfigured_keys_add_no_credits_but_count_as_spent(self) -> None:
        """Ignore the balance of a removed key while still counting its charges."""
        rows = [row(BAL, 0, 0, 100, "SUCCESS", "gone"), row(AUD, 26, 26, 74, "SUCCESS", "gone")]
        calculator = QuotaCalculator(spend_limit=80, credit_reserve=20)
        status = calculator.status([*rows, row(BAL, 0, 0, 50, "SUCCESS", "a")], ["a"])
        self.assertEqual(dict(status.remaining_by_key), {"a": 50})
        self.assertEqual((status.credits_remaining, status.credits_committed), (50, 26))
        self.assertEqual(status.available_to_spend, 30)

    def test_manual_credits_apply_per_configured_key(self) -> None:
        """Apply confirmed initial credits to each configured key."""
        calculator = QuotaCalculator(spend_limit=500, credit_reserve=20, manual_initial_credits=100)
        status = calculator.status([row(SEARCH, 1, 1, 99, "SUCCESS", "a")], key_ids=["a", "b"])
        self.assertEqual(dict(status.remaining_by_key), {"a": 99, "b": 100})
        self.assertEqual(status.available_to_spend, 179)

    def test_payer_is_the_first_key_able_to_pay(self) -> None:
        """Pick the first key with enough known credits within the spending policy."""
        status = QuotaStatus(0, 0, 130, 80, 20, 80, 0, {"a": 10, "b": None, "c": 120})
        self.assertEqual(status.payer(["a", "b", "c"], 1), "a")
        self.assertEqual(status.payer(["a", "b", "c"], 26), "c")
        self.assertEqual(status.payer(["b", "c"], 1), "c")
        cases = [(["b"], 1), (["a", "c"], 81), (["a"], 26)]
        for key_ids, cost in cases:
            with self.subTest(key_ids=key_ids, cost=cost):
                with self.assertRaises(DomainError) as raised:
                    status.payer(key_ids, cost)
                self.assertEqual(raised.exception.code, "QUOTA_EXCEEDED")
