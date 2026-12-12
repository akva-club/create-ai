"""Credit ledger, provider gateway cache and the balance command against a stub vendor."""

import io
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import Barrier
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit
from urllib.request import Request

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from pydantic import JsonValue

from backend.core.api.shapes import SOURCE_SHAPES
from backend.core.creators.models import Creator, DataSnapshot
from backend.core.errors import DomainError
from backend.core.intake.sources import source_target
from backend.core.integrations.metadata import PublicSourceReader
from backend.core.integrations.models import ApiCall
from backend.core.integrations.scrapecreators.account import CreditAccount
from backend.core.integrations.scrapecreators.calls import AccountedCaller
from backend.core.integrations.scrapecreators.client import ScrapeCreatorsClient
from backend.core.integrations.scrapecreators.errors import ProviderCallError
from backend.core.integrations.scrapecreators.gateway import ProviderGateway
from backend.core.integrations.scrapecreators.keys import KeyPool
from backend.core.integrations.scrapecreators.ledger import CreditLedger
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.integrations.scrapecreators.quota import QuotaCalculator
from backend.core.integrations.scrapecreators.requests import ProviderRequest
from backend.core.integrations.scrapecreators.snapshots import SnapshotStore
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
KEYWORDS = "/v1/tiktok/search/keyword"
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
        url = urlsplit(request.full_url)
        self.log.append((key, url.path))
        return self.answer(key, url.path, dict(parse_qsl(url.query)))

    def answer(self, key: str, path: str, params: dict[str, str]) -> FakeResponse:
        """Return the configured response for this key and path."""
        return reply(*self.routes[key][path])


def balance(credits: int) -> Route:
    """Return a successful credit balance answer."""
    return 200, {"success": True, "creditCount": credits}


@dataclass(frozen=True)
class Provider:
    """The provider objects composed as in the application, over a stub vendor."""

    gateway: ProviderGateway
    account: CreditAccount
    ledger: CreditLedger
    keys: KeyPool
    client: ScrapeCreatorsClient
    vendor: Vendor
    clock: Clock

    @classmethod
    def build(cls, vendor: Vendor, keys: tuple[str, ...]) -> "Provider":
        """Wire every collaborator with a stubbed network and a controllable clock."""
        clock = Clock()
        pool = KeyPool(keys)
        client = ScrapeCreatorsClient(clock=FakeClock())
        client.opener = StubOpener(vendor)
        ledger = CreditLedger(pool, QuotaCalculator(spend_limit=80, credit_reserve=20), clock)
        caller = AccountedCaller(client, ledger, pool)
        gateway = ProviderGateway(caller, ResponseParser(), SnapshotStore(clock), cache_ttl=TTL)
        account = CreditAccount(caller, ledger, pool)
        return cls(gateway, account, ledger, pool, client, vendor, clock)


class GatewayTestCase(TestCase):
    def setUp(self) -> None:
        """Create a project owned by a fresh user."""
        user = get_user_model().objects.create_user(username=f"provider-{uuid.uuid4()}")
        self.project = Project.objects.create(
            owner=user, title="Moment", artist="Artist", source_url="https://example.org/track"
        )
        self.operation_id = uuid.uuid4()

    def provider(
        self, routes: dict[str, dict[str, Route]], keys: tuple[str, ...] = (KEY_A, KEY_B)
    ) -> Provider:
        """Build the provider objects over a stub vendor."""
        return Provider.build(Vendor(routes), keys)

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
        provider = self.provider({})
        with self.assertRaises(DomainError) as raised:
            self.search(provider.gateway)
        self.assertEqual(raised.exception.code, "QUOTA_EXCEEDED")
        self.assertEqual((provider.vendor.log, self.calls()), ([], []))

    def test_refresh_records_each_key(self) -> None:
        """Store one free balance row per key and sum their credits."""
        provider = self.provider({KEY_A: {BALANCE: balance(40)}, KEY_B: {BALANCE: balance(60)}})
        status = provider.account.refresh()
        self.assertEqual(
            self.calls(), [(BALANCE, ID_A, "SUCCESS", 0, ""), (BALANCE, ID_B, "SUCCESS", 0, "")]
        )
        self.assertEqual(dict(status.remaining_by_key), {ID_A: 40, ID_B: 60})
        self.assertEqual((status.credits_remaining, status.available_to_spend), (100, 80))

    def test_refresh_skips_rejected_and_empty_keys(self) -> None:
        """Retire a rejected key and a key with zero credits, and keep checking the rest."""
        provider = self.provider({KEY_A: {BALANCE: (401, {})}, KEY_B: {BALANCE: balance(0)}})
        status = provider.account.refresh()
        self.assertEqual(
            self.calls(),
            [
                (BALANCE, ID_A, "ERROR", 0, "PROVIDER_NOT_CONFIGURED"),
                (BALANCE, ID_B, "SUCCESS", 0, ""),
            ],
        )
        self.assertEqual(
            [(b.key_id, b.remaining, b.retired_reason) for b in provider.account.balances(status)],
            [(ID_A, None, "PROVIDER_NOT_CONFIGURED"), (ID_B, 0, "QUOTA_EXCEEDED")],
        )
        self.assertEqual(status.available_to_spend, 0)

    def test_refresh_stops_on_vendor_outage(self) -> None:
        """Raise a non-key failure without retiring the key."""
        provider = self.provider({KEY_A: {BALANCE: (503, {})}})
        with self.assertRaises(ProviderCallError):
            provider.account.refresh()
        self.assertEqual(self.calls(), [(BALANCE, ID_A, "ERROR", 0, "UPSTREAM_UNAVAILABLE")])
        self.assertEqual(provider.keys.retired(), {})

    def test_refresh_rejects_a_balance_without_credit_count(self) -> None:
        """Record the free call and report schema drift when creditCount is missing."""
        provider = self.provider({KEY_A: {BALANCE: (200, {"success": True})}}, (KEY_A,))
        with self.assertRaises(DomainError) as raised:
            provider.account.refresh()
        self.assertEqual(raised.exception.code, "SCHEMA_CHANGED")
        self.assertEqual(self.calls(), [(BALANCE, ID_A, "SUCCESS", 0, "")])
        self.assertIsNone(provider.ledger.status().credits_remaining)


class LedgerTests(GatewayTestCase):
    def test_success_is_charged_to_the_paying_key(self) -> None:
        """Reserve on the first key, finalize with the vendor's charge and keep the snapshot."""
        provider = self.provider(
            {KEY_A: {BALANCE: balance(50), SEARCH: (200, fixture("users_search"))}}, (KEY_A,)
        )
        provider.account.refresh()
        snapshot = self.search(provider.gateway)
        self.assertEqual(self.calls()[-1], (SEARCH, ID_A, "SUCCESS", 1, ""))
        call = ApiCall.objects.get(endpoint=SEARCH)
        self.assertEqual((call.project_id, call.operation_id), (self.project.pk, self.operation_id))
        self.assertIsNotNone(call.finished_at)
        self.assertEqual(snapshot.kind, DataSnapshot.Kind.SEARCH)
        self.assertTrue(snapshot.data["creators"])
        self.assertEqual(snapshot.provenance["snapshotId"], str(snapshot.pk))
        self.assertEqual(provider.ledger.status().credits_committed, 1)

    def test_key_is_chosen_by_remaining_credits(self) -> None:
        """Skip a key that cannot cover an expensive request."""
        creator = Creator.objects.create(
            provider_id="1", handle="creator1", profile_url="https://www.tiktok.com/@creator1"
        )
        provider = self.provider(
            {
                KEY_A: {BALANCE: balance(10)},
                KEY_B: {BALANCE: balance(100), AUDIENCE: (200, fixture("audience"))},
            }
        )
        provider.account.refresh()
        provider.gateway.audience(
            self.project, creator, refresh=True, operation_id=self.operation_id
        )
        self.assertEqual(provider.vendor.log[-1], (KEY_B, AUDIENCE))
        self.assertEqual(self.calls()[-1], (AUDIENCE, ID_B, "SUCCESS", 26, ""))

    def test_rejected_key_rotates_with_one_row_per_attempt(self) -> None:
        """Retire a key after 402, retry on the next one and stay there."""
        provider = self.provider(
            {
                KEY_A: {BALANCE: balance(50), SEARCH: (402, {"message": "no credits"})},
                KEY_B: {BALANCE: balance(50), SEARCH: (200, fixture("users_search"))},
            }
        )
        provider.account.refresh()
        self.search(provider.gateway)
        self.search(provider.gateway, refresh=True)
        self.assertEqual(
            self.calls()[2:],
            [
                (SEARCH, ID_A, "ERROR", 0, "QUOTA_EXCEEDED"),
                (SEARCH, ID_B, "SUCCESS", 1, ""),
                (SEARCH, ID_B, "SUCCESS", 1, ""),
            ],
        )
        searched = [key for key, path in provider.vendor.log if path == SEARCH]
        self.assertEqual(searched, [KEY_A, KEY_B, KEY_B])

    def test_key_reporting_zero_credits_leaves_rotation(self) -> None:
        """Keep a successful result and pay the next request with the next key."""
        spent = {**fixture("users_search"), "credits_remaining": 0}
        provider = self.provider(
            {
                KEY_A: {BALANCE: balance(50), SEARCH: (200, spent)},
                KEY_B: {BALANCE: balance(50), SEARCH: (200, fixture("users_search"))},
            }
        )
        provider.account.refresh()
        self.search(provider.gateway)
        self.search(provider.gateway, refresh=True)
        self.assertEqual([row[1] for row in self.calls()[2:]], [ID_A, ID_B])
        self.assertEqual(provider.keys.retired(), {ID_A: "QUOTA_EXCEEDED"})

    def test_all_keys_rejected(self) -> None:
        """Stop with PROVIDER_NOT_CONFIGURED once every key was rejected."""
        provider = self.provider(
            {
                KEY_A: {BALANCE: balance(50), SEARCH: (401, {})},
                KEY_B: {BALANCE: balance(50), SEARCH: (403, {})},
            }
        )
        provider.account.refresh()
        with self.assertRaises(DomainError) as raised:
            self.search(provider.gateway)
        self.assertEqual(raised.exception.code, "PROVIDER_NOT_CONFIGURED")
        self.assertEqual(len(self.calls()), 4)
        self.assertFalse(DataSnapshot.objects.exists())

    def test_ambiguous_failure_keeps_the_reserve(self) -> None:
        """Mark a possibly charged call UNKNOWN, keep its estimate committed and never rotate."""
        provider = self.provider({KEY_A: {BALANCE: balance(50)}, KEY_B: {BALANCE: balance(50)}})
        provider.account.refresh()
        provider.client.opener = StubOpener(raising(TimeoutError()))
        with self.assertRaises(ProviderCallError):
            self.search(provider.gateway)
        self.assertEqual(self.calls()[-1], (SEARCH, ID_A, "UNKNOWN", None, "UPSTREAM_TIMEOUT"))
        status = provider.ledger.status()
        self.assertEqual((status.unresolved_calls, status.credits_committed), (1, 1))
        self.assertEqual(provider.keys.retired(), {})

    def test_schema_change_is_charged_without_snapshot(self) -> None:
        """Account for a paid response that cannot be parsed and store nothing."""
        body = {"success": True, "credits_charged": 1, "credits_remaining": 49}
        provider = self.provider({KEY_A: {BALANCE: balance(50), PROFILE: (200, body)}}, (KEY_A,))
        provider.account.refresh()
        with self.assertRaises(DomainError) as raised:
            provider.gateway.profile(
                self.project, "x", refresh=False, operation_id=self.operation_id
            )
        self.assertEqual(raised.exception.code, "SCHEMA_CHANGED")
        self.assertEqual(self.calls()[-1][2:4], ("SUCCESS", 1))
        self.assertFalse(DataSnapshot.objects.exists())


class CacheTests(GatewayTestCase):
    def setUp(self) -> None:
        """Prepare a single funded key."""
        super().setUp()
        self.stack = self.provider(
            {
                KEY_A: {
                    BALANCE: balance(90),
                    SEARCH: (200, fixture("users_search")),
                    PROFILE: (200, fixture("profile")),
                    KEYWORDS: (200, fixture("keyword_search")),
                    AUDIENCE: (200, fixture("audience")),
                }
            },
            (KEY_A,),
        )
        self.gateway = self.stack.gateway
        self.stack.account.refresh()

    def paid(self) -> int:
        """Return how many paid requests reached the vendor."""
        return sum(1 for _, path in self.stack.vendor.log if path != BALANCE)

    def test_cache_hit_refresh_and_expiry(self) -> None:
        """Reuse a fresh snapshot for free; refresh or expiry buys a new one."""
        first = self.search(self.gateway)
        hit = self.gateway.users_search(
            self.project, "indie pop", refresh=False, operation_id=self.operation_id
        )
        self.assertEqual((hit.snapshot.pk, hit.cached, hit.credits_charged), (first.pk, True, 0))
        self.assertTrue(hit.provenance["isCached"])
        self.assertEqual(self.paid(), 1)
        self.assertNotEqual(self.search(self.gateway, refresh=True).pk, first.pk)
        self.assertEqual(self.paid(), 2)
        self.stack.clock.advance(TTL + timedelta(seconds=1))
        self.search(self.gateway)
        self.assertEqual(self.paid(), 3)

    def test_cache_is_per_project(self) -> None:
        """Never reuse another project's snapshot."""
        self.search(self.gateway)
        other = Project.objects.create(
            owner=self.project.owner,
            title="Other",
            artist="Artist",
            source_url="https://example.org/b",
        )
        self.gateway.users_search(other, "indie pop", refresh=False, operation_id=self.operation_id)
        self.assertEqual(self.paid(), 2)

    def test_profile_registers_the_creator(self) -> None:
        """Create the creator from a profile and link the snapshot to it."""
        fetched = self.gateway.profile(
            self.project, "fixture.creator1", refresh=False, operation_id=self.operation_id
        )
        creator = Creator.objects.get(provider_id="6659752019493208069")
        self.assertEqual(fetched.snapshot.creator, creator)
        self.assertEqual(creator.handle, "fixture.creator1")
        self.gateway.profile(
            self.project, "fixture.creator1", refresh=True, operation_id=self.operation_id
        )
        self.assertEqual(Creator.objects.count(), 1)

    def test_video_pages_match_the_public_snapshot_shape(self) -> None:
        """Store reference videos under ``videos`` like every other video page."""
        fetched = self.gateway.references(
            self.project, "indie pop", refresh=False, operation_id=self.operation_id
        )
        data = fetched.snapshot.data
        self.assertEqual(set(SOURCE_SHAPES["REFERENCES"]), {"videos"})
        self.assertTrue(data["videos"])
        self.assertEqual(set(data), {"videos", "returnedCount", "duplicateCount", "invalidCount"})

    def test_audience_reuses_any_age_and_flags_staleness(self) -> None:
        """Serve the latest audience estimate however old; mark it stale after a day."""
        creator = Creator.objects.create(
            provider_id="1", handle="creator1", profile_url="https://www.tiktok.com/@creator1"
        )
        bought = self.gateway.audience(
            self.project, creator, refresh=True, operation_id=self.operation_id
        )
        self.assertEqual((bought.cached, bought.credits_charged), (False, 26))
        self.stack.clock.advance(timedelta(hours=25))
        reused = self.gateway.audience(
            self.project, creator, refresh=False, operation_id=self.operation_id
        )
        self.assertEqual((reused.snapshot.pk, reused.cached), (bought.snapshot.pk, True))
        self.assertTrue(reused.provenance["isStale"])
        self.assertEqual(self.paid(), 1)


class BalanceCommandTests(GatewayTestCase):
    def run_command(self, provider: Provider, *args: str) -> str:
        """Run the command against ``provider`` and return its output."""
        out = io.StringIO()
        commands = "backend.core.management.commands.provider_balance"
        with (
            patch(f"{commands}.credit_account", return_value=provider.account),
            patch(f"{commands}.credit_ledger", return_value=provider.ledger),
        ):
            call_command("provider_balance", *args, stdout=out)
        return out.getvalue()

    def test_prints_key_fingerprints_only(self) -> None:
        """Report credits per key fingerprint and never print a secret."""
        provider = self.provider({KEY_A: {BALANCE: balance(40)}, KEY_B: {BALANCE: (402, {})}})
        text = self.run_command(provider)
        self.assertIn(f"key {ID_A}: 40 credits", text)
        self.assertIn(f"key {ID_B}: unknown credits (retired: QUOTA_EXCEEDED)", text)
        self.assertIn("available to spend 20", text)
        self.assertNotIn(KEY_A, text)
        self.assertNotIn(KEY_B, text)

    def test_ledger_only_makes_no_calls(self) -> None:
        """Show the stored quota without contacting the vendor."""
        provider = self.provider({})
        text = self.run_command(provider, "--ledger-only")
        self.assertEqual(provider.vendor.log, [])
        self.assertIn(f"key {ID_A}: unknown credits", text)

    def test_reports_domain_errors(self) -> None:
        """Turn a provider failure into a command error with its code."""
        provider = self.provider({KEY_A: {BALANCE: (503, {})}})
        with self.assertRaisesMessage(CommandError, "UPSTREAM_UNAVAILABLE"):
            self.run_command(provider)


class IntakeProfileTests(GatewayTestCase):
    def test_public_inspection_reuses_credit_accounting_without_project_snapshots(self) -> None:
        """Regress standalone source inspection using the shared isolated provider fixture."""
        provider = self.provider(
            {KEY_A: {BALANCE: balance(50), PROFILE: (200, fixture("profile"))}}, (KEY_A,)
        )
        provider.account.refresh()
        count = Project.objects.count()
        reader = PublicSourceReader(lambda: provider.gateway.caller, provider.gateway.parser)
        observation = reader.inspect(source_target("https://www.tiktok.com/@artist"))
        self.assertIsNotNone(observation.provider_id)
        self.assertEqual(Project.objects.count(), count)
        self.assertEqual(DataSnapshot.objects.count(), 0)
        self.assertEqual(Creator.objects.count(), 0)
        paid = ApiCall.objects.get(endpoint=PROFILE)
        self.assertIsNone(paid.project_id)
        self.assertEqual((paid.estimated, paid.status), (1, "SUCCESS"))
        self.assertEqual(provider.vendor.log, [(KEY_A, BALANCE), (KEY_A, PROFILE)])


class ConcurrentReserveTests(TransactionTestCase):
    def test_parallel_reserves_never_overspend(self) -> None:
        """Serialize two simultaneous reserves when the quota covers only one of them."""
        provider = Provider.build(Vendor({KEY_A: {BALANCE: balance(21)}}), (KEY_A,))
        provider.account.refresh()
        self.assertEqual(provider.ledger.status().available_to_spend, 1)
        request = ProviderRequest.users_search("indie pop")
        barrier = Barrier(2)

        def reserve() -> str:
            """Reserve one credit on a worker connection; return the outcome."""
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    provider.ledger.reserve(request, project=None, operation_id=uuid.uuid4())
                except DomainError as error:
                    return error.code
                return "RESERVED"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(reserve) for _ in range(2)]
            outcomes = sorted(future.result(timeout=20) for future in futures)
        self.assertEqual(outcomes, ["QUOTA_EXCEEDED", "RESERVED"])
        self.assertEqual(ApiCall.objects.filter(status="RESERVED").count(), 1)
        self.assertEqual(provider.ledger.status().available_to_spend, 0)
