from __future__ import annotations

import pytest

from app.controllers.teacher_controller import get_class_profile
from tests.support.mongomock_async import AsyncMongoMockClient


@pytest.fixture
def mock_db():
    client = AsyncMongoMockClient()
    return client["test_seeds"]


async def _insert_class(db, **fields):
    doc = {"school_id": "school-1", "name": "n", "teacher": "t-1", "students": ["s1", "s2"]}
    doc.update(fields)
    await db["classes"].insert_one(doc)


async def test_class_profile_returns_shared_shape(mock_db):
    await _insert_class(
        mock_db, _id="c1", board="CBSE", medium="en", grade=8, section="B",
        subject="Maths", room={"projector": True, "power": "intermittent"},
    )
    user = {"sub": "t-1", "school_id": "school-1", "role": "teacher"}

    body = await get_class_profile(current_user=user, db=mock_db)

    assert body["success"] is True
    assert body["data"]["teacherId"] == "t-1"
    assert body["data"]["schoolId"] == "school-1"
    (cls,) = body["data"]["classes"]
    assert cls == {
        "sectionId": cls["sectionId"],
        "board": "CBSE",
        "medium": "en",
        "class": 8,
        "section": "B",
        "subject": "Maths",
        "strength": {"boys": None, "girls": None, "total": 2},
        "abilitySpread": None,
        "room": {"projector": True, "power": "intermittent"},
        "facilities": [],
    }
    assert cls["sectionId"].startswith("sec_")


async def test_class_profile_returns_legacy_room_word_as_object(mock_db):
    await _insert_class(mock_db, _id="c1", grade=8, room="projector")
    user = {"sub": "t-1", "school_id": "school-1", "role": "teacher"}

    body = await get_class_profile(current_user=user, db=mock_db)

    (cls,) = body["data"]["classes"]
    assert cls["room"] == {"projector": True}


async def test_class_profile_returns_only_callers_classes(mock_db):
    await _insert_class(mock_db, _id="c1", grade=8)
    await _insert_class(mock_db, _id="c2", grade=9, teacher="t-2")
    user = {"sub": "t-1", "school_id": "school-1", "role": "teacher"}

    body = await get_class_profile(current_user=user, db=mock_db)

    assert [c["class"] for c in body["data"]["classes"]] == [8]


async def test_class_profile_teacher_without_classes_gets_empty_list(mock_db):
    await _insert_class(mock_db, _id="c1", grade=8, teacher="t-2")
    user = {"sub": "t-1", "school_id": "school-1", "role": "teacher"}

    body = await get_class_profile(current_user=user, db=mock_db)

    assert body == {
        "success": True,
        "data": {"teacherId": "t-1", "schoolId": "school-1", "classes": []},
    }


async def test_class_profile_excludes_classes_of_other_schools(mock_db):
    await _insert_class(mock_db, _id="c1", grade=8)
    await _insert_class(mock_db, _id="c2", grade=9, school_id="school-old")
    user = {"sub": "t-1", "school_id": "school-1", "role": "teacher"}

    body = await get_class_profile(current_user=user, db=mock_db)

    assert [c["class"] for c in body["data"]["classes"]] == [8]


async def test_require_school_teacher_rejects_teacher_without_school():
    from app.platform.auth.dependencies import require_school_teacher
    from app.platform.error_handling import ForbiddenError

    with pytest.raises(ForbiddenError):
        await require_school_teacher({"sub": "t-1", "role": "teacher", "school_id": ""})
    user = {"sub": "t-1", "role": "teacher", "school_id": "school-1"}
    assert await require_school_teacher(user) is user


async def test_query_token_ignored_unless_event_stream(monkeypatch):
    from unittest.mock import MagicMock

    from starlette.requests import Request

    from app.platform.auth.dependencies import get_current_user
    from app.platform.error_handling import UnauthorizedError

    monkeypatch.setattr("app.platform.auth.dependencies.get_counter", lambda _name: MagicMock())

    def req(accept: str) -> Request:
        return Request({"type": "http", "query_string": b"token=abc", "headers": [(b"accept", accept.encode())]})

    with pytest.raises(UnauthorizedError, match="Missing"):
        await get_current_user(req("application/json"), None)
    with pytest.raises(UnauthorizedError) as exc:
        await get_current_user(req("text/event-stream"), None)
    assert "Missing" not in str(exc.value)


def test_timetable_period_capped_at_twelve():
    from pydantic import ValidationError

    from app.models.user import TimetableSlot

    with pytest.raises(ValidationError):
        TimetableSlot.model_validate({"dayOfWeek": 1, "period": 13, "fromTime": "09:00", "toTime": "09:40", "class": 8, "section": "A", "subject": "Maths"})
