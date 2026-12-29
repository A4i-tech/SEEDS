from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from starlette.requests import Request

from app.controllers.teacher_controller import get_class_profile
from app.platform.auth.dependencies import get_current_user
from app.platform.error_handling import UnauthorizedError
from app.services.teacher_schedule_service import TeacherScheduleService
from tests.support.mongomock_async import AsyncMongoMockClient

USER = {"sub": "t-1", "school_id": "school-1", "role": "teacher"}


@pytest.fixture
def mock_db():
    return AsyncMongoMockClient()["test_seeds"]


def _identity(grade):
    return {"grade": grade, "subject": "Maths", "board": "CBSE", "medium": "en"}


async def _insert_class(db, **fields):
    doc = {"school_id": "school-1", "name": "n", "teacher": "t-1", "students": ["s1", "s2"]}
    doc.update(fields)
    await db["classes"].insert_one(doc)


async def _profile(db):
    response = await get_class_profile(current_user=USER, service=TeacherScheduleService(db))
    return response.model_dump(by_alias=True)


async def test_class_profile_returns_shared_shape(mock_db):
    await _insert_class(
        mock_db, _id="c1", identity=_identity(8), section="B", facilities=["Geoboard"],
    )

    body = await _profile(mock_db)

    assert body["success"] is True
    assert body["data"]["teacherId"] == "t-1"
    assert body["data"]["schoolId"] == "school-1"
    (cls,) = body["data"]["classes"]
    assert cls == {
        "sectionId": cls["sectionId"],
        "name": "n",
        "board": "CBSE",
        "medium": "en",
        "class": 8,
        "section": "B",
        "subject": "Maths",
        "strength": {"total": 2},
        "facilities": ["Geoboard"],
    }
    assert cls["sectionId"].startswith("sec_")


async def test_class_profile_returns_only_callers_classes(mock_db):
    await _insert_class(mock_db, _id="c1", identity=_identity(8))
    await _insert_class(mock_db, _id="c2", identity=_identity(9), teacher="t-2")

    body = await _profile(mock_db)

    assert [c["class"] for c in body["data"]["classes"]] == [8]


async def test_class_profile_teacher_without_classes_gets_empty_list(mock_db):
    await _insert_class(mock_db, _id="c1", identity=_identity(8), teacher="t-2")

    body = await _profile(mock_db)

    assert body == {
        "success": True,
        "data": {"teacherId": "t-1", "schoolId": "school-1", "classes": []},
    }


async def test_class_profile_excludes_classes_of_other_schools(mock_db):
    await _insert_class(mock_db, _id="c1", identity=_identity(8))
    await _insert_class(mock_db, _id="c2", identity=_identity(9), school_id="school-old")

    body = await _profile(mock_db)

    assert [c["class"] for c in body["data"]["classes"]] == [8]


async def test_class_profile_omits_classes_without_identity(mock_db):
    await _insert_class(mock_db, _id="c1", grade=8)

    assert (await _profile(mock_db))["data"]["classes"] == []


async def test_query_token_is_ignored(monkeypatch):
    monkeypatch.setattr("app.platform.auth.dependencies.get_counter", lambda _name: MagicMock())
    request = Request({"type": "http", "query_string": b"token=abc", "headers": [(b"accept", b"text/event-stream")]})

    with pytest.raises(UnauthorizedError, match="Missing"):
        await get_current_user(request, None)


def test_timetable_period_capped_at_twelve():
    from pydantic import ValidationError

    from app.models.requests.user_requests import TimetableSlotRequest

    with pytest.raises(ValidationError):
        TimetableSlotRequest.model_validate({"dayOfWeek": 1, "period": 13, "fromTime": "09:00", "toTime": "09:40", "class": 8, "section": "A", "subject": "Maths"})
