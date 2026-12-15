"""
Deep coverage for service_bus, webhook_controller security paths,
content_controller additional paths, and users_controller additional routes.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.support.mongomock_async import AsyncMongoMockClient

# ---------------------------------------------------------------------------
# ServiceBusProvider — methods with handle=None (no Azure)
# ---------------------------------------------------------------------------


class TestServiceBusProviderNullHandles:
    def _make_provider(self):
        from app.providers.service_bus import ServiceBusProvider

        p = ServiceBusProvider.__new__(ServiceBusProvider)
        p._call_webhook = None
        p._dtmf_input = None
        p._call_event = None
        p._sync_jobs = None
        p._initialized = True
        return p

    @pytest.mark.asyncio
    async def test_send_dtmf_input_null_handle_returns_false(self) -> None:
        p = self._make_provider()
        p._dtmf_input = None
        result = await p.send_dtmf_input({"call_id": "conv-1", "digits": "5"})
        assert result is False

    def test_dtmf_input_queue_name_property(self) -> None:
        from app.platform.settings import Settings

        s = Settings(azure_service_bus_queue_name="myqueue")
        assert s.dtmf_input_queue_name == "dtmf_input_myqueue"

    @pytest.mark.asyncio
    async def test_send_dtmf_input_sends_to_dtmf_input_queue(self) -> None:
        from app.providers.service_bus import MessageType, QueueMessage, ServiceBusProvider

        p = ServiceBusProvider.__new__(ServiceBusProvider)
        p._call_webhook = None
        p._call_event = None
        p._sync_jobs = None
        sent: list[QueueMessage] = []

        class _FakeHandle:
            async def send(self, message: QueueMessage) -> bool:
                sent.append(message)
                return True

        p._dtmf_input = _FakeHandle()
        result = await p.send_dtmf_input({"conversation_uuid": "conv-1", "digits": "5"})
        assert result is True
        assert sent[0].type == MessageType.DTMF_INPUT

    @pytest.mark.asyncio
    async def test_receive_messages_null_handle_returns_empty(self) -> None:
        p = self._make_provider()
        with patch("app.providers.service_bus.asyncio.sleep", new=AsyncMock()) as sleep:
            result = await p.receive_messages("call_webhook", wait_seconds=2)
        assert result == []
        sleep.assert_awaited_once_with(2)

    @pytest.mark.asyncio
    async def test_receive_messages_null_handle_yields(self) -> None:
        p = self._make_provider()
        loop = asyncio.get_running_loop()
        start = loop.time()
        assert await p.receive_messages("call_webhook", wait_seconds=0.1) == []
        assert loop.time() - start >= 0.05

    @pytest.mark.asyncio
    async def test_complete_message_null_handle_returns_false(self) -> None:
        from app.providers.service_bus import MessageType, QueueMessage
        p = self._make_provider()
        msg = QueueMessage(type=MessageType.CALL_WEBHOOK, payload={})
        result = await p.complete_message("call_webhook", msg)
        assert result is False

    @pytest.mark.asyncio
    async def test_abandon_message_null_handle_returns_false(self) -> None:
        from app.providers.service_bus import MessageType, QueueMessage
        p = self._make_provider()
        msg = QueueMessage(type=MessageType.CALL_EVENT, payload={})
        result = await p.abandon_message("call_event", msg)
        assert result is False

    @pytest.mark.asyncio
    async def test_dead_letter_message_null_handle_returns_false(self) -> None:
        from app.providers.service_bus import MessageType, QueueMessage
        p = self._make_provider()
        msg = QueueMessage(type=MessageType.CALL_EVENT, payload={})
        result = await p.dead_letter_message("call_event", msg, "test reason")
        assert result is False

    @pytest.mark.asyncio
    async def test_send_call_webhook_null_handle_returns_false(self) -> None:
        p = self._make_provider()
        result = await p.send_call_webhook({"phone_number": "+111"})
        assert result is False

    @pytest.mark.asyncio
    async def test_send_call_event_null_handle_returns_false(self) -> None:
        p = self._make_provider()
        result = await p.send_call_event({"status": "completed"})
        assert result is False

    @pytest.mark.asyncio
    async def test_send_sync_job_null_handle_returns_false(self) -> None:
        p = self._make_provider()
        result = await p.send_sync_job({"job_id": "j1", "tenant_id": "t1"})
        assert result is False

    def test_get_handle_returns_none_for_unknown_queue(self) -> None:
        p = self._make_provider()
        result = p._get_handle("nonexistent_queue_xyz")
        assert result is None

    def test_get_handle_call_webhook(self) -> None:
        p = self._make_provider()
        result = p._get_handle("call_webhook")
        assert result is None  # None because handle was set to None

    @pytest.mark.asyncio
    async def test_already_initialized_warn_and_return(self) -> None:
        from app.providers.service_bus import ServiceBusProvider

        mock_settings = MagicMock()
        mock_settings.azure_service_bus_connection_string = ""

        p = ServiceBusProvider.__new__(ServiceBusProvider)
        p._call_webhook = None
        p._dtmf_input = None
        p._call_event = None
        p._initialized = True
        p._init_lock = asyncio.Lock()

        with patch("app.platform.settings.get_settings", return_value=mock_settings):
            # Already initialized — should just warn and return
            await p.initialize()
        assert p._initialized is True

    @pytest.mark.asyncio
    async def test_concurrent_initialize_runs_once(self) -> None:
        from app.providers.service_bus import ServiceBusProvider

        p = ServiceBusProvider()
        p._do_initialize = AsyncMock(side_effect=lambda: setattr(p, "_initialized", True))

        await asyncio.gather(p.initialize(), p.initialize())

        p._do_initialize.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_failed_initialize_closes_handles_and_assigns_none(self) -> None:
        from app.providers.service_bus import ServiceBusProvider

        mock_settings = MagicMock()
        mock_settings.queue_provider = "azure_service_bus"
        mock_settings.azure_service_bus_connection_string = "Endpoint=sb://x"
        p = ServiceBusProvider()

        with (
            patch("app.platform.settings.get_settings", return_value=mock_settings),
            patch(
                "app.providers.azure_service_bus_queue._AzureQueueHandle.initialize",
                new=AsyncMock(side_effect=RuntimeError("boom")),
            ),
            patch("app.providers.azure_service_bus_queue._AzureQueueHandle.close", new=AsyncMock()) as close,
            pytest.raises(RuntimeError, match="boom"),
        ):
            await p.initialize()

        assert close.await_count == 4
        assert p._call_webhook is None
        assert p._initialized is False


# ---------------------------------------------------------------------------
# _AzureQueueHandle — unit tests with mock client
# ---------------------------------------------------------------------------


class TestAzureQueueHandle:
    def _make_handle(self, queue_name="test_queue"):
        from app.providers.azure_service_bus_queue import _AzureQueueHandle

        handle = _AzureQueueHandle.__new__(_AzureQueueHandle)
        handle.connection_string = "test-conn-str"
        handle.queue_name = queue_name
        handle._client = MagicMock()
        handle._receiver = AsyncMock()
        handle._message_map = {}
        return handle

    @pytest.mark.asyncio
    async def test_complete_message_not_in_map_returns_false(self) -> None:
        from app.providers.service_bus import MessageType, QueueMessage

        handle = self._make_handle()
        msg = QueueMessage(type=MessageType.CALL_WEBHOOK, payload={})
        result = await handle.complete(msg)
        assert result is False

    @pytest.mark.asyncio
    async def test_abandon_message_not_in_map_returns_false(self) -> None:
        from app.providers.service_bus import MessageType, QueueMessage

        handle = self._make_handle()
        msg = QueueMessage(type=MessageType.CALL_WEBHOOK, payload={})
        result = await handle.abandon(msg)
        assert result is False

    @pytest.mark.asyncio
    async def test_dead_letter_not_in_map_returns_false(self) -> None:
        from app.providers.service_bus import MessageType, QueueMessage

        handle = self._make_handle()
        msg = QueueMessage(type=MessageType.CALL_WEBHOOK, payload={})
        result = await handle.dead_letter(msg, "reason")
        assert result is False

    @pytest.mark.asyncio
    async def test_complete_message_in_map_success(self) -> None:
        from app.providers.service_bus import MessageType, QueueMessage

        handle = self._make_handle()
        msg = QueueMessage(type=MessageType.CALL_WEBHOOK, payload={})
        raw_mock = MagicMock()
        handle._message_map[msg.message_id] = raw_mock
        handle._receiver.complete_message = AsyncMock()

        result = await handle.complete(msg)
        assert result is True
        handle._receiver.complete_message.assert_called_once_with(raw_mock)

    @pytest.mark.asyncio
    async def test_abandon_message_in_map_success(self) -> None:
        from app.providers.service_bus import MessageType, QueueMessage

        handle = self._make_handle()
        msg = QueueMessage(type=MessageType.CALL_EVENT, payload={})
        raw_mock = MagicMock()
        handle._message_map[msg.message_id] = raw_mock
        handle._receiver.abandon_message = AsyncMock()

        result = await handle.abandon(msg)
        assert result is True

    @pytest.mark.asyncio
    async def test_receive_returns_empty_on_exception(self) -> None:

        handle = self._make_handle()
        handle._receiver.receive_messages = AsyncMock(side_effect=Exception("recv failed"))

        result = await handle.receive()
        assert result == []

    @pytest.mark.asyncio
    async def test_close_handle_no_error(self) -> None:
        handle = self._make_handle()
        handle._receiver.__aexit__ = AsyncMock()
        handle._client.close = AsyncMock()

        await handle.close()  # Should not raise

    @pytest.mark.asyncio
    async def test_receive_reconnects_after_fatal_error(self) -> None:
        pytest.importorskip("azure.servicebus.aio")
        handle = self._make_handle()
        handle._message_map["stale-id"] = MagicMock()
        old_receiver = handle._receiver
        old_receiver.receive_messages = AsyncMock(
            side_effect=AttributeError(
                "'NoneType' object has no attribute 'create_receiver_link'"
            )
        )
        old_receiver.__aexit__ = AsyncMock()
        old_client = handle._client
        old_client.close = AsyncMock()

        new_client = MagicMock()
        new_receiver = AsyncMock()
        new_client.get_queue_receiver = MagicMock(return_value=new_receiver)

        with patch("azure.servicebus.aio.ServiceBusClient") as mock_sb_client_cls:
            mock_sb_client_cls.from_connection_string = MagicMock(return_value=new_client)
            result = await handle.receive()

        assert result == []
        old_receiver.__aexit__.assert_called_once()
        old_client.close.assert_called_once()
        new_receiver.__aenter__.assert_called_once()
        assert handle._receiver is new_receiver
        assert handle._client is new_client
        assert handle._message_map == {}


# ---------------------------------------------------------------------------
# Webhook controller — via HTTP integration
# ---------------------------------------------------------------------------


class TestWebhookControllerDeep:
    @pytest.fixture
    def client_and_db(self):
        import os
        os.environ.setdefault("SECRET_KEY", "test-secret-key-for-integration-tests-32ch")
        os.environ.setdefault("APP_MODE", "api")
        return None

    @pytest.mark.asyncio
    async def test_answer_endpoint_public(self) -> None:
        from httpx import ASGITransport, AsyncClient

        from app.main import app
        from app.platform.auth.dependencies import get_db

        client = AsyncMongoMockClient()
        db = client["test_wh_deep"]

        async def _override_db():
            yield db

        app.dependency_overrides[get_db] = _override_db
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get("/answer")
        app.dependency_overrides.clear()
        assert resp.status_code in (200, 204, 422)

    @pytest.mark.asyncio
    async def test_event_endpoint_completed_status(self) -> None:
        from httpx import ASGITransport, AsyncClient

        from app.main import app
        from app.platform.auth.dependencies import get_db

        client = AsyncMongoMockClient()
        db = client["test_wh_event"]

        async def _override_db():
            yield db

        app.dependency_overrides[get_db] = _override_db
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.post("/event", json={
                "status": "completed",
                "uuid": "leg-uuid-1",
                "conversation_uuid": "conv-uuid-1",
                "to": "+111",
                "from": "+222",
                "direction": "outbound",
            })
        app.dependency_overrides.clear()
        assert resp.status_code in (200, 204, 422)

    @pytest.mark.asyncio
    async def test_event_endpoint_answered_status(self) -> None:
        from httpx import ASGITransport, AsyncClient

        from app.main import app
        from app.platform.auth.dependencies import get_db

        client = AsyncMongoMockClient()
        db = client["test_wh_answered"]

        async def _override_db():
            yield db

        app.dependency_overrides[get_db] = _override_db
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.post("/event", json={
                "status": "answered",
                "uuid": "leg-uuid-2",
                "conversation_uuid": "conv-uuid-2",
                "to": "+333",
                "from": "+444",
                "direction": "inbound",
            })
        app.dependency_overrides.clear()
        assert resp.status_code in (200, 204, 422)

    @pytest.mark.asyncio
    async def test_dtmf_webhook_no_auth_404_or_200(self) -> None:
        from httpx import ASGITransport, AsyncClient

        from app.main import app
        from app.platform.auth.dependencies import get_db

        client = AsyncMongoMockClient()
        db = client["test_wh_dtmf"]

        async def _override_db():
            yield db

        app.dependency_overrides[get_db] = _override_db
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.post("/input", json={
                "dtmf": {"digits": "1"},
                "uuid": "leg-uuid-3",
            })
        app.dependency_overrides.clear()
        assert resp.status_code in (200, 204, 404, 422)

    @pytest.mark.asyncio
    async def test_dtmf_webhook_passes_deterministic_dedup_message_id(self) -> None:
        """/input must derive a deterministic message_id from
        (conversation_uuid, leg uuid, digits, timestamp) so retried/duplicate
        DTMF deliveries from Vonage are deduped by Service Bus, not enqueued
        as distinct messages."""
        from fastapi import BackgroundTasks

        import app.controllers.ivr_webhook_controller as controller
        from app.providers.service_bus import service_bus_provider

        payload = {
            "dtmf": {"digits": "5", "timed_out": False},
            "conversation_uuid": "conv-dedup-1",
            "uuid": "leg-dedup-1",
            "timestamp": "2026-01-01T00:00:00Z",
        }

        request = MagicMock()
        request.json = AsyncMock(return_value=payload)

        db = AsyncMongoMockClient()["test_dtmf_dedup"]
        await db["ongoingIVRState"].insert_one({"_id": "leg-dedup-1", "version": 1})
        with (
            patch.object(controller, "get_database", return_value=db),
            patch.object(controller, "DTMF_BRIDGE_WAIT_SECONDS", 0.02),
            patch.object(controller, "DTMF_BRIDGE_POLL_INTERVAL_SECONDS", 0.01),
            patch.object(
                service_bus_provider, "send_dtmf_input", AsyncMock(return_value=True)
            ) as mock_send,
        ):
            await controller.ivr_dtmf_webhook(request, BackgroundTasks())

            assert mock_send.await_count == 1
            _, kwargs = mock_send.call_args
            assert kwargs["message_id"] == "dtmf:conv-dedup-1:leg-dedup-1:5:2026-01-01T00:00:00Z"

            request2 = MagicMock()
            request2.json = AsyncMock(return_value=payload)
            with patch.object(
                service_bus_provider, "send_dtmf_input", AsyncMock(return_value=True)
            ) as mock_send2:
                await controller.ivr_dtmf_webhook(request2, BackgroundTasks())
            _, kwargs2 = mock_send2.call_args
            assert kwargs2["message_id"] == kwargs["message_id"]

    @pytest.mark.asyncio
    async def test_dtmf_webhook_returns_placeholder_with_widened_timeout(self) -> None:
        """On successful enqueue, /input must respond with the placeholder NCCO
        whose input action carries the widened timeOut (20s)."""
        from fastapi import BackgroundTasks

        import app.controllers.ivr_webhook_controller as controller
        from app.providers.service_bus import service_bus_provider

        payload = {
            "dtmf": {"digits": "3", "timed_out": False},
            "conversation_uuid": "conv-ncco-1",
            "uuid": "leg-ncco-1",
            "timestamp": "2026-01-01T00:00:00Z",
        }
        request = MagicMock()
        request.json = AsyncMock(return_value=payload)

        db = AsyncMongoMockClient()["test_dtmf_placeholder"]
        await db["ongoingIVRState"].insert_one({"_id": "leg-ncco-1", "version": 1})
        with (
            patch.object(controller, "get_database", return_value=db),
            patch.object(controller, "DTMF_BRIDGE_WAIT_SECONDS", 0.02),
            patch.object(controller, "DTMF_BRIDGE_POLL_INTERVAL_SECONDS", 0.01),
            patch.object(service_bus_provider, "send_dtmf_input", AsyncMock(return_value=True)),
        ):
            ncco = await controller.ivr_dtmf_webhook(request, BackgroundTasks())

        input_action = next(action for action in ncco if action.get("action") == "input")
        assert input_action["dtmf"]["timeOut"] == 20

    @pytest.mark.asyncio
    async def test_dtmf_webhook_returns_claimed_ncco_fast_path(self) -> None:
        import asyncio

        from fastapi import BackgroundTasks

        import app.controllers.ivr_webhook_controller as controller
        from app.providers.service_bus import service_bus_provider
        from app.repositories.ivr_repository import IVRRepository

        payload = {
            "dtmf": {"digits": "7", "timed_out": False},
            "conversation_uuid": "conv-fast-1",
            "uuid": "leg-fast-1",
            "timestamp": "2026-01-01T00:00:00Z",
        }
        request = MagicMock()
        request.json = AsyncMock(return_value=payload)
        message_id = "dtmf:conv-fast-1:leg-fast-1:7:2026-01-01T00:00:00Z"
        claimed_ncco = [{"action": "talk", "text": "claimed"}]

        db = AsyncMongoMockClient()["test_dtmf_fast_path"]
        await db["ongoingIVRState"].insert_one({"_id": "leg-fast-1", "version": 1})

        async def claim_after_delay() -> None:
            await asyncio.sleep(0.01)
            await IVRRepository(db).try_claim_dtmf_result(
                "leg-fast-1", message_id, claimed_ncco, False
            )

        with (
            patch.object(controller, "get_database", return_value=db),
            patch.object(controller, "DTMF_BRIDGE_WAIT_SECONDS", 0.2),
            patch.object(controller, "DTMF_BRIDGE_POLL_INTERVAL_SECONDS", 0.01),
            patch.object(service_bus_provider, "send_dtmf_input", AsyncMock(return_value=True)),
        ):
            claim_task = asyncio.create_task(claim_after_delay())
            ncco = await controller.ivr_dtmf_webhook(request, BackgroundTasks())
            await claim_task

        assert ncco == claimed_ncco


class TestIVRRepositoryDtmfBridge:
    @pytest.mark.asyncio
    async def test_try_claim_dtmf_result_second_claim_returns_false(self) -> None:
        from app.repositories.ivr_repository import IVRRepository

        db = AsyncMongoMockClient()["test_dtmf_claim_once"]
        await db["ongoingIVRState"].insert_one({"_id": "leg-claim-1", "version": 1})
        repo = IVRRepository(db)
        await repo.set_dtmf_waiting("leg-claim-1", "msg-1")

        first = await repo.try_claim_dtmf_result("leg-claim-1", "msg-1", [{"action": "talk"}], False)
        second = await repo.try_claim_dtmf_result("leg-claim-1", "msg-1", [{"action": "talk"}], False)

        assert first is True
        assert second is False

    @pytest.mark.asyncio
    async def test_is_dtmf_duplicate_true_after_record_dtmf_processed(self) -> None:
        from app.repositories.ivr_repository import IVRRepository

        db = AsyncMongoMockClient()["test_dtmf_dup_processed"]
        await db["ongoingIVRState"].insert_one({"_id": "leg-dup-1", "version": 1})
        repo = IVRRepository(db)

        assert await repo.is_dtmf_duplicate("leg-dup-1", "msg-2") is False

        await repo.record_dtmf_processed("leg-dup-1", "msg-2")

        assert await repo.is_dtmf_duplicate("leg-dup-1", "msg-2") is True


# ---------------------------------------------------------------------------
# Conference service — update_state method
# ---------------------------------------------------------------------------


class TestConferenceCallUpdateState:
    def _make_conf(self):
        from app.services.conference_service import ConferenceCall

        comm = MagicMock()
        conn = MagicMock()
        conn.send_message_to_client = AsyncMock()
        storage = MagicMock()
        storage.save_state = AsyncMock()
        cc = ConferenceCall(
            conf_id="update_conf1",
            communication_api=comm,
            connection_manager=conn,
            storage_manager=storage,
        )
        cc.redis_store = None  # disable redis
        return cc

    @pytest.mark.asyncio
    async def test_update_state_calls_storage(self) -> None:
        cc = self._make_conf()
        await cc.update_state()
        cc.storage_manager.save_state.assert_called_once()

    @pytest.mark.asyncio
    async def test_update_state_propagates_storage_error(self) -> None:
        cc = self._make_conf()
        cc.storage_manager.save_state = AsyncMock(side_effect=Exception("db error"))
        # update_state propagates exceptions
        with pytest.raises(Exception, match="db error"):
            await cc.update_state()

    @pytest.mark.asyncio
    async def test_finalize_capture_session_none(self) -> None:
        cc = self._make_conf()
        cc._capture_session = None
        result = await cc.finalize_capture_session()
        assert result is None

    @pytest.mark.asyncio
    async def test_finalize_capture_session_calls_finalize(self) -> None:
        cc = self._make_conf()
        mock_session = MagicMock()
        mock_session.finalize = AsyncMock(return_value="https://blob.example.com/audio.wav")
        cc._capture_session = mock_session

        result = await cc.finalize_capture_session()
        assert result == "https://blob.example.com/audio.wav"
        assert cc._capture_session is None  # cleared after finalize

    def test_stop_remote_audio_relay_when_none(self) -> None:
        cc = self._make_conf()
        cc._remote_audio_task = None
        cc._remote_audio_queue = None
        cc.stop_remote_audio_relay()  # Should not raise

    def test_end_processing_when_no_task(self) -> None:
        cc = self._make_conf()
        cc.event_queue_processing_task = None
        cc.end_processing_conf_events_from_queue()  # Should not raise

    def test_log_capture_finalize_result_no_error(self) -> None:
        cc = self._make_conf()
        task = MagicMock()
        task.result = MagicMock(return_value="https://blob.url/audio.wav")
        cc._log_capture_finalize_result(task)  # Should not raise

    def test_log_capture_finalize_result_with_error(self) -> None:
        cc = self._make_conf()
        task = MagicMock()
        task.result = MagicMock(side_effect=Exception("finalize failed"))
        cc._log_capture_finalize_result(task)  # Should log, not raise
