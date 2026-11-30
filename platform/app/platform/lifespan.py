"""
Application lifespan: startup / shutdown hooks.

Startup:
  - Always:   init_database(), init conference_manager
  - consumer / all mode: start all consumers as asyncio background tasks
Shutdown:
  - Cancel & await all consumer tasks
  - close_database(), close conference_manager redis
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI

from app.platform.database import close_database, get_database, init_database
from app.platform.settings import get_settings
from app.providers.subodha_client import close_subodha_client
from app.services.content_aggregator_sync_jobs import get_sync_job_service

if TYPE_CHECKING:
    from app.services.conference_service import ConferenceCallManager

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Conference manager singleton accessor
# ---------------------------------------------------------------------------

_conference_manager: ConferenceCallManager | None = None


def get_conference_manager() -> ConferenceCallManager:
    """Return the active ConferenceCallManager singleton.

    Raises RuntimeError if called before lifespan startup.
    """
    if _conference_manager is None:
        raise RuntimeError("Conference manager is not initialized — call from lifespan startup")
    return _conference_manager


def _init_conference_manager() -> ConferenceCallManager:
    """Construct and return the ConferenceCallManager using platform settings."""
    global _conference_manager

    settings = get_settings()

    import base64

    from app.providers.smartphone_connection import (
        SmartphoneConnectionManagerFactory,  # noqa: PLC0415
    )
    from app.providers.vonage_api import VonageAPIProvider  # noqa: PLC0415
    from app.services.conference_service import ConferenceCallManager  # noqa: PLC0415

    # Decode base64 private key if set
    private_key_raw = settings.vonage_conference_application_private_key64
    private_key: str
    if not private_key_raw:
        raise RuntimeError(
            "Vonage conference private key is missing: environment variable "
            "VONAGE_CONFERENCE_APPLICATION_PRIVATE_KEY64 is not set, so no conference "
            "call can be placed. Set it in platform/.env to the base64-encoded PEM "
            "private key of the Vonage *conference* application (see "
            "platform/env.example). Note the pre-PR-#252 name "
            "VONAGE_APPLICATION_PRIVATE_KEY64 is no longer read — conference and IVR "
            "now have separate key pairs, so rename it and add "
            "VONAGE_IVR_APPLICATION_PRIVATE_KEY64 for the IVR application."
        )
    try:
        private_key = base64.b64decode(private_key_raw, validate=True).decode()
    except Exception:
        private_key = private_key_raw  # Already PEM, not base64
    if "BEGIN" not in private_key or "PRIVATE KEY" not in private_key:
        raise RuntimeError(
            "Vonage conference private key is not usable: the value of "
            "VONAGE_CONFERENCE_APPLICATION_PRIVATE_KEY64 did not decode to a PEM "
            "private key (no '-----BEGIN ... PRIVATE KEY-----' header found), so "
            "signing Vonage requests would fail with an unhelpful error later. "
            "Re-generate the value with: "
            "base64 -w0 private.key  (the private.key file downloaded from the "
            "Vonage conference application), and set it in platform/.env."
        )

    class _VonageAPIFactory:
        def create(self, conf_id: str, ws_url: str) -> VonageAPIProvider:
            return VonageAPIProvider(
                application_id=settings.vonage_conference_application_id,
                private_key=private_key,
                vonage_number=settings.vonage_number,
                conf_id=conf_id,
                ws_server_url=ws_url,
                events_webhook_url=settings.events_webhook_ep,
                call_timeout_seconds=settings.vonage_call_timeout_seconds,
            )

    class _NoopStorageManager:
        """Placeholder storage manager (MongoDB integration in future phase)."""

        async def save_state(self, conf_id: str, state: dict) -> None:
            pass

    _conference_manager = ConferenceCallManager(
        communication_api_factory=_VonageAPIFactory(),
        connection_manager_factory=SmartphoneConnectionManagerFactory(),
        storage_manager=_NoopStorageManager(),
        ws_base_url=settings.websocket_service_url,
    )
    logger.info("Conference manager initialized")
    return _conference_manager


def _make_consumer_tasks(conference_manager: Any) -> list[asyncio.Task]:  # type: ignore[type-arg]
    """
    Lazily import and start each consumer as an isolated asyncio task.
    Each consumer is wrapped in its own try/except so a single failed import
    or constructor does not prevent the remaining consumers from starting.
    """
    from app.platform.database import get_database  # noqa: PLC0415

    db = get_database()

    consumer_specs: list[tuple[str, Any]] = []

    try:
        from app.consumers.audio_recording_consumer import AudioRecordingConsumer  # noqa: PLC0415
        consumer_specs.append(("AudioRecordingConsumer", AudioRecordingConsumer()))
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialise AudioRecordingConsumer: %s", exc)

    try:
        from app.consumers.audio_analysis_consumer import AudioAnalysisConsumer  # noqa: PLC0415
        consumer_specs.append(("AudioAnalysisConsumer", AudioAnalysisConsumer(conference_manager=conference_manager)))
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialise AudioAnalysisConsumer: %s", exc)

    try:
        from app.consumers.call_event_consumer import CallEventConsumer  # noqa: PLC0415
        consumer_specs.append(("CallEventConsumer", CallEventConsumer()))
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialise CallEventConsumer: %s", exc)

    try:
        from app.consumers.dtmf_consumer import DtmfConsumer  # noqa: PLC0415
        consumer_specs.append(("DtmfConsumer", DtmfConsumer()))
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialise DtmfConsumer: %s", exc)

    try:
        from app.consumers.call_webhook_consumer import CallWebhookConsumer  # noqa: PLC0415
        consumer_specs.append(("CallWebhookConsumer", CallWebhookConsumer()))
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialise CallWebhookConsumer: %s", exc)

    try:
        from app.consumers.content_job_consumer import ContentJobConsumer  # noqa: PLC0415
        consumer_specs.append(("ContentJobConsumer", ContentJobConsumer(db)))
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialise ContentJobConsumer: %s", exc)

    try:
        from app.consumers.textbook_remediation_consumer import (
            TextbookRemediationConsumer,  # noqa: PLC0415
        )
        consumer_specs.extend(
            (f"TextbookRemediationConsumer-{n}", TextbookRemediationConsumer(db))
            for n in range(1, get_settings().remediation_workers + 1)
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialise TextbookRemediationConsumer: %s", exc)

    try:
        from app.consumers.sync_job_consumer import SyncJobConsumer  # noqa: PLC0415
        consumer_specs.append(("SyncJobConsumer", SyncJobConsumer(db)))
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to initialise SyncJobConsumer: %s", exc)

    tasks: list[asyncio.Task] = []  # type: ignore[type-arg]
    for name, consumer in consumer_specs:
        try:
            task = asyncio.create_task(consumer.run(), name=name)
            tasks.append(task)
            logger.info("Started consumer task: %s", name)
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to create task for %s: %s", name, exc)

    return tasks


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """FastAPI lifespan context manager."""
    settings = get_settings()

    # ------------------------------------------------------------------
    # STARTUP
    # ------------------------------------------------------------------
    await init_database()

    from app.repositories.content_aggregator_sync_job_repository import (  # noqa: PLC0415
        ContentAggregatorSyncJobRepository,
    )
    from app.repositories.content_job_repository import ContentJobRepository  # noqa: PLC0415
    from app.repositories.textbook_remediation_repository import (  # noqa: PLC0415
        TextbookRemediationRepository,
    )

    if settings.app_mode in ("consumer", "all"):
        reconciled = await TextbookRemediationRepository(get_database()).reconcile_interrupted_jobs()
        if reconciled:
            logger.info("Reconciled %d interrupted textbook remediation jobs", reconciled)

    from app.repositories.integration_client_repository import (  # noqa: PLC0415
        IntegrationClientRepository,
    )
    from app.repositories.integration_token_repository import (  # noqa: PLC0415
        IntegrationTokenRepository,
    )
    from app.repositories.translation_audit_repository import (  # noqa: PLC0415
        TranslationAuditRepository,
    )
    from app.repositories.translation_repository import TranslationRepository  # noqa: PLC0415
    from app.repositories.translation_rule_repository import (
        TranslationRuleRepository,
    )
    from app.repositories.translation_version_repository import (  # noqa: PLC0415
        TranslationVersionRepository,
    )
    from app.repositories.user_refresh_token_repository import (  # noqa: PLC0415
        UserRefreshTokenRepository,
    )
    from app.repositories.website_repository import WebsiteRepository  # noqa: PLC0415

    await WebsiteRepository.ensure_indexes(get_database())
    await TranslationRepository.ensure_indexes(get_database())
    await TranslationVersionRepository.ensure_indexes(get_database())
    await TranslationAuditRepository.ensure_indexes(get_database())
    await TranslationRuleRepository.ensure_indexes(get_database())
    await ContentAggregatorSyncJobRepository.ensure_indexes(get_database())
    await ContentJobRepository.ensure_indexes(get_database())
    await TextbookRemediationRepository.ensure_indexes(get_database())
    await IntegrationClientRepository.ensure_indexes(get_database())
    await UserRefreshTokenRepository.ensure_indexes(get_database())
    await IntegrationTokenRepository.ensure_indexes(get_database())

    # Init conference manager (available in all modes)
    try:
        conf_mgr = _init_conference_manager()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Conference manager init failed (non-fatal in test mode): %s", exc)
        conf_mgr = None  # type: ignore[assignment]

    from app.providers.service_bus import service_bus_provider  # noqa: PLC0415

    await service_bus_provider.initialize()

    consumer_tasks: list[asyncio.Task] = []  # type: ignore[type-arg]
    if settings.app_mode in ("consumer", "all"):
        reconciled = await get_sync_job_service(get_database()).reconcile_interrupted_jobs()
        if reconciled:
            logger.info("Reconciled %d interrupted content aggregator sync jobs", reconciled)
        try:
            consumer_tasks = _make_consumer_tasks(conf_mgr)
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to start consumers: %s", exc)
            raise

    app.state.consumer_tasks = consumer_tasks
    app.state.conference_manager = conf_mgr

    # Init websocket-service control channel (confv2server equivalent)
    ws_client = None
    if conf_mgr is not None:
        try:
            from app.providers.websocket_client import WebsocketClientProvider  # noqa: PLC0415
            ws_client = WebsocketClientProvider()
            await ws_client.initialize(conf_mgr)
        except Exception as exc:  # noqa: BLE001
            logger.warning("WebsocketClientProvider init failed (non-fatal): %s", exc)

    logger.info(
        "SEEDS Platform started (mode=%s, env=%s, version=%s)",
        settings.app_mode,
        settings.env,
        settings.version,
    )

    yield

    # ------------------------------------------------------------------
    # SHUTDOWN
    # ------------------------------------------------------------------
    if consumer_tasks:
        logger.info("Cancelling %d consumer task(s)…", len(consumer_tasks))
        for task in consumer_tasks:
            task.cancel()
        await asyncio.gather(*consumer_tasks, return_exceptions=True)
        logger.info("All consumer tasks stopped.")

    if ws_client is not None:
        try:
            await ws_client.close()
        except Exception as exc:
            logger.warning("WebsocketClientProvider close failed: %s", exc)

    await service_bus_provider.close()

    if conf_mgr is not None:
        try:
            await conf_mgr.close()
        except Exception as exc:
            logger.warning("Conference manager close failed: %s", exc)

    try:
        await close_subodha_client()
    except Exception as exc:
        logger.warning("Subodha client close failed: %s", exc)

    await close_database()
    logger.info("SEEDS Platform shut down.")
