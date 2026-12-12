"""Compose reusable application dependencies from validated runtime configuration."""

from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from django.conf import settings

from backend.core.campaigns.services import CampaignService
from backend.core.integrations.ollama import OllamaClient
from backend.core.integrations.scrapecreators.client import KeyPool, ScrapeCreatorsClient
from backend.core.integrations.scrapecreators.gateway import ProviderGateway
from backend.core.integrations.scrapecreators.ledger import CreditLedger
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.integrations.scrapecreators.quota import QuotaCalculator
from backend.core.uploads.services import AudioStorage


@lru_cache(maxsize=1)
def campaign_service() -> CampaignService:
    """Build the campaign service once per process without making a network request."""
    return CampaignService(OllamaClient(settings.OLLAMA_BASE_URL, settings.OLLAMA_MODEL))


@lru_cache(maxsize=1)
def provider_gateway() -> ProviderGateway:
    """Build the provider gateway once per process; raise PROVIDER_NOT_CONFIGURED without keys."""
    keys = KeyPool(settings.SCRAPECREATORS_API_KEYS)
    calculator = QuotaCalculator(
        spend_limit=settings.CREDIT_SPEND_LIMIT,
        demo_reserve=settings.DEMO_CREDIT_RESERVE,
        manual_initial_credits=settings.PROVIDER_INITIAL_CREDITS,
    )
    return ProviderGateway(
        ScrapeCreatorsClient(keys),
        CreditLedger(keys, calculator),
        ResponseParser(),
        cache_ttl=timedelta(seconds=settings.CACHE_TTL_SECONDS),
    )


@lru_cache(maxsize=8)
def audio_storage(root: Path) -> AudioStorage:
    """Reuse a storage service for each configured filesystem root."""
    return AudioStorage(root)
