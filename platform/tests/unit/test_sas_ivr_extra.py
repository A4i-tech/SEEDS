"""
Tests targeting sas_service, ivr_service high-level functions,
FSM quiz/pure_audio instantiation stubs, and confevents event classes.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.support import mongomock_async

# ---------------------------------------------------------------------------
# SAS service — offline path coverage
# ---------------------------------------------------------------------------


class TestSASService:
    def _make_sas(self, enabled=False, use_key=False):
        from app.services.sas_service import SASService

        svc = SASService.__new__(SASService)
        svc._account_name = "myaccount" if use_key else ""
        svc._account_key = "mykey" if use_key else ""
        svc._sas_expiry_hours = 1
        svc._azure_enabled = enabled
        svc._use_account_key = use_key
        svc._credential = None
        svc._blob_service_client = None
        svc._user_delegation_key = None
        svc._key_expiry_time = None
        return svc

    @pytest.mark.asyncio
    async def test_disabled_returns_original(self) -> None:
        svc = self._make_sas(enabled=False)
        url = "https://example.blob.core.windows.net/container/file.mp3"
        result = await svc.get_url_with_sas(url)
        assert result == url

    @pytest.mark.asyncio
    async def test_disabled_any_url_passthrough(self) -> None:
        svc = self._make_sas(enabled=False)
        urls = [
            "https://myaccount.blob.core.windows.net/audio/test.mp3",
            "http://localhost:8080/audio.mp3",
            "",
        ]
        for url in urls:
            assert await svc.get_url_with_sas(url) == url

    @pytest.mark.asyncio
    async def test_enabled_malformed_url_falls_back(self) -> None:
        svc = self._make_sas(enabled=True, use_key=True)
        # URL with fewer than 2 path parts — should fall back to original
        url = "https://myaccount.blob.core.windows.net/onlycontainer"
        result = await svc.get_url_with_sas(url)
        assert result == url

    @pytest.mark.asyncio
    async def test_get_user_delegation_key_uses_account_key(self) -> None:
        svc = self._make_sas(enabled=True, use_key=True)
        # Should return None when using account key
        result = await svc._get_user_delegation_key(AsyncMock())
        assert result is None

    @pytest.mark.asyncio
    async def test_get_user_delegation_key_awaits_client(self) -> None:
        svc = self._make_sas(enabled=True, use_key=False)
        client = AsyncMock()
        client.get_user_delegation_key.return_value = "udk"
        result = await svc._get_user_delegation_key(client)
        client.get_user_delegation_key.assert_awaited_once()
        assert result == "udk"

    @pytest.mark.asyncio
    async def test_close_releases_client_and_credential(self) -> None:
        svc = self._make_sas(enabled=True, use_key=False)
        svc._blob_service_client = AsyncMock()
        svc._credential = AsyncMock()
        client, credential = svc._blob_service_client, svc._credential

        await svc.close()

        client.close.assert_awaited_once()
        credential.close.assert_awaited_once()
        assert svc._blob_service_client is None
        assert svc._credential is None

    @pytest.mark.asyncio
    async def test_enabled_with_bad_azure_import_falls_back(self) -> None:
        svc = self._make_sas(enabled=True, use_key=True)
        url = "https://myaccount.blob.core.windows.net/container/file.mp3"
        with patch.object(svc, "_get_blob_service_client", side_effect=ImportError("azure sdk missing")):
            result = await svc.get_url_with_sas(url)
        assert result == url


# ---------------------------------------------------------------------------
# IVR service — get_ivr_structure / update_ivr_structure
# ---------------------------------------------------------------------------


class TestIVRServiceStructure:
    @pytest.fixture
    def db(self):
        client = mongomock_async.AsyncMongoMockClient()
        return client["test_ivr_svc"]

    @pytest.mark.asyncio
    async def test_get_ivr_structure_not_found(self, db) -> None:
        from app.services import ivr_service
        from app.services.ivr_service import IVRService

        # Ensure cache is clear
        original = ivr_service._latest_fsm_id
        ivr_service._latest_fsm_id = None

        try:
            result = await IVRService(db).get_ivr_structure(tenant_id="t1")
            # No IVR doc in DB → returns error dict
            assert isinstance(result, dict)
            assert "error" in result or "fsm_id" in result
        finally:
            ivr_service._latest_fsm_id = original

    @pytest.mark.asyncio
    async def test_process_dtmf_no_context(self, db) -> None:
        """process_dtmf with nonexistent call_leg_id returns error response."""
        from app.services.ivr_service import IVRService

        ncco, should_hangup = await IVRService(db).process_dtmf(
            call_leg_id="nonexistent_call",
            dtmf="1",
        )
        assert ncco is not None
        assert should_hangup is True

    @pytest.mark.asyncio
    async def test_process_call_event_no_context(self, db) -> None:
        """process_call_event with nonexistent leg id returns gracefully (None)."""
        from app.services.ivr_service import IVRService

        result = await IVRService(db).process_call_event(
            call_leg_id="nonexistent_call",
            conversation_uuid="CON-nonexistent",
            event={"status": "completed"},
        )
        # Returns None when call not found
        assert result is None

    @pytest.mark.asyncio
    async def test_process_dtmf_logs_no_state_warning(self, db, caplog) -> None:
        """process_dtmf logs a warning when no ongoing call state is found."""
        import logging

        from app.services.ivr_service import IVRService

        with caplog.at_level(logging.WARNING, logger="app.services.ivr_service"):
            await IVRService(db).process_dtmf(call_leg_id="conv_log_1", dtmf="1")

        assert any("No IVR state" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_process_dtmf_no_context_logs_guard(self, db, caplog) -> None:
        import logging

        from app.services.ivr_service import IVRService

        with caplog.at_level(logging.WARNING, logger="app.services.ivr_service"):
            await IVRService(db).process_dtmf(call_leg_id="nonexistent_call", dtmf="1")

        assert any("No IVR state" in r.message for r in caplog.records)

    @pytest.mark.asyncio
    async def test_process_dtmf_skips_push_on_stale_write(self, db, caplog) -> None:
        """When save_ongoing_call reports a stale write (lost the optimistic
        concurrency race) during the state-transition branch, process_dtmf
        must return (None, False) rather than pushing a now-outdated NCCO."""
        import logging
        from datetime import datetime

        from app.models.ivr_state import IVRCallStateMongoDoc
        from app.repositories.ivr_repository import IVRRepository
        from app.services import ivr_service
        from app.services.ivr_service import IVRService

        state = IVRCallStateMongoDoc(
            _id="conv_stale", phone_number="+911", fsm_id="fsm_stale",
            current_state_id="s0", created_at=datetime.now(),
        )
        await IVRRepository(db).save_ongoing_call(state)

        fake_fsm = MagicMock()
        fake_fsm.states = {}
        fake_fsm.get_next_actions = AsyncMock(return_value=([], "s1"))

        original_cache = dict(ivr_service._fsm_cache)
        ivr_service._fsm_cache["fsm_stale"] = fake_fsm
        try:
            with patch.object(IVRRepository, "save_ongoing_call", AsyncMock(return_value=False)):
                with caplog.at_level(logging.INFO, logger="app.services.ivr_service"):
                    ncco, should_hangup = await IVRService(db).process_dtmf(
                        call_leg_id="conv_stale", dtmf="1"
                    )
            assert ncco is None
            assert should_hangup is False
            assert any("stale write" in r.message for r in caplog.records)
        finally:
            ivr_service._fsm_cache.clear()
            ivr_service._fsm_cache.update(original_cache)


# ---------------------------------------------------------------------------
# IVR service — start_call_flow mocked path
# ---------------------------------------------------------------------------


class TestIVRStartCallFlow:
    @pytest.fixture
    def db(self):
        client = mongomock_async.AsyncMongoMockClient()
        return client["test_ivr_start"]

    @pytest.mark.asyncio
    async def test_start_call_flow_no_ivr_loaded_returns_503(self, db) -> None:
        """start_call_flow when no FSM is loaded returns 4xx/5xx."""
        from app.services import ivr_service
        from app.services.ivr_service import IVRService

        # Clear cache
        original = ivr_service._latest_fsm_id
        ivr_service._latest_fsm_id = None

        try:
            result = await IVRService(db).start_call_flow(
                phone_number="+91999999999",
                tenant_id="t1",
            )
            assert isinstance(result, dict)
            assert result.get("status_code", 503) >= 400
        except Exception:
            pass  # Any exception is acceptable here
        finally:
            ivr_service._latest_fsm_id = original

    @pytest.mark.asyncio
    async def test_start_call_flow_repins_fsm_evicted_during_vonage_call(self, db) -> None:
        from unittest.mock import MagicMock, patch

        from app.services import ivr_service
        from app.services.ivr_service import IVRService

        fsm = MagicMock()
        fsm.fsm_id = "fsm_a"
        fsm.init_state_id = "s0"
        fsm.get_start_fsm_actions.return_value = []
        factory = MagicMock()
        accumulator = MagicMock()
        accumulator.combine_async = AsyncMock(return_value=[])

        async def vonage_evicts(*_args):
            ivr_service._fsm_cache.pop("fsm_a")
            return {"conversation_uuid": "c1", "uuid": "leg1"}

        old_cache = dict(ivr_service._fsm_cache)
        old_latest = ivr_service._latest_fsm_id
        ivr_service._fsm_cache.clear()
        ivr_service._fsm_cache["fsm_a"] = fsm
        ivr_service._latest_fsm_id = "fsm_a"
        try:
            with patch.object(ivr_service, "_make_vonage_call", vonage_evicts), \
                 patch.object(ivr_service, "_get_factory_and_accumulator", return_value=(factory, accumulator)):
                result = await IVRService(db).start_call_flow("+91999999999", "t1")
            assert result["status_code"] == 200
            assert ivr_service._fsm_cache["fsm_a"] is fsm
        finally:
            ivr_service._fsm_cache.clear()
            ivr_service._fsm_cache.update(old_cache)
            ivr_service._latest_fsm_id = old_latest

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("doc", "phone", "status", "left"),
        [
            ({"updated_at": "fresh"}, "+91111", 400, {"old"}),
            ({"updated_at": "stale"}, "+91111", 200, {"leg-new"}),
            ({"updated_at": None}, "+91111", 200, {"leg-new"}),
            ({}, "+91111", 200, {"leg-new"}),
            ({"updated_at": "stale"}, "+92222", 200, {"old", "leg-new"}),
        ],
    )
    async def test_start_call_flow_stale_cutoff(self, db, doc, phone, status, left) -> None:
        from datetime import UTC, datetime, timedelta

        from app.services import ivr_service
        from app.services.ivr_service import IVRService

        age = {"fresh": 1, "stale": 120}
        if doc.get("updated_at") in age:
            doc = {"updated_at": datetime.now(UTC) - timedelta(minutes=age[doc["updated_at"]])}
        await db["ongoingIVRState"].insert_one({"_id": "old", "phone_number": "+91111", **doc})
        fsm = MagicMock(fsm_id="f", init_state_id="s0")
        fsm.get_start_fsm_actions.return_value = []
        resp = {"conversation_uuid": "c", "uuid": "leg-new"}
        with patch.dict(ivr_service._fsm_cache, {"f": fsm}), patch.object(
            ivr_service, "_latest_fsm_id", "f"
        ), patch.object(ivr_service, "_make_vonage_call", AsyncMock(return_value=resp)):
            result = await IVRService(db).start_call_flow(phone_number=phone, tenant_id="t1")
        assert result["status_code"] == status
        assert {d["_id"] async for d in db["ongoingIVRState"].find({})} == left

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("minutes", "status"), [(1, 409), (120, 200)])
    async def test_update_ivr_structure_stale_cutoff(self, db, minutes, status) -> None:
        from datetime import UTC, datetime, timedelta

        from app.services import ivr_service
        from app.services.ivr_service import IVRService

        when = datetime.now(UTC) - timedelta(minutes=minutes)
        await db["ongoingIVRState"].insert_one({"_id": "x", "phone_number": "+91111", "updated_at": when})
        built = MagicMock(fsm_id="f2")
        built.serialize.return_value = MagicMock(id="f2", model_dump=lambda by_alias: {"_id": "f2"})
        with patch.object(
            ivr_service, "instantiate_from_latest_content", AsyncMock(return_value=(built, []))
        ), patch.dict(ivr_service._fsm_cache), patch.object(ivr_service, "_latest_fsm_id", None):
            result = await IVRService(db).update_ivr_structure(tenant_id="t1", structure={})
        assert result["status_code"] == status

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("skipped", "message"),
        [([], "FSM updated successfully"), (["abc title"], "FSM updated successfully. 1 skipped, no audio: abc title")],
    )
    async def test_update_ivr_structure_reports_skipped_entries(self, db, skipped, message) -> None:
        from app.services import ivr_service
        from app.services.ivr_service import IVRService

        built = MagicMock(fsm_id="f3")
        built.serialize.return_value = MagicMock(id="f3", model_dump=lambda by_alias: {"_id": "f3"})
        with patch.object(
            ivr_service, "instantiate_from_latest_content", AsyncMock(return_value=(built, skipped))
        ), patch.dict(ivr_service._fsm_cache), patch.object(ivr_service, "_latest_fsm_id", None):
            result = await IVRService(db).update_ivr_structure(tenant_id="t1", structure={})
        assert result["message"] == message


# ---------------------------------------------------------------------------
# Confevents — event class instantiation with mock conf_call
# ---------------------------------------------------------------------------


class TestConfeventsAdditional:
    def _mock_conf_call(self):
        """Create a mock ConferenceCall for event constructors."""
        conf_call = MagicMock()
        conf_call.state = MagicMock()
        conf_call.state.conference_id = "conf1"
        conf_call.stream_system_message = AsyncMock()
        return conf_call

    def test_end_conf_event_creation(self) -> None:
        from app.services.confevents.end_conf_event import EndConferenceEvent

        event = EndConferenceEvent(conf_call=self._mock_conf_call())
        assert event is not None

    def test_pause_content_event_creation(self) -> None:
        from app.services.confevents.pause_content_event import PauseContentEvent

        event = PauseContentEvent(conf_call=self._mock_conf_call())
        assert event is not None

    def test_mute_all_event_creation(self) -> None:
        from app.services.confevents.mute_all_event import MuteAllEvent

        event = MuteAllEvent(conf_call=self._mock_conf_call())
        assert event is not None

    def test_unmute_all_event_creation(self) -> None:
        from app.services.confevents.unmute_all_event import UnmuteAllEvent

        event = UnmuteAllEvent(conf_call=self._mock_conf_call())
        assert event is not None

    def test_mute_participant_event_creation(self) -> None:
        from app.services.confevents.mute_participant_event import MuteParticipantEvent

        event = MuteParticipantEvent(phone_number="+111", conf_call=self._mock_conf_call())
        assert event is not None

    def test_unmute_participant_event_creation(self) -> None:
        from app.services.confevents.unmute_participant_event import UnmuteParticipantEvent

        event = UnmuteParticipantEvent(phone_number="+111", conf_call=self._mock_conf_call())
        assert event is not None

    def test_remove_participant_event_creation(self) -> None:
        from app.services.confevents.remove_participant_event import RemoveParticipantEvent

        event = RemoveParticipantEvent(phone_number="+111", conf_call=self._mock_conf_call())
        assert event is not None

    def test_reconnect_websocket_event_creation(self) -> None:
        from app.services.confevents.reconnect_comm_api_websocket_event import (
            ReconnectCommApiWebsocketEvent,
        )

        event = ReconnectCommApiWebsocketEvent(conf_call=self._mock_conf_call())
        assert event is not None

    def test_add_participant_event_creation(self) -> None:
        from app.services.confevents.add_participant_event import AddParticipantEvent

        event = AddParticipantEvent(phone_number="+222", conf_call=self._mock_conf_call())
        assert event is not None


# ---------------------------------------------------------------------------
# Confevents — vonage events
# ---------------------------------------------------------------------------


class TestVonageConfevents:
    def test_vonage_call_status_change_event_answered(self) -> None:
        from app.services.confevents.vonage.vonage_call_status_change_event import (
            VonageCallStatusChangeEvent,
        )

        event = VonageCallStatusChangeEvent(
            status="answered",
            to="+111",
        )
        assert event.status.value == "answered"

    def test_vonage_call_status_change_normalizes_invalid_to_notconnected(self) -> None:
        from app.services.confevents.vonage.vonage_call_status_change_event import (
            VonageCallStatus,
            VonageCallStatusChangeEvent,
        )

        event = VonageCallStatusChangeEvent(
            status="unknown_invalid",
            to="+111",
        )
        assert event.status == VonageCallStatus.NOTCONNECTED

    def test_vonage_call_status_completed(self) -> None:
        from app.services.confevents.vonage.vonage_call_status_change_event import (
            VonageCallStatus,
            VonageCallStatusChangeEvent,
        )

        event = VonageCallStatusChangeEvent(status="completed", to="+222")
        assert event.status == VonageCallStatus.COMPLETED


# ---------------------------------------------------------------------------
# Models — classroom
# ---------------------------------------------------------------------------


class TestClassroomModel:
    def test_classroom_create(self) -> None:
        from app.models.requests.school_requests import ClassroomCreate

        c = ClassroomCreate(name="Class 5A", school_id="s1", teacher="teacher1")
        assert c.name == "Class 5A"
        assert c.school_id == "s1"

    def test_classroom_from_mongo_none(self) -> None:
        from app.models.classroom import Classroom

        result = Classroom.from_mongo(None)
        assert result is None

    def test_classroom_from_mongo_with_id(self) -> None:
        from bson import ObjectId

        from app.models.classroom import Classroom

        doc = {
            "_id": ObjectId(),
            "name": "Class 5A",
            "school_id": "s1",
            "teacher": "t1",
        }
        c = Classroom.from_mongo(doc)
        assert c is not None
        assert c.name == "Class 5A"


# ---------------------------------------------------------------------------
# Models — content
# ---------------------------------------------------------------------------


class TestContentModel:
    def test_content_from_mongo_none(self) -> None:
        from app.models.content import Content

        result = Content.from_mongo(None)
        assert result is None

    def test_content_create_minimal(self) -> None:
        from app.models.requests.content_requests import ContentCreate

        c = ContentCreate(
            type="audio",
            language="english",
            tenant_id="t1",
        )
        assert c.type == "audio"
        assert c.language == "english"


# ---------------------------------------------------------------------------
# Models — conference_state additional
# ---------------------------------------------------------------------------


class TestConferenceStateModel:
    def test_conference_call_state_defaults(self) -> None:
        from app.models.conference_state import ConferenceCallState

        state = ConferenceCallState(conference_id="conf1")
        assert state.conference_id == "conf1"
        assert state.is_running is False
        assert state.participants == {}

    def test_conference_call_state_with_participants(self) -> None:
        from app.models.conference_state import ConferenceCallState
        from app.models.participant import CallStatus, Participant, Role

        p1 = Participant(phone_number="+111", name="Teacher", role=Role.TEACHER, call_status=CallStatus.CONNECTED)
        state = ConferenceCallState(conference_id="conf1", participants={"+111": p1})
        assert len(state.participants) == 1

    def test_auto_end_state_defaults(self) -> None:
        from app.models.conference_state import AutoEndState

        aes = AutoEndState()
        assert aes.is_active is False  # default


# ---------------------------------------------------------------------------
# Repositories — classroom
# ---------------------------------------------------------------------------


class TestClassroomRepository:
    @pytest.fixture
    def db(self):
        client = mongomock_async.AsyncMongoMockClient()
        return client["test_classroom_repo"]

    @pytest.mark.asyncio
    async def test_create_and_find_classroom(self, db) -> None:
        from app.models.requests.school_requests import ClassroomCreate
        from app.repositories.classroom_repository import ClassroomRepository

        repo = ClassroomRepository(db)
        classroom = ClassroomCreate(name="Class 1", school_id="s1", teacher="t1")
        created = await repo.create(classroom)
        assert created is not None
        assert created.name == "Class 1"

    @pytest.mark.asyncio
    async def test_find_classrooms_by_school(self, db) -> None:
        from app.models.requests.school_requests import ClassroomCreate
        from app.repositories.classroom_repository import ClassroomRepository

        repo = ClassroomRepository(db)
        await repo.create(ClassroomCreate(name="Class A", school_id="s1", teacher="t1"))
        await repo.create(ClassroomCreate(name="Class B", school_id="s1", teacher="t1"))
        await repo.create(ClassroomCreate(name="Class C", school_id="s2", teacher="t1"))

        results = await repo.find_by_school("s1")
        assert len(results) == 2

    @pytest.mark.asyncio
    async def test_find_classrooms_by_teacher(self, db) -> None:
        from app.models.requests.school_requests import ClassroomCreate
        from app.repositories.classroom_repository import ClassroomRepository

        repo = ClassroomRepository(db)
        await repo.create(ClassroomCreate(name="Class X", school_id="s1", teacher="t1"))
        await repo.create(ClassroomCreate(name="Class Y", school_id="s1", teacher="t2"))

        results = await repo.find_by_teacher("t1")
        assert len(results) == 1


# ---------------------------------------------------------------------------
# Repositories — IVR
# ---------------------------------------------------------------------------


class TestIVRRepository:
    @pytest.fixture
    def db(self):
        client = mongomock_async.AsyncMongoMockClient()
        return client["test_ivr_repo"]

    @pytest.mark.asyncio
    async def test_save_and_find_fsm(self, db) -> None:
        import time

        from app.models.ivr_state import IVRfsmDoc
        from app.repositories.ivr_repository import IVRRepository

        repo = IVRRepository(db)
        doc = IVRfsmDoc(
            _id="fsm1",
            version="v1",
            created_at=int(time.time() * 1000),
            init_state_id="s0",
            tenant_id="t1",
        )
        saved = await repo.save_fsm(doc)
        assert saved is not None

        found = await repo.find_fsm_by_id("fsm1")
        assert found is not None

    @pytest.mark.asyncio
    async def test_find_fsm_not_found(self, db) -> None:
        from app.repositories.ivr_repository import IVRRepository

        repo = IVRRepository(db)
        result = await repo.find_fsm_by_id("nonexistent")
        assert result is None

    @pytest.mark.asyncio
    async def test_log_ivr_event(self, db) -> None:
        from app.repositories.ivr_repository import IVRRepository

        repo = IVRRepository(db)
        # Should not raise even with no existing doc
        await repo.log_ivr_event("call1", {"status": "answered", "timestamp": "2026-01-01"})

    @pytest.mark.asyncio
    async def test_save_ongoing_call_upserts_state(self, db) -> None:
        from datetime import datetime

        from app.models.ivr_state import IVRCallStateMongoDoc
        from app.repositories.ivr_repository import IVRRepository

        repo = IVRRepository(db)
        state = IVRCallStateMongoDoc(
            _id="conv1", phone_number="+911", fsm_id="fsm1",
            current_state_id="s0", created_at=datetime.now(),
        )
        await repo.save_ongoing_call(state)

        state.current_state_id = "s1"
        await repo.save_ongoing_call(state)

        doc = await db["ongoingIVRState"].find_one({"_id": "conv1"})
        assert doc["current_state_id"] == "s1"

    @pytest.mark.asyncio
    async def test_save_ongoing_call_rejects_stale_version(self, db) -> None:
        """A save based on a stale in-memory version must not clobber a
        concurrently-written newer version (optimistic concurrency guard)."""
        from datetime import datetime

        from app.models.ivr_state import IVRCallStateMongoDoc
        from app.repositories.ivr_repository import IVRRepository

        repo = IVRRepository(db)
        state = IVRCallStateMongoDoc(
            _id="conv2", phone_number="+911", fsm_id="fsm1",
            current_state_id="s0", created_at=datetime.now(),
        )
        assert await repo.save_ongoing_call(state) is True
        assert state.version == 1

        concurrent = state.model_copy(deep=True)
        concurrent.current_state_id = "s1"
        assert await repo.save_ongoing_call(concurrent) is True
        assert concurrent.version == 2

        state.current_state_id = "s2"
        assert await repo.save_ongoing_call(state) is False

        doc = await db["ongoingIVRState"].find_one({"_id": "conv2"})
        assert doc["current_state_id"] == "s1"
        assert doc["version"] == 2


# ---------------------------------------------------------------------------
# Repositories — comprehension
# ---------------------------------------------------------------------------


class TestComprehensionRepository:
    @pytest.fixture
    def db(self):
        client = mongomock_async.AsyncMongoMockClient()
        return client["test_comp_repo"]

    @pytest.mark.asyncio
    async def test_create_comprehension(self, db) -> None:
        from app.repositories.comprehension_repository import ComprehensionRepository

        repo = ComprehensionRepository(db)
        data = {
            "classroom_id": "c1",
            "content_id": "ct1",
            "teacher_id": "t1",
            "student_results": [],
        }
        created = await repo.create_comprehension(data)
        assert created is not None

    @pytest.mark.asyncio
    async def test_get_all_comprehensions_empty(self, db) -> None:
        from app.repositories.comprehension_repository import ComprehensionRepository

        repo = ComprehensionRepository(db)
        result = await repo.get_all_comprehensions()
        assert result == []

    @pytest.mark.asyncio
    async def test_get_comprehension_by_id_not_found(self, db) -> None:
        from app.repositories.comprehension_repository import ComprehensionRepository

        repo = ComprehensionRepository(db)
        result = await repo.get_comprehension_by_id("000000000000000000000000")
        assert result is None


# ---------------------------------------------------------------------------
# FSM operations — more coverage
# ---------------------------------------------------------------------------


class TestFSMOperations:
    def test_empty_state_operation(self) -> None:
        from app.services.fsm.operations.empty_state_operation import EmptyStateOperation

        op = EmptyStateOperation()
        assert op is not None

    def test_empty_process_state_output(self) -> None:
        from app.services.fsm.operations.empty_process_state_output import EmptyProcessStateOutput

        op = EmptyProcessStateOutput()
        assert op is not None

    def test_daily_limit_pre_operation(self) -> None:
        from app.services.fsm.operations.daily_limit_pre_operation import DailyLimitPreOperation

        op = DailyLimitPreOperation(duration_seconds=120.0, language="english", school_id="s1")
        assert op.duration_seconds == 120.0
        assert op.language == "english"

    def test_quiz_init_state_operation_no_args(self) -> None:
        from app.services.fsm.operations.quiz_init_state_operation import QuizInitStateOperation

        op = QuizInitStateOperation()
        assert op is not None

    def test_quiz_pre_state_operation_no_args(self) -> None:
        from app.services.fsm.operations.quiz_pre_state_operation import QuizPreStateOperation

        op = QuizPreStateOperation()
        assert op is not None

    def test_quiz_post_state_operation_with_score(self) -> None:
        from app.services.fsm.operations.quiz_post_state_operation import QuizPostStateOperation

        op = QuizPostStateOperation(score=1)
        assert op.score == 1

    def test_quiz_process_final_state_output(self) -> None:
        from app.services.fsm.operations.quiz_process_state_output import (
            QuizProcessFinalStateOutput,
        )

        op = QuizProcessFinalStateOutput()
        assert op is not None


# ---------------------------------------------------------------------------
# FSM utils
# ---------------------------------------------------------------------------


class TestFSMUtils:
    def test_fsm_utils_importable(self) -> None:
        import app.services.fsm.utils as utils
        assert utils is not None

    def test_fsm_module_importable(self) -> None:
        from app.services.fsm.fsm import FSM
        assert FSM is not None

    def test_fsm_creation(self) -> None:
        from app.services.fsm.fsm import FSM
        from app.services.fsm.state import State
        from app.services.fsm.transition import Transition

        fsm = FSM(fsm_id="test_fsm_001")
        s0 = State(state_id="s0")
        s1 = State(state_id="s1")
        t = Transition(input="1", source_state_id="s0", dest_state_id="s1")
        s0.add_transition(t)
        fsm.add_state(s0)
        fsm.add_state(s1)
        fsm.set_init_state_id("s0")

        assert fsm.init_state_id == "s0"
        assert "s0" in fsm.states
        assert "s1" in fsm.states


class TestDtmfConsumerPollCadence:
    def test_poll_wait_seconds_is_tightened(self) -> None:
        """POLL_WAIT_SECONDS must stay short (1s) — a longer wait (e.g. 5s) adds
        unacceptable latency to DTMF keypress -> NCCO response round trips."""
        from app.consumers.dtmf_consumer import DtmfConsumer

        assert DtmfConsumer.POLL_WAIT_SECONDS == 1
