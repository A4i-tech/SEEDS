from __future__ import annotations

import pytest
from bson import ObjectId

from app.controllers.teacher_controller import get_schedule_now, get_timetable, put_timetable
from app.models.classroom import section_id
from app.models.requests.user_requests import TimetableSlotRequest
from app.platform.error_handling import AppError
from app.platform.settings import get_settings
from app.services.teacher_schedule_service import TeacherScheduleService
from tests.support.mongomock_async import AsyncMongoMockClient

MONDAY_0915 = "2026-12-07T09:15:00+05:30"
MONDAY_0950 = "2026-12-07T09:50:00+05:30"
SECTION_ID = section_id("school-1", None, None, 5, "A", "Maths", "c1")


@pytest.fixture
def mock_db():
    return AsyncMongoMockClient()["test_seeds"]


@pytest.fixture
async def teacher(mock_db):
    teacher_id = ObjectId()
    await mock_db["users"].insert_one(
        {"_id": teacher_id, "role": "teacher", "name": "Ravi Kumar", "is_active": True}
    )
    await mock_db["classes"].insert_one(
        {
            "_id": "c1",
            "school_id": "school-1",
            "name": "5A Maths",
            "teacher": str(teacher_id),
            "grade": 5,
            "section": "A",
            "subject": "Maths",
            "students": [],
        }
    )
    return {"sub": str(teacher_id), "school_id": "school-1", "role": "teacher"}


def _slot(day=1, from_time="09:00", to_time="09:45", subject="Maths"):
    return TimetableSlotRequest.model_validate(
        {"dayOfWeek": day, "period": 1, "fromTime": from_time, "toTime": to_time,
         "class": 5, "section": "A", "subject": subject}
    )


async def _put(db, user, body):
    response = await put_timetable(body=body, current_user=user, service=TeacherScheduleService(db))
    return response.model_dump(by_alias=True)


async def _get(db, user):
    response = await get_timetable(current_user=user, service=TeacherScheduleService(db))
    return response.model_dump(by_alias=True)


async def _now(db, user, now=None):
    response = await get_schedule_now(now=now, current_user=user, service=TeacherScheduleService(db))
    return response.model_dump(by_alias=True)


async def _put_error(mock_db, teacher, body) -> AppError:
    with pytest.raises(AppError) as exc:
        await _put(mock_db, teacher, body)
    return exc.value


async def test_put_then_get_returns_slot_with_section_id(mock_db, teacher):
    await _put(mock_db, teacher, [_slot()])

    body = await _get(mock_db, teacher)

    assert body["success"] is True
    assert body["data"]["timetable"][0]["sectionId"] == SECTION_ID


async def test_stored_grade_is_returned_as_class(mock_db, teacher):
    await _put(mock_db, teacher, [_slot()])

    stored = (await mock_db["users"].find_one({"_id": ObjectId(teacher["sub"])}))["timetable"][0]
    slot = (await _get(mock_db, teacher))["data"]["timetable"][0]

    assert stored["grade"] == 5 and "class" not in stored
    assert slot["class"] == 5 and "grade" not in slot


async def test_put_rejects_from_after_to(mock_db, teacher):
    err = await _put_error(mock_db, teacher, [_slot(from_time="10:00", to_time="09:00")])

    assert err.status_code == 400
    assert "fromTime must be before toTime" in err.message


async def test_put_rejects_overlap(mock_db, teacher):
    err = await _put_error(
        mock_db, teacher, [_slot(from_time="09:00", to_time="09:45"), _slot(from_time="09:30", to_time="10:15")]
    )

    assert err.status_code == 400
    assert "overlap" in err.message


async def test_put_rejects_class_not_in_teacher_classes(mock_db, teacher):
    err = await _put_error(mock_db, teacher, [_slot(subject="Science")])

    assert err.status_code == 400
    assert "is not in your classes" in err.message


async def test_schedule_now_in_class(mock_db, teacher, monkeypatch):
    await _put(mock_db, teacher, [_slot()])
    monkeypatch.setenv("ENV", "development")
    get_settings.cache_clear()

    body = await _now(mock_db, teacher, MONDAY_0915)

    assert body["success"] is True
    assert body["data"]["inClass"] is True
    assert body["data"]["class"] == 5
    assert body["data"]["section"] == "A"
    assert body["data"]["subject"] == "Maths"
    assert body["data"]["until"] == "09:45"
    assert body["data"]["sectionId"] == SECTION_ID


async def test_schedule_now_uses_real_clock(mock_db, teacher):
    body = await _now(mock_db, teacher)

    assert body["success"] is True
    assert body["data"]["inClass"] is False


async def test_schedule_now_outside_slot(mock_db, teacher, monkeypatch):
    await _put(mock_db, teacher, [_slot()])
    monkeypatch.setenv("ENV", "development")
    get_settings.cache_clear()

    body = await _now(mock_db, teacher, MONDAY_0950)

    assert body["data"]["inClass"] is False


async def test_schedule_now_rejects_override_outside_development(mock_db, teacher, monkeypatch):
    monkeypatch.setenv("ENV", "production")
    get_settings.cache_clear()

    with pytest.raises(AppError) as exc:
        await _now(mock_db, teacher, MONDAY_0915)

    assert exc.value.status_code == 400
    assert "works only in development" in exc.value.message


@pytest.mark.parametrize("change", [{"school_id": "school-2"}, {"teacher": "someone-else"}])
async def test_slot_without_a_current_class_is_dropped(mock_db, teacher, monkeypatch, change):
    await _put(mock_db, teacher, [_slot()])
    await mock_db["classes"].update_one({"_id": "c1"}, {"$set": change})
    monkeypatch.setenv("ENV", "development")
    get_settings.cache_clear()

    assert (await _get(mock_db, teacher))["data"]["timetable"] == []
    assert (await _now(mock_db, teacher, MONDAY_0915))["data"]["inClass"] is False


async def test_schedule_now_converts_utc_override_to_ist(mock_db, teacher, monkeypatch):
    await _put(mock_db, teacher, [_slot()])
    monkeypatch.setenv("ENV", "development")
    get_settings.cache_clear()

    assert (await _now(mock_db, teacher, "2026-12-07T03:45:00Z"))["data"]["inClass"] is True
