from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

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


@contextmanager
def trace_job(runner: Any, name: str) -> Iterator[None]:
    """Group one pipeline run into one trace, with one span for each step."""
    if not _done:
        yield
        return
    from langfuse import get_client

    client = get_client()
    for step in runner.steps:
        _trace_step(client, step, runner.step_descriptions.get(id(step)) or type(step).__name__)
    with client.start_as_current_observation(as_type="span", name=name):
        yield


def _trace_step(client: Any, step: Any, name: str) -> None:
    run = step.run

    async def traced(ctx: Any) -> Any:
        raised = None
        with client.start_as_current_observation(as_type="span", name=name) as span:
            try:
                result = await run(ctx)
                status, error = result.status.value, result.error
            except Exception as exc:
                raised, status, error = exc, "failure", str(exc)
            output = {"status": status}
            # Error text can hold page content.
            if error and get_settings().langfuse_record_content:
                output["error"] = error
            span.update(output=output, level="ERROR" if status == "failure" else "DEFAULT")
        # Raised outside the span, so OpenTelemetry does not record the error text.
        if raised:
            raise raised
        return result

    # omni_ingest has no step hook, and steps are pydantic models that reject assignment.
    object.__setattr__(step, "run", traced)
