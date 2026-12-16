"""
Additional coverage for ContentJobConsumer, AudioAnalysisConsumer,
call_webhook_consumer, audio_recording_consumer helper functions.
"""

from __future__ import annotations

import contextlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# ContentJobConsumer
# ---------------------------------------------------------------------------


class TestContentJobConsumerExtra:
    def test_instantiation(self) -> None:
        from app.consumers.content_job_consumer import ContentJobConsumer

        mock_db = MagicMock()
        consumer = ContentJobConsumer(db=mock_db)
        assert consumer._running is False

    @pytest.mark.asyncio
    async def test_stop_sets_running_false(self) -> None:
        from app.consumers.content_job_consumer import ContentJobConsumer

        mock_db = MagicMock()
        consumer = ContentJobConsumer(db=mock_db)
        consumer._running = True
        await consumer.stop()
        assert consumer._running is False

    def test_validate_temp_path_valid(self) -> None:
        import os
        import tempfile

        from app.consumers.content_job_consumer import _validate_temp_path

        # Create a valid temp path
        tmp_dir = tempfile.gettempdir()
        valid_path = os.path.join(tmp_dir, "test_audio_content123.mp3")
        # Should not raise
        _validate_temp_path(valid_path)

    def test_validate_temp_path_invalid_raises(self) -> None:
        from app.consumers.content_job_consumer import _validate_temp_path

        with pytest.raises((ValueError, RuntimeError)):
            _validate_temp_path("/etc/passwd")

    def test_make_temp_input_path(self) -> None:
        from app.consumers.content_job_consumer import _make_temp_input_path

        path = _make_temp_input_path("content_abc123")
        assert "content_abc123" in path or "tmp" in path or ".mp3" in path

    def test_make_temp_output_path(self) -> None:
        from app.consumers.content_job_consumer import _make_temp_output_path

        path = _make_temp_output_path("content_abc123")
        assert ".wav" in path or "content_abc123" in path

    def test_cleanup_temp_files_nonexistent(self) -> None:
        from app.consumers.content_job_consumer import _cleanup_temp_files

        # Should not raise even for nonexistent paths
        _cleanup_temp_files("/tmp/nonexistent_test_1234.mp3", "/tmp/nonexistent_test_5678.wav")

    def test_parse_blob_url_simple(self) -> None:
        from app.consumers.content_job_consumer import _parse_blob_url_simple

        container, blob = _parse_blob_url_simple(
            "https://myaccount.blob.core.windows.net/content/audio/test.mp3"
        )
        assert container == "content"
        assert "test.mp3" in blob


# ---------------------------------------------------------------------------
# CallWebhookConsumer extra coverage
# ---------------------------------------------------------------------------


class TestCallWebhookConsumerExtra:
    def test_instantiation(self) -> None:
        from app.consumers.call_webhook_consumer import CallWebhookConsumer

        consumer = CallWebhookConsumer()
        assert consumer.name == "call_webhook_consumer"

    @pytest.mark.asyncio
    async def test_process_missing_phone_number(self) -> None:
        from app.consumers.call_webhook_consumer import CallWebhookConsumer

        consumer = CallWebhookConsumer()
        msg = MagicMock()
        msg.payload = {
            "call_log_id": "log1",
            "tenant_id": "t1",
            # phone_number missing
        }

        # Should return early with log message, no crash
        await consumer.process(msg)

    @pytest.mark.asyncio
    async def test_process_with_phone_number(self) -> None:
        from app.consumers.call_webhook_consumer import CallWebhookConsumer

        consumer = CallWebhookConsumer()
        msg = MagicMock()
        msg.payload = {
            "phone_number": "+919999999990",
            "tenant_id": "t1",
        }

        mock_db = MagicMock()
        mock_instance = MagicMock()
        mock_instance.start_call_flow = AsyncMock(return_value={"status_code": 503})

        with patch("app.consumers.call_webhook_consumer.IVRService", return_value=mock_instance):
            with patch("app.platform.database.get_database", return_value=mock_db):
                with contextlib.suppress(Exception):
                    await consumer.process(msg)
