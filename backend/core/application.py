"""Compose reusable application dependencies from validated runtime configuration."""

from functools import lru_cache
from pathlib import Path

from django.conf import settings

from backend.core.campaigns.services import CampaignService
from backend.core.integrations.ollama import OllamaClient
from backend.core.uploads.services import AudioStorage


@lru_cache(maxsize=1)
def campaign_service() -> CampaignService:
    """Build the campaign service once per process without making a network request."""
    return CampaignService(OllamaClient(settings.OLLAMA_BASE_URL, settings.OLLAMA_MODEL))


@lru_cache(maxsize=8)
def audio_storage(root: Path) -> AudioStorage:
    """Reuse a storage service for each configured filesystem root."""
    return AudioStorage(root)
