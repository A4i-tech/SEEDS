import pytest
from pydantic import ValidationError

from app.models.classroom import Classroom, section_id
from app.models.requests.school_requests import ClassroomUpsertRequest
from app.models.responses.classroom import ClassroomResponse
from app.platform.error_handling import ConflictError
from app.services.school_service import SchoolService
from tests.support.mongomock_async import AsyncMongoMockClient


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


def test_section_id_matches_the_shiksha_hash_input():
    assert section_id("schoolId", "board", "medium", 8, "B", "Maths", "cls-1") == "sec_abd95428b9744d3f"


def test_missing_grade_uses_class_id_fallback():
    assert section_id("school-1", "CBSE", "EN", None, "A", None, "cls-1") == "sec_96a5476d0ccd4ae9"


def test_class_without_grade_gets_fallback_section_id():
    c = Classroom.from_mongo({"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t"})
    assert c.section == "A"
    assert c.sectionId == "sec_444cf6d0888076b4"


def test_class_with_grade_and_section_gets_section_id():
    c = Classroom.from_mongo(
        {"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t",
         "board": "CBSE", "medium": "en", "grade": 8, "section": "B", "subject": "Maths"}
    )
    assert c.sectionId == "sec_54ae3d7c33e070c9"


def test_response_exposes_section_id_and_fields():
    c = Classroom.from_mongo(
        {"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t",
         "board": "CBSE", "medium": "en", "grade": 8, "section": "B", "subject": "Maths"}
    )
    r = ClassroomResponse.from_domain(c)
    assert r.sectionId == "sec_54ae3d7c33e070c9"
    assert r.grade == 8
    assert r.section == "B"


async def test_partial_update_keeps_fields_that_were_not_sent():
    db = AsyncMongoMockClient()["test_seeds"]
    service = SchoolService(db)
    created = await service.upsert_classroom(
        ClassroomUpsertRequest(
            name="5A", students=["a"], leaders=["a"], content_ids=["x"], facilities=["Geoboard"]
        ),
        "t1",
        "s1",
    )

    updated = await service.upsert_classroom(ClassroomUpsertRequest(id=created.id, section="B"), "t1", "s1")

    assert updated.section == "B"
    assert (updated.name, updated.students, updated.leaders) == ("5A", ["a"], ["a"])
    assert (updated.content_ids, updated.facilities) == (["x"], ["Geoboard"])


@pytest.mark.parametrize("sent", [{"name": " "}, {"name": None}, {"students": []}])
def test_update_refuses_empty_name_or_students(sent):
    with pytest.raises(ValidationError):
        ClassroomUpsertRequest(id="x", **sent)


IDENTITY = {"grade": 8, "subject": "maths", "board": "CBSE", "medium": "english"}


async def test_teacher_can_clear_the_class_identity():
    service = SchoolService(AsyncMongoMockClient()["test_seeds"])
    created = await service.upsert_classroom(
        ClassroomUpsertRequest(name="g1", students=["a"], **IDENTITY), "t1", "s1"
    )

    cleared = await service.upsert_classroom(
        ClassroomUpsertRequest(id=created.id, **dict.fromkeys(IDENTITY)), "t1", "s1"
    )

    assert (cleared.grade, cleared.subject, cleared.board, cleared.medium) == (None, None, None, None)


async def test_second_class_with_the_same_section_is_refused():
    service = SchoolService(AsyncMongoMockClient()["test_seeds"])
    await service.upsert_classroom(ClassroomUpsertRequest(name="g1", students=["a"], **IDENTITY), "t1", "s1")

    with pytest.raises(ConflictError):
        await service.upsert_classroom(
            ClassroomUpsertRequest(name="g2", students=["b"], **IDENTITY | {"subject": " MATHS "}), "t1", "s1"
        )


@pytest.mark.parametrize("sent", [{"grade": 8}, IDENTITY | {"medium": None}, {"section": None}])
def test_partial_class_identity_and_null_section_are_refused(sent):
    with pytest.raises(ValidationError):
        ClassroomUpsertRequest(id="x", **sent)


async def test_section_id_stays_after_an_edit_and_is_never_shared():
    service = SchoolService(AsyncMongoMockClient()["test_seeds"])
    first = await service.upsert_classroom(
        ClassroomUpsertRequest(name="g1", students=["a"], **IDENTITY), "t1", "s1"
    )
    moved = await service.upsert_classroom(ClassroomUpsertRequest(id=first.id, section="B"), "t1", "s1")
    second = await service.upsert_classroom(
        ClassroomUpsertRequest(name="g2", students=["b"], **IDENTITY), "t1", "s1"
    )

    assert moved.sectionId == first.sectionId
    assert second.sectionId != first.sectionId
    assert moved.subject == "maths"


async def test_stored_class_without_subject_does_not_block_a_save():
    db = AsyncMongoMockClient()["test_seeds"]
    await db["classes"].insert_one({"school_id": "s1", "name": "old", "teacher": "t1", "grade": 8})

    saved = await SchoolService(db).upsert_classroom(
        ClassroomUpsertRequest(name="g1", students=["a"], **IDENTITY), "t1", "s1"
    )

    assert saved.subject == "maths"

