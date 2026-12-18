
from __future__ import annotations

import asyncio
import base64
import logging
import os
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import vonage
from fastapi import Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.models.ivr_state import (
    ConversationRTCEventType,
    IVRCallStateMongoDoc,
    IVRCallStatus,
    IVRfsmDoc,
    UserAction,
)
from app.platform.auth.dependencies import get_db
from app.platform.settings import get_settings
from app.providers.vonage_actions.action_factory import VonageActionFactory
from app.providers.vonage_actions.connect_action import VonageConnectAction
from app.providers.vonage_actions.input_action import InputAction
from app.providers.vonage_actions.talk_action import TalkAction
from app.providers.websocket_client import WebsocketClientProvider, get_websocket_service
from app.repositories.call_repository import CallsLogRepository
from app.repositories.ivr_repository import IVRRepository
from app.services.fsm.instantiation.insti import (
    instantiate_from_latest_content,
    instantitate_from_doc,
)
from app.services.fsm.instantiation.pause_announcement import (
    get_paused_announcement,
    get_resuming_announcement,
)
from app.services.fsm.instantiation.speed_control import decrease_speed, increase_speed
from app.services.fsm.utils import (
    get_daily_limit_announcement,
    get_ist_date_string,
    get_vonage_language_code,
)

logger = logging.getLogger(__name__)



def _stale_cutoff() -> datetime:
    return datetime.utcnow() - timedelta(minutes=get_settings().stale_wait_in_minutes)


def _get_factory_and_accumulator():
    factory = VonageActionFactory()
    accumulator = factory.get_action_accumulator_implmentation()
    return factory, accumulator



_fsm_cache: dict[str, Any] = {}
_latest_fsm_id: str | None = None
_fsm_load_lock = asyncio.Lock()


def get_fsm_cache() -> dict[str, Any]:
    return _fsm_cache


def get_latest_fsm_id() -> str | None:
    return _latest_fsm_id


def set_latest_fsm_id(fsm_id: str) -> None:
    global _latest_fsm_id
    _latest_fsm_id = fsm_id



def _get_vonage_client(settings: Any) -> Any:
    raw_key = base64.b64decode(settings.vonage_ivr_application_private_key64).decode("utf-8")
    return vonage.Client(
        application_id=settings.vonage_ivr_application_id,
        private_key=raw_key,
    )


async def _make_vonage_call(
    phone_number: str,
    ncco_actions: list[dict],
    settings: Any,
) -> dict[str, Any] | None:
    client = _get_vonage_client(settings)
    vonage_number = getattr(settings, "vonage_number", "") or os.getenv("VONAGE_NUMBER", "")
    response = await asyncio.to_thread(
        client.voice.create_call,
        {
            "to": [{"type": "phone", "number": phone_number}],
            "from": {"type": "phone", "number": vonage_number},
            "ncco": ncco_actions,
        },
    )
    return response


async def update_call_ncco(
    call_leg_id: str,
    ncco: list[dict[str, Any]],
    settings: Any,
) -> bool:
    client = _get_vonage_client(settings)
    try:
        await asyncio.to_thread(
            client.voice.update_call,
            uuid=call_leg_id,
            params={"action": "transfer", "destination": {"type": "ncco", "ncco": ncco}},
        )
        return True
    except Exception as exc:
        logger.error("update_call_ncco: failed call_leg=%s — %s", call_leg_id, exc)
        return False


async def hangup_call(call_leg_id: str, settings: Any) -> bool:
    client = _get_vonage_client(settings)
    try:
        await asyncio.to_thread(
            client.voice.update_call,
            uuid=call_leg_id,
            params={"action": "hangup"},
        )
        return True
    except Exception as exc:
        logger.error("hangup_call: failed call_leg=%s — %s", call_leg_id, exc)
        return False


# ---------------------------------------------------------------------------
# IVRService
# ---------------------------------------------------------------------------

class IVRService:
    def __init__(self, db: AsyncDatabase[Any]) -> None:  # type: ignore[type-arg]
        self._db = db


    async def start_call_flow(
        self,
        phone_number: str,
        tenant_id: str,
    ) -> dict[str, Any]:
        """Start an IVR call to *phone_number*.

        Performs daily-limit check, creates Vonage call, persists IVR state.

        Returns:
            {"status_code": 200, "message": "..."} on success
            {"status_code": 4xx/5xx, "message": "..."} on failure
        """
        settings = get_settings()

        ongoing_col = self._db["ongoingIVRState"]
        cutoff = _stale_cutoff()
        await ongoing_col.delete_many({
            "phone_number": phone_number,
            "$or": [{"updated_at": {"$lt": cutoff}}, {"updated_at": None}],
        })
        if await ongoing_col.find_one({"phone_number": phone_number, "updated_at": {"$gte": cutoff}}):
            return {
                "status_code": 400,
                "message": f"IVR already in progress for {phone_number}",
            }

        if settings.ivr_daily_listening_limit_seconds > 0:
            today = get_ist_date_string()
            usage_col = self._db["dailyListeningUsage"]
            usage_doc = await usage_col.find_one(
                {"phone_number": phone_number, "date": today}
            )
            current_usage = usage_doc.get("total_seconds", 0) if usage_doc else 0
            if current_usage >= settings.ivr_daily_listening_limit_seconds:
                logger.info("Daily limit reached for %s", phone_number)
                announcement = get_daily_limit_announcement(settings.default_welcome_language)
                vonage_lang = get_vonage_language_code(settings.default_welcome_language)
                factory, accumulator = _get_factory_and_accumulator()
                limit_ncco = await accumulator.combine_async([
                    factory.get_action_implementation(
                        TalkAction(
                            text=announcement, level=1.0, bargeIn=False, loop=1,
                            language=vonage_lang,
                        )
                    )
                ])
                limit_ncco.append({"action": "hangup"})
                await _make_vonage_call(phone_number, limit_ncco, settings)
                return {
                    "status_code": 200,
                    "message": f"Daily limit reached for {phone_number}, limit notification sent",
                }

        if not _latest_fsm_id or _latest_fsm_id not in _fsm_cache:
            await self._ensure_fsm_loaded()

        if not _latest_fsm_id or _latest_fsm_id not in _fsm_cache:
            return {"status_code": 500, "message": "FSM not available"}

        latest_fsm = _fsm_cache[_latest_fsm_id]
        factory, accumulator = _get_factory_and_accumulator()
        ncco_actions = await accumulator.combine_async(
            [factory.get_action_implementation(x) for x in latest_fsm.get_start_fsm_actions()]
        )

        try:
            vonage_resp = await _make_vonage_call(phone_number, ncco_actions, settings)
        except Exception as exc:
            logger.error("Vonage call creation failed for %s: %s", phone_number, exc)
            return {"status_code": 500, "message": f"Failed to start call: {exc}"}

        if not vonage_resp:
            return {"status_code": 500, "message": "No Vonage response"}

        conv_uuid = vonage_resp.get("conversation_uuid", "")
        call_leg_id = vonage_resp.get("uuid", "")
        ivr_state = IVRCallStateMongoDoc(
            _id=call_leg_id,
            phone_number=phone_number,
            fsm_id=latest_fsm.fsm_id,
            current_state_id=latest_fsm.init_state_id,
            current_conversation_uuid=conv_uuid,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
            tenant_id=tenant_id,
        )
        await ongoing_col.replace_one(
            {"_id": call_leg_id}, ivr_state.model_dump(by_alias=True), upsert=True
        )
        _fsm_cache[latest_fsm.fsm_id] = latest_fsm
        logger.info(
            "IVR call started: phone=%s call_leg_id=%s conv_uuid=%s",
            phone_number, call_leg_id, conv_uuid,
        )
        return {"status_code": 200, "message": f"IVR started for {phone_number}"}

    # ------------------------------------------------------------------
    # process_dtmf
    # ------------------------------------------------------------------

    async def process_dtmf(
        self,
        call_leg_id: str,
        dtmf: str,
        timed_out: bool = False,
    ) -> tuple[list[Any] | None, bool]:
        """Process a DTMF input for an active IVR call.

        Returns (ncco, should_hangup). should_hangup is True when the caller
        should be disconnected after this ncco plays — hangup must be issued
        as its own update_call(action="hangup") call, since Vonage's NCCO
        action set has no "hangup" entry (it is only a top-level action
        value on the update_call endpoint).
        """
        repo = IVRRepository(self._db)
        factory, accumulator = _get_factory_and_accumulator()

        ivr_state = None
        for attempt in range(3):
            ivr_state = await repo.find_ongoing_call(call_leg_id)
            if ivr_state:
                break
            if attempt < 2:
                await asyncio.sleep(0.5)

        if ivr_state is None:
            logger.warning("No IVR state for call_leg_id=%s", call_leg_id)
            error_ncco = await accumulator.combine_async([
                factory.get_action_implementation(
                    TalkAction(text="Server error. Please try again later. Bye bye.")
                )
            ])
            return error_ncco, True

        if ivr_state.fsm_id not in _fsm_cache:
            logger.error("FSM %s not in cache", ivr_state.fsm_id)
            error_ncco = await accumulator.combine_async([
                factory.get_action_implementation(
                    TalkAction(text="Server error. Please try again later. Bye bye.")
                )
            ])
            return error_ncco, True

        fsm = _fsm_cache[ivr_state.fsm_id]
        digits = dtmf if dtmf is not None else ""

        # Detect WebSocket streaming state
        current_state = fsm.states.get(ivr_state.current_state_id)
        is_streaming = current_state and any(
            isinstance(a, VonageConnectAction) for a in current_state.actions
        )

        _keep_listening_ncco: list[dict[str, Any]] = [{
            "type": ["dtmf"],
            "action": "input",
            "eventUrl": [get_settings().base_url + "/input"],
            "dtmf": {"maxDigits": 1, "submitOnHash": False, "timeOut": 10},
        }]

        # Timeout during WebSocket playback — keep listening without interrupting
        if digits == "" and timed_out and is_streaming:
            logger.info(
                "DTMF timeout during WebSocket playback for %s — keeping listener", call_leg_id
            )
            return _keep_listening_ncco, False

        if digits in ("*", "#") and is_streaming:
            current_speed = (ivr_state.experience_data or {}).get("playback_speed", 1.0)
            new_speed, _ = increase_speed(current_speed) if digits == "#" else decrease_speed(current_speed)
            try:
                ws = await get_websocket_service()
                await ws.set_playback_speed(call_leg_id, new_speed)
                logger.info("Speed changed %s→%s for %s", current_speed, new_speed, call_leg_id)
            except Exception as exc:  # noqa: BLE001
                logger.error("Failed to set speed for %s: %s", call_leg_id, exc)
                new_speed = current_speed
            if not ivr_state.experience_data:
                ivr_state.experience_data = {}
            ivr_state.experience_data["playback_speed"] = new_speed
            if not await repo.save_ongoing_call(ivr_state):
                logger.info(
                    "dtmf: stale write for call_leg_id=%s during speed control, skipping push", call_leg_id
                )
                return None, False
            return _keep_listening_ncco, False

        if digits == "0" and is_streaming:
            is_paused = (ivr_state.experience_data or {}).get("is_paused", False)
            new_pause = not is_paused
            settings = get_settings()
            language = settings.default_welcome_language
            if current_state and hasattr(current_state, "menu") and current_state.menu and hasattr(current_state.menu, "language"):
                language = current_state.menu.language
            vonage_lang = get_vonage_language_code(language)
            try:
                ws = await get_websocket_service()
                if new_pause:
                    await ws.pause_audio(call_leg_id)
                    announcement = get_paused_announcement(language)
                else:
                    await ws.resume_audio(call_leg_id)
                    announcement = get_resuming_announcement(language)
                logger.info("Pause toggled to %s for %s", new_pause, call_leg_id)
            except Exception as exc:  # noqa: BLE001
                logger.error("Failed to toggle pause for %s: %s", call_leg_id, exc)
                return _keep_listening_ncco, False
            if not ivr_state.experience_data:
                ivr_state.experience_data = {}
            ivr_state.experience_data["is_paused"] = new_pause
            if not await repo.save_ongoing_call(ivr_state):
                logger.info(
                    "dtmf: stale write for call_leg_id=%s during pause toggle, skipping push", call_leg_id
                )
                return None, False
            return [
                {"action": "talk", "text": announcement, "language": vonage_lang, "level": 1.0, "bargeIn": True},
                *_keep_listening_ncco,
            ], False

        input_time = datetime.utcnow()

        next_actions: list[Any] | None = None
        next_state_id: str | None = None

        if digits == "":
            pre_state_id = ivr_state.current_state_id
            next_actions, next_state_id = await fsm.get_next_actions("", ivr_state)
            ivr_state.current_state_id = next_state_id
            ivr_state.user_actions.append(
                UserAction(
                    key_pressed="empty",
                    timestamp=input_time,
                    pre_state_id=pre_state_id,
                    post_state_id=next_state_id,
                )
            )
        else:
            for digit in digits:
                pre_state_id = ivr_state.current_state_id
                next_actions, next_state_id = await fsm.get_next_actions(digit, ivr_state)
                ivr_state.current_state_id = next_state_id
                ivr_state.user_actions.append(
                    UserAction(
                        key_pressed=digit if digit != "" else "empty",
                        timestamp=input_time,
                        pre_state_id=pre_state_id,
                        post_state_id=next_state_id,
                    )
                )

        is_terminal = not any(isinstance(a, InputAction) for a in (next_actions or []))
        ncco = await accumulator.combine_async([factory.get_action_implementation(x) for x in (next_actions or [])])

        if not await repo.save_ongoing_call(ivr_state):
            logger.info(
                "dtmf: stale write for call_leg_id=%s during state transition, skipping push",
                call_leg_id,
            )
            return None, False

        return ncco, is_terminal


    async def resolve_call_leg_id(
        self, conversation_uuid: str, attempts: int = 5, delay_seconds: float = 1.0
    ) -> str | None:
        for attempt in range(attempts):
            ivr_state = await IVRRepository(self._db).find_by_conversation_uuid(
                conversation_uuid
            )
            if ivr_state:
                return ivr_state.id
            if attempt < attempts - 1:
                await asyncio.sleep(delay_seconds)
        return None

    async def try_claim_dtmf_result(
        self,
        call_leg_id: str,
        message_id: str,
        ncco: list[dict[str, Any]],
        should_hangup: bool,
    ) -> bool:
        return await IVRRepository(self._db).try_claim_dtmf_result(
            call_leg_id, message_id, ncco, should_hangup
        )

    async def set_dtmf_waiting(
        self, call_leg_id: str, message_id: str, attempts: int = 5, delay_seconds: float = 1.0
    ) -> bool:
        for attempt in range(attempts):
            if await IVRRepository(self._db).set_dtmf_waiting(call_leg_id, message_id):
                return True
            if attempt < attempts - 1:
                await asyncio.sleep(delay_seconds)
        return False

    async def is_dtmf_duplicate(self, call_leg_id: str, message_id: str) -> bool:
        return await IVRRepository(self._db).is_dtmf_duplicate(call_leg_id, message_id)

    async def record_dtmf_processed(self, call_leg_id: str, message_id: str) -> None:
        await IVRRepository(self._db).record_dtmf_processed(call_leg_id, message_id)

    async def wait_for_dtmf_result(
        self,
        call_leg_id: str,
        message_id: str,
        *,
        wait_seconds: float,
        poll_interval_seconds: float,
    ) -> dict[str, Any] | None:
        repo = IVRRepository(self._db)
        deadline = asyncio.get_event_loop().time() + wait_seconds
        while asyncio.get_event_loop().time() < deadline:
            marker = await repo.peek_dtmf_result(call_leg_id, message_id)
            if marker and not marker["waiting"] and marker.get("ncco") is not None:
                break
            await asyncio.sleep(poll_interval_seconds)
        return await repo.pop_dtmf_result(call_leg_id, message_id)

    async def create_pending_call_log(self, phone_number: str) -> str:
        return await CallsLogRepository(self._db).create_pending(phone_number)

    async def process_call_event(
        self,
        call_leg_id: str,
        conversation_uuid: str,
        event: dict[str, Any],
    ) -> None:
        """Process a Vonage call lifecycle event (answered, completed, etc.)."""
        ongoing_col = self._db["ongoingIVRState"]
        logs_col = self._db["ivrv2logs"]

        status = event.get("status", "")
        timestamp_str = event.get("timestamp", "")
        duration = event.get("duration")

        # Retry logic
        doc = None
        for attempt in range(5):
            doc = await ongoing_col.find_one({"_id": call_leg_id})
            if doc:
                break
            if attempt < 4:
                await asyncio.sleep(1.0)

        if doc is None:
            logger.info(
                "No IVR state for call_leg_id=%s status=%s — may be external call",
                call_leg_id, status,
            )
            return

        ivr_state = IVRCallStateMongoDoc.from_mongo(doc)

        update_ops: dict[str, Any] = {
            "current_conversation_uuid": conversation_uuid,
            "updated_at": datetime.utcnow(),
        }
        if timestamp_str:
            try:
                if isinstance(timestamp_str, str):
                    ts = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
                else:
                    ts = timestamp_str
                update_ops[f"call_status_updates.{ts.isoformat()}"] = status
            except Exception:
                pass

        try:
            status_enum = IVRCallStatus(status)
            if status_enum in IVRCallStatus.end_statuses():
                update_ops["stopped_at"] = datetime.utcnow()
                update_ops["duration"] = duration

                await ongoing_col.update_one({"_id": call_leg_id}, {"$set": update_ops})
                final_doc = await ongoing_col.find_one({"_id": call_leg_id})
                if final_doc:
                    final_state = IVRCallStateMongoDoc.from_mongo(final_doc)
                    await logs_col.replace_one(
                        {"_id": call_leg_id},
                        final_state.model_dump(by_alias=True),
                        upsert=True,
                    )
                    try:
                        ws = WebsocketClientProvider()
                        await ws.close()
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Failed to disconnect WS for %s: %s", call_leg_id, exc)

                await ongoing_col.delete_one({"_id": call_leg_id})
                logger.info("Call ended and archived: %s", call_leg_id)
            else:
                update_ops["current_state_id"] = ivr_state.current_state_id
                await ongoing_col.update_one({"_id": call_leg_id}, {"$set": update_ops})
        except ValueError:
            logger.warning("Unknown call status: %s", status)


    async def get_ivr_fsm_by_id(self, fsm_id: str) -> Any | None:
        """Return the FSM document for fsm_id, checking ivrfsms then radioFSMs."""
        return await IVRRepository(self._db).find_fsm_by_id_any(fsm_id)


    async def get_ivr_structure(self, tenant_id: str) -> dict[str, Any]:
        """Return the active FSM structure document."""
        if not _latest_fsm_id:
            await self._ensure_fsm_loaded()

        if not _latest_fsm_id:
            return {"error": "No FSM available", "states": [], "transitions": []}

        fsm = _fsm_cache.get(_latest_fsm_id)
        if fsm is None:
            return {"error": "FSM not in cache"}

        fsm_doc = fsm.serialize()
        return {
            "fsm_id": fsm_doc.id,
            "init_state_id": fsm_doc.init_state_id,
            "states": fsm_doc.states,
            "transitions": fsm_doc.transitions,
            "created_at": fsm_doc.created_at,
        }


    async def update_ivr_structure(
        self,
        tenant_id: str,
        structure: dict[str, Any],
    ) -> dict[str, Any]:
        """Rebuild the FSM from latest MongoDB content and persist it.

        Refuses to update if active calls exist (returns 409-like response).
        """
        global _latest_fsm_id

        ongoing_col = self._db["ongoingIVRState"]
        active_count = await ongoing_col.count_documents({"updated_at": {"$gte": _stale_cutoff()}})
        if active_count > 0:
            return {
                "status_code": 409,
                "message": f"Cannot update IVR — {active_count} active call(s). Try again later.",
            }

        prev_fsm_id = _latest_fsm_id
        updated_fsm, skipped = await instantiate_from_latest_content(db=self._db)
        _fsm_cache[updated_fsm.fsm_id] = updated_fsm
        _latest_fsm_id = updated_fsm.fsm_id

        fsm_doc = updated_fsm.serialize()
        fsm_col = self._db["ivrfsms"]
        await fsm_col.replace_one(
            {"_id": fsm_doc.id},
            fsm_doc.model_dump(by_alias=True),
            upsert=True,
        )
        if prev_fsm_id and prev_fsm_id != _latest_fsm_id:
            pinned = await ongoing_col.count_documents({"fsm_id": prev_fsm_id})
            if not pinned:
                await fsm_col.delete_one({"_id": prev_fsm_id})
        await self._evict_unreferenced_fsms()

        return {
            "status_code": 200,
            "message": "FSM updated successfully"
            + (f". {len(skipped)} skipped, no audio: {', '.join(skipped)}" if skipped else ""),
            "fsm_id": updated_fsm.fsm_id,
        }


    async def process_rtc_event(self, event_data: dict[str, Any]) -> None:
        """Process a Vonage RTC/conversation event (audio:play, stop, done)."""
        repo = IVRRepository(self._db)
        event_type_str = event_data.get("type", "")
        conversation_id = event_data.get("conversation_id", event_data.get("body", {}).get("conversation_id", ""))
        body = event_data.get("body", {})

        if event_type_str == ConversationRTCEventType.AUDIO_PLAY.value:
            if "stream_url" in body and "play_id" in body:
                doc = await repo.find_ongoing_state(conversation_id)
                if doc:
                    stream_url = body["stream_url"]
                    await repo.push_stream_playback(conversation_id, {
                        "play_id": body["play_id"],
                        "stream_url": stream_url[0] if isinstance(stream_url, list) else stream_url,
                        "started_at": event_data.get("timestamp", datetime.now(UTC).isoformat()),
                    })
        elif event_type_str in (
            ConversationRTCEventType.AUDIO_PLAY_STOP.value,
            ConversationRTCEventType.AUDIO_PLAY_DONE.value,
        ) and "play_id" in body:
            field = "stopped_at" if "stop" in event_type_str else "done_at"
            await repo.set_playback_field(
                conversation_id, body["play_id"], field, event_data.get("timestamp")
            )


    async def _ensure_fsm_loaded(self) -> None:
        """Load the latest FSM from DB or build from content if not in cache."""
        global _latest_fsm_id

        if _latest_fsm_id and _latest_fsm_id in _fsm_cache:
            return

        async with _fsm_load_lock:
            if _latest_fsm_id and _latest_fsm_id in _fsm_cache:
                return
            started = time.monotonic()
            logger.info("ivr_service: FSM cache miss, loading under lock")
            await self._load_fsm_locked()
            logger.info("ivr_service: FSM load took %.2fs", time.monotonic() - started)
            await self._evict_unreferenced_fsms()

    async def _evict_unreferenced_fsms(self) -> None:
        live_ids = set(await self._db["ongoingIVRState"].distinct("fsm_id"))
        if _latest_fsm_id:
            live_ids.add(_latest_fsm_id)
        for fsm_id in [key for key in _fsm_cache if key not in live_ids]:
            _fsm_cache.pop(fsm_id)

    async def _load_fsm_locked(self) -> None:
        global _latest_fsm_id

        fsm_col = self._db["ivrfsms"]

        cursor = fsm_col.find({}).sort("created_at", -1).limit(1)
        docs = await cursor.to_list(length=1)
        if docs:
            doc = docs[0]
            fsm_doc = IVRfsmDoc.from_mongo(doc)
            try:
                fsm = instantitate_from_doc(fsm_doc)
                _fsm_cache[fsm.fsm_id] = fsm
                _latest_fsm_id = fsm.fsm_id
                logger.info("FSM loaded from DB: %s", _latest_fsm_id)
                return
            except Exception as exc:
                logger.warning("Failed to deserialize persisted FSM: %s", exc)

        try:
            fsm, _ = await instantiate_from_latest_content(db=self._db)
            _fsm_cache[fsm.fsm_id] = fsm
            _latest_fsm_id = fsm.fsm_id
            logger.info("FSM built from content: %s", _latest_fsm_id)
        except Exception as exc:
            logger.error("Failed to build FSM from content: %s", exc)


def get_ivr_service(
    db: AsyncDatabase[Any] = Depends(get_db),  # type: ignore[type-arg]
) -> IVRService:
    return IVRService(db)
