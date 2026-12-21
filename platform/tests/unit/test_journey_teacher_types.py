from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.controllers.teacher_controller import get_class_profile
from app.models.requests.auth_requests import TeacherRegisterRequest
from app.models.responses.login import JourneyData
from app.platform.auth.hashing import hash_password
from app.repositories.classroom_repository import ClassroomRepository
from app.services.auth_service import TeacherCreate, login_teacher, register_teacher
from app.services.user_service import UserService
from tests.support.mongomock_async import AsyncMongoMockClient

PASSWORD = "secret-pass"


@pytest.fixture(autouse=True)
def _counters(monkeypatch):
    monkeypatch.setattr("app.services.auth_service.get_counter", lambda _name: MagicMock())


@pytest.fixture
def mock_db():
    return AsyncMongoMockClient()["test_seeds"]


async def _teacher(db, phone, *, school_id=None, role="teacher", is_active=True, **extra):
    doc = {"role": role, "name": "T", "phone": phone, "is_active": is_active,
           "hashed_password": await hash_password(PASSWORD), **extra}
    if school_id:
        doc["school_id"] = school_id
    return str((await db["users"].insert_one(doc)).inserted_id)


async def _class(db, teacher_id, school_id="", **fields):
    await db["classes"].insert_one({"school_id": school_id, "name": "n", "teacher": teacher_id, "students": [], **fields})


async def _journey(db, phone):
    result = await login_teacher(phone, PASSWORD, db)
    user = result["user"]
    data = JourneyData.from_domain(user, result["access_token"])
    claims = {"sub": str(user.id), "school_id": user.school_id or "", "role": "teacher"}
    return data, (await get_class_profile(current_user=claims, db=db))["data"]


async def test_school_teacher_with_grade_and_subject(mock_db):
    tid = await _teacher(mock_db, "1111111111", school_id="s1")
    await _class(mock_db, tid, "s1", grade=8, section="B", subject="Maths")
    data, profile = await _journey(mock_db, "1111111111")
    assert data.permissions[0].dep == "s1"
    assert profile["classes"][0]["class"] == 8 and profile["classes"][0]["sectionId"].startswith("sec_")


async def test_school_teacher_with_free_named_class_keeps_the_class(mock_db):
    tid = await _teacher(mock_db, "2222222222", school_id="s1")
    await _class(mock_db, tid, "s1", name="science")
    _, profile = await _journey(mock_db, "2222222222")
    (cls,) = profile["classes"]
    assert cls["name"] == "science" and cls["class"] is None and cls["sectionId"].startswith("sec_")


async def test_teacher_without_school_gets_a_personal_space(mock_db):
    tid = await _teacher(mock_db, "3333333333")
    await _class(mock_db, tid, "", grade=6, section="A", subject="Science")
    data, profile = await _journey(mock_db, "3333333333")
    assert data.permissions[0].dep == f"teacher-{tid}"
    assert [c["class"] for c in profile["classes"]] == [6]


async def test_register_creates_one_class_per_grade_and_subject(mock_db):
    user = await register_teacher(
        TeacherCreate("T", "5555555555", PASSWORD, phone="5555555555", school_id="s1", board="CBSE", grades=[6, 7], subjects=["Maths", "Science"]),
        mock_db,
    )
    classes = await mock_db["classes"].find({"teacher": str(user.id)}).to_list(None)
    assert sorted((c["grade"], c["subject"]) for c in classes) == [(6, "Maths"), (6, "Science"), (7, "Maths"), (7, "Science")]
    assert {c["board"] for c in classes} == {"CBSE"}


def test_grades_need_subjects():
    with pytest.raises(ValidationError):
        TeacherRegisterRequest(phone_number="5555555555", password="x", name="T", grades=[6])


async def test_assign_twice_does_not_duplicate_classes(mock_db):
    tid = await _teacher(mock_db, "6666666666", school_id="s1")
    repo = ClassroomRepository(mock_db)
    await repo.assign(tid, "s1", None, [6], ["Maths"])
    await repo.assign(tid, "s1", None, [6, 7], ["Maths"])
    assert await mock_db["classes"].count_documents({"teacher": tid}) == 2


async def test_update_teacher_saves_cleared_grades_and_adds_missing_classes(mock_db):
    tid = await _teacher(mock_db, "7777777777", school_id="s1")
    service = UserService(mock_db)
    await service.update_teacher(tid, {"grades": [6], "subjects": ["Maths"]}, "s1")
    assert await mock_db["classes"].count_documents({"teacher": tid}) == 1
    cleared = await service.update_teacher(tid, {"grades": [], "subjects": []}, "s1")
    assert cleared.grades == [] and await mock_db["classes"].count_documents({"teacher": tid}) == 1


def test_subjects_need_grades():
    with pytest.raises(ValidationError):
        TeacherRegisterRequest(phone_number="5555555555", password="x", name="T", subjects=["Maths"])


async def test_update_teacher_with_nothing_to_change_is_refused(mock_db):
    from fastapi import HTTPException

    from app.controllers.teacher_controller import update_teacher
    from app.models.requests.user_requests import TeacherUpdateRequest

    with pytest.raises(HTTPException) as exc:
        await update_teacher("t1", TeacherUpdateRequest(name=""), {"school_id": "s1"}, UserService(mock_db))
    assert exc.value.status_code == 400
