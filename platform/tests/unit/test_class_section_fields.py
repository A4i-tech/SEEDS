import pytest
from pydantic import ValidationError

from app.models.classroom import Classroom
from app.models.requests.school_requests import ClassroomCreate, ClassroomUpsertRequest
from app.models.responses.classroom import ClassroomResponse


def test_invalid_section_rejected():
    for bad in ("ab-1", "abcd"):
        with pytest.raises(ValidationError):
            ClassroomUpsertRequest(id="x", section=bad)


def test_valid_section_accepted():
    for good in ("A", "12C"):
        assert ClassroomUpsertRequest(id="x", section=good).section == good


def test_invalid_grade_rejected():
    for bad in (0, 13):
        with pytest.raises(ValidationError):
            ClassroomUpsertRequest(id="x", grade=bad)


def test_invalid_room_rejected():
    with pytest.raises(ValidationError):
        ClassroomUpsertRequest(id="x", room="tv")


def test_section_room_object_roundtrip():
    create = ClassroomCreate(
        school_id="s1", name="n", teacher="t",
        room={"projector": True, "power": "intermittent"},
    )
    c = Classroom.from_mongo({"_id": "c1", **create.model_dump()})
    assert c.room is not None
    assert c.room.projector is True
    assert c.room.power == "intermittent"
    assert c.room.ifpPanel is None


def test_section_room_legacy_word_loads():
    for word, expected in (
        ("projector", {"projector": True}),
        ("ifpPanel", {"ifpPanel": True}),
        ("power", {"power": "reliable"}),
    ):
        c = Classroom.from_mongo(
            {"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t", "room": word}
        )
        assert c.room.model_dump(exclude_none=True) == expected


def test_class_without_grade_gets_fallback_section_id():
    c = Classroom.from_mongo({"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t"})
    assert c.section == "A"
    assert c.section_id == "sec_444cf6d0888076b4"


def test_class_with_grade_and_section_gets_section_id():
    c = Classroom.from_mongo(
        {"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t",
         "board": "CBSE", "medium": "en", "grade": 8, "section": "B"}
    )
    assert c.section_id == "sec_db5e6ee90293ff2e"


def test_response_exposes_section_id_and_fields():
    c = Classroom.from_mongo(
        {"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t",
         "board": "CBSE", "medium": "en", "grade": 8, "section": "B"}
    )
    r = ClassroomResponse.from_domain(c)
    assert r.sectionId == "sec_db5e6ee90293ff2e"
    assert r.grade == 8
    assert r.section == "B"
