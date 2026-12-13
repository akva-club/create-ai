"""Compose reusable application dependencies from validated runtime configuration."""

from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from django.conf import settings

from backend.core.campaigns.services import CampaignService
from backend.core.common.concurrency import ThreadedRunner
from backend.core.creators.discovery import DISCOVERY_WORKERS, CreatorDiscovery
from backend.core.creators.matches import MatchAssembler
from backend.core.creators.runs import SearchRunRecorder
from backend.core.creators.scoring import ContentScorer
from backend.core.intake.conversations import ConversationService
from backend.core.intake.services import IntakeService
from backend.core.integrations.claude import ClaudeClient
from backend.core.integrations.metadata import PublicSourceReader
from backend.core.integrations.ollama import CopyGenerator, OllamaClient
from backend.core.integrations.scrapecreators.account import CreditAccount
from backend.core.integrations.scrapecreators.calls import AccountedCaller
from backend.core.integrations.scrapecreators.client import ScrapeCreatorsClient
from backend.core.integrations.scrapecreators.gateway import ProviderGateway
from backend.core.integrations.scrapecreators.keys import KeyPool
from backend.core.integrations.scrapecreators.ledger import CreditLedger
from backend.core.integrations.scrapecreators.parsing import ResponseParser
from backend.core.integrations.scrapecreators.quota import QuotaCalculator
from backend.core.integrations.scrapecreators.snapshots import SnapshotStore
from backend.core.research.ideas import IdeaWriter
from backend.core.research.planning import MAX_QUERIES
from backend.core.research.runs import ResearchRunRecorder
from backend.core.research.services import IdeaResearch
from backend.core.uploads.services import AudioStorage
from backend.core.videos.jobs import VideoJobs
from backend.core.videos.lyrics import LyricsMatcher
from backend.core.videos.rendering import CardRenderer
from backend.core.videos.renders import VideoRenders
from backend.core.videos.songs import SongProcessor
from backend.core.videos.templates import VideoTemplates


@lru_cache(maxsize=1)
def copy_generator() -> CopyGenerator:
    """Share the configured generation client per process without making a network request."""
    if settings.LLM_PROVIDER == "claude":
        return ClaudeClient(settings.ANTHROPIC_API_KEY, settings.ANTHROPIC_MODEL)
    return OllamaClient(settings.OLLAMA_BASE_URL, settings.OLLAMA_MODEL)


@lru_cache(maxsize=1)
def source_parser() -> ResponseParser:
    """Reuse the source response parser across public intake and project snapshots."""
    return ResponseParser()


@lru_cache(maxsize=1)
def source_reader() -> PublicSourceReader:
    """Read explicit sources without requiring unused TikTok credentials."""
    return PublicSourceReader(provider_caller, source_parser())


@lru_cache(maxsize=1)
def intake_service() -> IntakeService:
    """Compose public task analysis."""
    return IntakeService(copy_generator(), source_reader())


@lru_cache(maxsize=1)
def conversation_service() -> ConversationService:
    """Compose account conversations over the shared intake turn."""
    return ConversationService(intake_service())


@lru_cache(maxsize=1)
def campaign_service() -> CampaignService:
    """Build the campaign service once per process without making a network request."""
    return CampaignService(copy_generator())


@lru_cache(maxsize=1)
def provider_keys() -> KeyPool:
    """Share one key pool per process so key retirement is seen everywhere."""
    return KeyPool(settings.SCRAPECREATORS_API_KEYS)


@lru_cache(maxsize=1)
def credit_ledger() -> CreditLedger:
    """Build the credit ledger with the configured spending policy."""
    calculator = QuotaCalculator(
        spend_limit=settings.CREDIT_SPEND_LIMIT,
        credit_reserve=settings.CREDIT_RESERVE,
        manual_initial_credits=settings.PROVIDER_INITIAL_CREDITS,
    )
    return CreditLedger(provider_keys(), calculator)


@lru_cache(maxsize=1)
def provider_caller() -> AccountedCaller:
    """Build the ledger-accounted provider caller."""
    return AccountedCaller(ScrapeCreatorsClient(), credit_ledger(), provider_keys())


@lru_cache(maxsize=1)
def credit_account() -> CreditAccount:
    """Build the provider credit account; raise PROVIDER_NOT_CONFIGURED without keys."""
    return CreditAccount(provider_caller(), credit_ledger(), provider_keys())


@lru_cache(maxsize=1)
def provider_gateway() -> ProviderGateway:
    """Build the provider gateway; raise PROVIDER_NOT_CONFIGURED without keys."""
    return ProviderGateway(
        provider_caller(),
        source_parser(),
        SnapshotStore(),
        cache_ttl=timedelta(seconds=settings.CACHE_TTL_SECONDS),
    )


@lru_cache(maxsize=1)
def creator_discovery() -> CreatorDiscovery:
    """Build creator discovery that enriches up to five candidates in parallel."""
    return CreatorDiscovery(
        provider_gateway(),
        credit_ledger(),
        SearchRunRecorder(credit_ledger()),
        MatchAssembler(ContentScorer()),
        ThreadedRunner(DISCOVERY_WORKERS),
    )


@lru_cache(maxsize=8)
def audio_storage(root: Path) -> AudioStorage:
    """Reuse a storage service for each configured filesystem root."""
    return AudioStorage(root)


@lru_cache(maxsize=1)
def idea_research() -> IdeaResearch:
    """Build idea research that fetches up to three query pages in parallel."""
    return IdeaResearch(
        provider_gateway(),
        credit_ledger(),
        ResearchRunRecorder(credit_ledger()),
        IdeaWriter(copy_generator()),
        ThreadedRunner(MAX_QUERIES),
    )


@lru_cache(maxsize=1)
def video_templates() -> VideoTemplates:
    """Build template generation over the configured generation client and job queue."""
    return VideoTemplates(copy_generator(), video_jobs())


@lru_cache(maxsize=1)
def video_renders() -> VideoRenders:
    """Build card rendering over ffmpeg, owned audio and the media root."""
    renderer = CardRenderer(
        settings.FFMPEG_PATH, Path(settings.VIDEO_FONT_PATH), settings.RENDER_TIMEOUT_SECONDS
    )
    root = Path(settings.MEDIA_ROOT)
    return VideoRenders(renderer, audio_storage(root), video_jobs(), root)


@lru_cache(maxsize=1)
def video_jobs() -> VideoJobs:
    """Build the GPU worker queue over owned audio storage and the media root."""
    root = Path(settings.MEDIA_ROOT)
    songs = SongProcessor(settings.FFMPEG_PATH, settings.RENDER_TIMEOUT_SECONDS)
    return VideoJobs(audio_storage(root), root, songs)


@lru_cache(maxsize=1)
def lyrics_matcher() -> LyricsMatcher:
    """Build the lyrics matcher over the shared generation client and worker queue."""
    return LyricsMatcher(copy_generator(), video_jobs())
