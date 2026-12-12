"""Credit ledger, provider gateway cache and the balance command against a stub vendor."""

import io
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.request import Request

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from pydantic import JsonValue

from backend.core.creators.models import Creator, DataSnapshot
from backend.core.errors import DomainError
from backend.core.integrations.models import ApiCall
from backend.core.integrations.scrapecreators.client import (
    KeyPool,
    ProviderCallError,
    ScrapeCreatorsClient,
)
from backend.core.integrations.scrapecreators.gateway import ProviderGateway
from backend.core.integrations.scrapecreators.ledger import CreditLedger
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.integrations.scrapecreators.quota import QuotaCalculator
from backend.core.projects.models import Project
from backend.core.tests.test_scrapecreators import (
    ID_A,
    ID_B,
    KEY_A,
    KEY_B,
    FakeClock,
    FakeResponse,
    StubOpener,
    fixture,
    raising,
    reply,
)

TTL = timedelta(minutes=5)
BALANCE = "/v1/account/credit-balance"
SEARCH = "/v1/tiktok/search/users"
PROFILE = "/v1/tiktok/profile"
AUDIENCE = "/v1/tiktok/user/audience"

type Route = tuple[int, JsonValue]


class Clock:
    """Wall clock that only moves when a test advances it."""

    def __init__(self) -> None:
        """Start at the real current time so database timestamps line up."""
        self.now = timezone.now()

    def __call__(self) -> datetime:
        """Return the current test time."""
        return self.now

    def advance(self, delta: timedelta) -> None:
        """Move the clock forward."""
        self.now += delta


class Vendor:
    """Stub vendor answering by API key and path, logging every request."""

    def __init__(self, routes: dict[str, dict[str, Route]]) -> None:
        """Bind ``routes[secret][path] -> (status, body)``."""
        self.routes = routes
        self.log: list[tuple[str, str]] = []

    def __call__(self, request: Request) -> FakeResponse:
        """Record and answer one request."""
        key = str(request.get_header("X-api-key"))
        path = urlsplit(request.full_url).path
        self.log.append((key, path))
        return reply(*self.routes[key][path])


def balance(credits: int) -> Route:
    """Return a successful credit balance answer."""
    return 200, {"success": True, "creditCount": credits}


def build(
    handler: StubOpener, keys: tuple[str, ...] = (KEY_A, KEY_B), clock: Clock | None = None
) -> ProviderGateway:
    """Compose a gateway the same way the application does, with the network stubbed."""
    clock = clock or Clock()
    pool = KeyPool(keys)
    client = ScrapeCreatorsClient(pool, clock=FakeClock())
    client.opener = handler
    calculator = QuotaCalculator(spend_limit=80, credit_reserve=20)
    return ProviderGateway(
        client, CreditLedger(pool, calculator, clock), ResponseParser(), cache_ttl=TTL, clock=clock
    )


class GatewayTestCase(TestCase):
    def setUp(self) -> None:
        """Create a project owned by a fresh user."""
        user = get_user_model().objects.create_user(username=f"provider-{uuid.uuid4()}")
        self.project = Project.objects.create(
            owner=user, title="Moment", artist="Artist", source_url="https://example.org/track"
        )
        self.operation_id = uuid.uuid4()

    def gateway(
        self, routes: dict[str, dict[str, Route]], keys: tuple[str, ...] = (KEY_A, KEY_B)
    ) -> tuple[ProviderGateway, Vendor, Clock]:
        """Build a gateway over a stub vendor and return its parts."""
        vendor = Vendor(routes)
        clock = Clock()
        return build(StubOpener(vendor), keys, clock), vendor, clock

    def search(self, gateway: ProviderGateway, *, refresh: bool = False) -> DataSnapshot:
        """Run a users search for the test project."""
        return gateway.users_search(
            self.project, "indie pop", refresh=refresh, operation_id=self.operation_id
        ).snapshot

    def calls(self) -> list[tuple[str, str, str, int | None, str]]:
        """Return ledger rows as (endpoint, key, status, charged, error code)."""
        return [
            (call.endpoint, call.key_id, call.status, call.charged, call.error_code)
            for call in ApiCall.objects.order_by("created_at", "id")
        ]


class BalanceTests(GatewayTestCase):
    def test_unknown_balance_blocks_paid_calls(self) -> None:
        """Refuse to spend before any balance is known, without contacting the vendor."""
        gateway, vendor, _ = self.gateway({})
        with self.assertRaises(DomainError) as raised:
            self.search(gateway)
        self.assertEqual(raised.exception.code, "QUOTA_EXCEEDED")
        self.assertEqual((vendor.log, self.calls()), ([], []))

    def test_refresh_balance_records_each_key(self) -> None:
        """Store one free balance row per key and sum their credits."""
        gateway, _, _ = self.gateway({KEY_A: {BALANCE: balance(40)}, KEY_B: {BALANCE: balance(60)}})
        status = gateway.refresh_balance()
        self.assertEqual(
            self.calls(), [(BALANCE, ID_A, "SUCCESS", 0, ""), (BALANCE, ID_B, "SUCCESS", 0, "")]
        )
        self.assertEqual(dict(status.remaining_by_key), {ID_A: 40, ID_B: 60})
        self.assertEqual((status.credits_remaining, status.available_to_spend), (100, 80))

    def test_refresh_balance_skips_rejected_and_empty_keys(self) -> None:
        """Retire a rejected key and a key with zero credits, and keep checking the rest."""
        gateway, _, _ = self.gateway({KEY_A: {BALANCE: (401, {})}, KEY_B: {BALANCE: balance(0)}})
        status = gateway.refresh_balance()
        self.assertEqual(
            self.calls(),
            [
                (BALANCE, ID_A, "ERROR", 0, "PROVIDER_NOT_CONFIGURED"),
                (BALANCE, ID_B, "SUCCESS", 0, ""),
            ],
        )
        self.assertEqual(
            gateway.ledger.keys.retired(),
            {ID_A: "PROVIDER_NOT_CONFIGURED", ID_B: "QUOTA_EXCEEDED"},
        )
        self.assertEqual(status.available_to_spend, 0)

    def test_refresh_balance_stops_on_vendor_outage(self) -> None:
        """Raise a non-key failure without retiring the key."""
        gateway, _, _ = self.gateway({KEY_A: {BALANCE: (503, {})}})
        with self.assertRaises(ProviderCallError):
            gateway.refresh_balance()
        self.assertEqual(self.calls(), [(BALANCE, ID_A, "ERROR", 0, "UPSTREAM_UNAVAILABLE")])
        self.assertEqual(gateway.ledger.keys.retired(), {})


class LedgerTests(GatewayTestCase):
    def test_success_is_charged_to_the_paying_key(self) -> None:
        """Reserve on the first key, finalize with the vendor's charge and keep the snapshot."""
        gateway, _, _ = self.gateway(
            {KEY_A: {BALANCE: balance(50), SEARCH: (200, fixture("users_search"))}}, (KEY_A,)
        )
        gateway.refresh_balance()
        snapshot = self.search(gateway)
        self.assertEqual(self.calls()[-1], (SEARCH, ID_A, "SUCCESS", 1, ""))
        call = ApiCall.objects.get(endpoint=SEARCH)
        self.assertEqual((call.project_id, call.operation_id), (self.project.pk, self.operation_id))
        self.assertIsNotNone(call.finished_at)
        self.assertEqual(snapshot.kind, DataSnapshot.Kind.SEARCH)
        self.assertTrue(snapshot.data["creators"])
        self.assertEqual(snapshot.provenance["snapshotId"], str(snapshot.pk))
        self.assertEqual(gateway.quota_status().credits_committed, 1)

    def test_key_is_chosen_by_remaining_credits(self) -> None:
        """Skip a key that cannot cover an expensive request."""
        creator = Creator.objects.create(
            provider_id="1", handle="creator1", profile_url="https://www.tiktok.com/@creator1"
        )
        gateway, vendor, _ = self.gateway(
            {
                KEY_A: {BALANCE: balance(10)},
                KEY_B: {BALANCE: balance(100), AUDIENCE: (200, fixture("audience"))},
            }
        )
        gateway.refresh_balance()
        gateway.audience(self.project, creator, refresh=True, operation_id=self.operation_id)
        self.assertEqual(vendor.log[-1], (KEY_B, AUDIENCE))
        self.assertEqual(self.calls()[-1], (AUDIENCE, ID_B, "SUCCESS", 26, ""))

    def test_rejected_key_rotates_with_one_row_per_attempt(self) -> None:
        """Retire a key after 402, retry on the next one and stay there."""
        gateway, vendor, _ = self.gateway(
            {
                KEY_A: {BALANCE: balance(50), SEARCH: (402, {"message": "no credits"})},
                KEY_B: {BALANCE: balance(50), SEARCH: (200, fixture("users_search"))},
            }
        )
        gateway.refresh_balance()
        self.search(gateway)
        self.search(gateway, refresh=True)
        self.assertEqual(
            self.calls()[2:],
            [
                (SEARCH, ID_A, "ERROR", 0, "QUOTA_EXCEEDED"),
                (SEARCH, ID_B, "SUCCESS", 1, ""),
                (SEARCH, ID_B, "SUCCESS", 1, ""),
            ],
        )
        self.assertEqual([key for key, path in vendor.log if path == SEARCH], [KEY_A, KEY_B, KEY_B])

    def test_all_keys_rejected(self) -> None:
        """Stop with PROVIDER_NOT_CONFIGURED once every key was rejected."""
        gateway, _, _ = self.gateway(
            {
                KEY_A: {BALANCE: balance(50), SEARCH: (401, {})},
                KEY_B: {BALANCE: balance(50), SEARCH: (403, {})},
            }
        )
        gateway.refresh_balance()
        with self.assertRaises(DomainError) as raised:
            self.search(gateway)
        self.assertEqual(raised.exception.code, "PROVIDER_NOT_CONFIGURED")
        self.assertEqual(len(self.calls()), 4)
        self.assertFalse(DataSnapshot.objects.exists())

    def test_ambiguous_failure_keeps_the_reserve(self) -> None:
        """Mark a possibly charged call UNKNOWN, keep its estimate committed and never rotate."""
        gateway, _, _ = self.gateway({KEY_A: {BALANCE: balance(50)}, KEY_B: {BALANCE: balance(50)}})
        gateway.refresh_balance()
        gateway.client.opener = StubOpener(raising(TimeoutError()))
        with self.assertRaises(ProviderCallError):
            self.search(gateway)
        self.assertEqual(self.calls()[-1], (SEARCH, ID_A, "UNKNOWN", None, "UPSTREAM_TIMEOUT"))
        status = gateway.quota_status()
        self.assertEqual((status.unresolved_calls, status.credits_committed), (1, 1))
        self.assertEqual(gateway.ledger.keys.retired(), {})

    def test_schema_change_is_charged_without_snapshot(self) -> None:
        """Account for a paid response that cannot be parsed and store nothing."""
        body = {"success": True, "credits_charged": 1, "credits_remaining": 49}
        gateway, _, _ = self.gateway(
            {KEY_A: {BALANCE: balance(50), PROFILE: (200, body)}}, (KEY_A,)
        )
        gateway.refresh_balance()
        with self.assertRaises(DomainError) as raised:
            gateway.profile(self.project, "x", refresh=False, operation_id=self.operation_id)
        self.assertEqual(raised.exception.code, "SCHEMA_CHANGED")
        self.assertEqual(self.calls()[-1][2:4], ("SUCCESS", 1))
        self.assertFalse(DataSnapshot.objects.exists())


class CacheTests(GatewayTestCase):
    def setUp(self) -> None:
        """Prepare a single funded key."""
        super().setUp()
        self.provider, self.vendor, self.clock = self.gateway(
            {
                KEY_A: {
                    BALANCE: balance(90),
                    SEARCH: (200, fixture("users_search")),
                    PROFILE: (200, fixture("profile")),
                    AUDIENCE: (200, fixture("audience")),
                }
            },
            (KEY_A,),
        )
        self.provider.refresh_balance()

    def paid(self) -> int:
        """Return how many paid requests reached the vendor."""
        return sum(1 for _, path in self.vendor.log if path != BALANCE)

    def test_cache_hit_refresh_and_expiry(self) -> None:
        """Reuse a fresh snapshot for free; refresh or expiry buys a new one."""
        first = self.search(self.provider)
        hit = self.provider.users_search(
            self.project, "indie pop", refresh=False, operation_id=self.operation_id
        )
        self.assertEqual((hit.snapshot.pk, hit.cached, hit.credits_charged), (first.pk, True, 0))
        self.assertTrue(hit.provenance["isCached"])
        self.assertEqual(self.paid(), 1)
        self.assertNotEqual(self.search(self.provider, refresh=True).pk, first.pk)
        self.assertEqual(self.paid(), 2)
        self.clock.advance(TTL + timedelta(seconds=1))
        self.search(self.provider)
        self.assertEqual(self.paid(), 3)

    def test_cache_is_per_project(self) -> None:
        """Never reuse another project's snapshot."""
        self.search(self.provider)
        other = Project.objects.create(
            owner=self.project.owner,
            title="Other",
            artist="Artist",
            source_url="https://example.org/b",
        )
        self.provider.users_search(
            other, "indie pop", refresh=False, operation_id=self.operation_id
        )
        self.assertEqual(self.paid(), 2)

    def test_profile_registers_the_creator(self) -> None:
        """Create the creator from a profile and link the snapshot to it."""
        fetched = self.provider.profile(
            self.project, "fixture.creator1", refresh=False, operation_id=self.operation_id
        )
        creator = Creator.objects.get(provider_id="6659752019493208069")
        self.assertEqual(fetched.snapshot.creator, creator)
        self.assertEqual(creator.handle, "fixture.creator1")
        self.provider.profile(
            self.project, "fixture.creator1", refresh=True, operation_id=self.operation_id
        )
        self.assertEqual(Creator.objects.count(), 1)

    def test_audience_reuses_any_age_and_flags_staleness(self) -> None:
        """Serve the latest audience estimate however old; mark it stale after a day."""
        creator = Creator.objects.create(
            provider_id="1", handle="creator1", profile_url="https://www.tiktok.com/@creator1"
        )
        bought = self.provider.audience(
            self.project, creator, refresh=True, operation_id=self.operation_id
        )
        self.assertEqual((bought.cached, bought.credits_charged), (False, 26))
        self.clock.advance(timedelta(hours=25))
        reused = self.provider.audience(
            self.project, creator, refresh=False, operation_id=self.operation_id
        )
        self.assertEqual((reused.snapshot.pk, reused.cached), (bought.snapshot.pk, True))
        self.assertTrue(reused.provenance["isStale"])
        self.assertEqual(self.paid(), 1)


class BalanceCommandTests(GatewayTestCase):
    def test_prints_key_fingerprints_only(self) -> None:
        """Report credits per key fingerprint and never print a secret."""
        gateway, _, _ = self.gateway({KEY_A: {BALANCE: balance(40)}, KEY_B: {BALANCE: (402, {})}})
        out = io.StringIO()
        target = "backend.core.management.commands.provider_balance.provider_gateway"
        with patch(target, return_value=gateway):
            call_command("provider_balance", stdout=out)
        text = out.getvalue()
        self.assertIn(f"key {ID_A}: 40 credits", text)
        self.assertIn(f"key {ID_B}: unknown credits (retired: QUOTA_EXCEEDED)", text)
        self.assertIn("available to spend 20", text)
        self.assertNotIn(KEY_A, text)
        self.assertNotIn(KEY_B, text)

    def test_ledger_only_makes_no_calls(self) -> None:
        """Show the stored quota without contacting the vendor."""
        gateway, vendor, _ = self.gateway({})
        out = io.StringIO()
        target = "backend.core.management.commands.provider_balance.provider_gateway"
        with patch(target, return_value=gateway):
            call_command("provider_balance", "--ledger-only", stdout=out)
        self.assertEqual(vendor.log, [])
        self.assertIn(f"key {ID_A}: unknown credits", out.getvalue())
