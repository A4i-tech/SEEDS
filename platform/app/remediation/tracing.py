from __future__ import annotations

import logging
import os

from pydantic_ai import Agent
from pydantic_ai.embeddings import Embedder
from pydantic_ai.models.instrumented import InstrumentationSettings

from app.platform.settings import get_settings

logger = logging.getLogger(__name__)

_done = False
_CLOUD_HOST = "https://cloud.langfuse.com"


def setup_tracing() -> None:
    global _done
    settings = get_settings()
    if _done or not settings.langfuse:
        return
    for name in ("langfuse_public_key", "langfuse_secret_key"):
        if not getattr(settings, name):
            logger.warning("Tracing stays off. Set %s to enable Langfuse tracing.", name.upper())
            return
    try:
        from langfuse import Langfuse
    except ImportError:
        logger.warning("Tracing stays off. Install the langfuse package.")
        return
    host = settings.langfuse_host or os.environ.get("LANGFUSE_BASE_URL") or _CLOUD_HOST
    Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=host,
    )
    instrumentation = InstrumentationSettings(include_content=settings.langfuse_record_content)
    Agent.instrument_all(instrumentation)
    Embedder.instrument_all(instrumentation)
    logger.log(
        logging.INFO if host != _CLOUD_HOST else logging.WARNING,
        "Tracing enabled. Sending to %s. Prompt and page content recorded: %s",
        host,
        str(settings.langfuse_record_content).lower(),
    )
    _done = True


def record_scores(session_id: str, scores: dict[str, float], **metadata: str) -> None:
    if not _done:
        return
    from langfuse import get_client

    client = get_client()
    for name, value in scores.items():
        client.create_score(name=name, value=value, session_id=session_id, data_type="NUMERIC", metadata=metadata)
