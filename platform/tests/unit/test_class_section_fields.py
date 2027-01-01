import pytest
from pydantic import ValidationError

from app.models.classroom import ClassIdentity, Classroom, fallback_section_id, section_id
from app.models.requests.school_requests import ClassroomUpsertRequest
from app.models.responses.classroom import ClassroomResponse
from app.platform.error_handling import AppError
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
            ClassIdentity(grade=bad, subject="maths", board="CBSE", medium="english")


def test_section_id_matches_the_shiksha_hash_input():
    identity = ClassIdentity(grade=8, subject="Maths", board="board", medium="medium")
    assert section_id("schoolId", identity, "B") == "sec_abd95428b9744d3f"


def test_missing_identity_uses_class_id_fallback():
    assert fallback_section_id("cls-1") == "sec_96a5476d0ccd4ae9"


def test_class_without_identity_gets_fallback_section_id():
    c = Classroom.from_mongo({"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t"})
    assert c.section == "A"
    assert c.section_id == "sec_444cf6d0888076b4"


def test_class_with_identity_and_section_gets_section_id():
    c = Classroom.from_mongo(
        {"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t",
         "identity": {"board": "CBSE", "medium": "en", "grade": 8, "subject": "Maths"}, "section": "B"}
    )
    assert c.section_id == "sec_54ae3d7c33e070c9"


def test_response_exposes_section_id_and_fields():
    c = Classroom.from_mongo(
        {"_id": "c1", "school_id": "s1", "name": "n", "teacher": "t",
         "identity": {"board": "CBSE", "medium": "en", "grade": 8, "subject": "Maths"}, "section": "B"}
    )
    r = ClassroomResponse.from_domain(c)
    assert r.section_id == "sec_54ae3d7c33e070c9"
    assert r.identity.grade == 8
    assert r.section == "B"


async def _db_with_students():
    db = AsyncMongoMockClient()["test_seeds"]
    for user_id in ("a", "b"):
        await db["users"].insert_one({"_id": user_id, "name": user_id, "role": "student", "school_id": "s1"})
    return db


async def test_partial_update_keeps_fields_that_were_not_sent():
    db = await _db_with_students()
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
    service = SchoolService(await _db_with_students())
    created = await service.upsert_classroom(
        ClassroomUpsertRequest(name="g1", students=["a"], identity=IDENTITY), "t1", "s1"
    )

    renamed = await service.upsert_classroom(ClassroomUpsertRequest(id=created.id, name="g2"), "t1", "s1")
    cleared = await service.upsert_classroom(ClassroomUpsertRequest(id=created.id, identity=None), "t1", "s1")

    assert renamed.identity == created.identity
    assert cleared.identity is None


async def test_second_class_with_the_same_section_is_refused():
    service = SchoolService(await _db_with_students())
    await service.upsert_classroom(ClassroomUpsertRequest(name="g1", students=["a"], identity=IDENTITY), "t1", "s1")

    with pytest.raises(AppError) as exc:
        await service.upsert_classroom(
            ClassroomUpsertRequest(name="g2", students=["b"], identity=IDENTITY | {"subject": " MATHS "}), "t1", "s1"
        )

    assert (exc.value.code, exc.value.status_code) == ("DUPLICATE_SECTION", 409)
    assert exc.value.message == (
        "Your class 'g1' already has grade 8, section A, MATHS. Change the section or edit that class."
    )


@pytest.mark.parametrize("sent", [{"identity": {"grade": 8}}, {"identity": IDENTITY | {"medium": None}}, {"section": None}])
def test_partial_class_identity_and_null_section_are_refused(sent):
    with pytest.raises(ValidationError):
        ClassroomUpsertRequest(id="x", **sent)


async def test_section_id_stays_after_an_edit_and_is_never_shared():
    service = SchoolService(await _db_with_students())
    first = await service.upsert_classroom(
        ClassroomUpsertRequest(name="g1", students=["a"], identity=IDENTITY), "t1", "s1"
    )
    moved = await service.upsert_classroom(ClassroomUpsertRequest(id=first.id, section="B"), "t1", "s1")
    second = await service.upsert_classroom(
        ClassroomUpsertRequest(name="g2", students=["b"], identity=IDENTITY), "t1", "s1"
    )

    assert moved.section_id == first.section_id
    assert second.section_id != first.section_id
    assert moved.identity.subject == "maths"


async def test_stored_class_without_subject_does_not_block_a_save():
    db = await _db_with_students()
    await db["classes"].insert_one({"school_id": "s1", "name": "old", "teacher": "t1", "grade": 8})

    saved = await SchoolService(db).upsert_classroom(
        ClassroomUpsertRequest(name="g1", students=["a"], identity=IDENTITY), "t1", "s1"
    )

    assert saved.identity.subject == "maths"


async def test_name_edit_of_a_stored_class_without_subject_saves():
    db = AsyncMongoMockClient()["test_seeds"]
    result = await db["classes"].insert_one({"school_id": "s1", "name": "old", "teacher": "t1", "grade": 8})

    saved = await SchoolService(db).upsert_classroom(
        ClassroomUpsertRequest(id=str(result.inserted_id), name="new"), "t1", "s1"
    )

    assert saved.name == "new"

