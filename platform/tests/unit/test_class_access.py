from __future__ import annotations

import pytest
from bson import ObjectId
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.controllers.class_controller import router as class_router
from app.controllers.student_controller import router as student_router
from app.controllers.teacher_controller import router as teacher_router
from app.platform.auth.dependencies import get_current_user, get_db
from app.platform.error_handling import register_error_handlers
from tests.support.mongomock_async import AsyncMongoMockClient

TENANT, SCHOOL, OTHER_SCHOOL = str(ObjectId()), str(ObjectId()), str(ObjectId())
TEACHER, COLLEAGUE, OUTSIDER = str(ObjectId()), str(ObjectId()), str(ObjectId())
STUDENT, OUTSIDE_STUDENT = str(ObjectId()), str(ObjectId())
CREATOR = str(ObjectId())
ADMIN = {"sub": SCHOOL, "role": "school_admin", "school_id": SCHOOL}
SELF = {"sub": TEACHER, "role": "teacher", "school_id": SCHOOL, "tenant_id": TENANT}
URL = f"/teacher/{TEACHER}/classes"
IDENTITY = {"grade": 6, "subject": "Science", "board": "CBSE", "medium": "English"}


@pytest.fixture
async def db():
    database = AsyncMongoMockClient()["test_seeds"]
    for user_id, role, school in (
        (TEACHER, "teacher", SCHOOL),
        (COLLEAGUE, "teacher", SCHOOL),
        (CREATOR, "content_creator", SCHOOL),
        (OUTSIDER, "teacher", OTHER_SCHOOL),
        (STUDENT, "student", SCHOOL),
        (OUTSIDE_STUDENT, "student", OTHER_SCHOOL),
    ):
        await database["users"].insert_one(
            {
                "_id": ObjectId(user_id),
                "name": role,
                "role": role,
                "school_id": ObjectId(school),
                "tenant_id": ObjectId(TENANT),
            }
        )
    return database


def _client(db, user=ADMIN) -> TestClient:
    app = FastAPI()
    register_error_handlers(app)
    for router in (teacher_router, class_router, student_router):
        app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


async def _insert_class(db, teacher=TEACHER, school=SCHOOL, **fields) -> str:
    result = await db["classes"].insert_one(
        {"school_id": school, "name": "old", "teacher": teacher, "students": [STUDENT], **fields}
    )
    return str(result.inserted_id)


async def test_admin_creates_lists_and_edits_a_class(db):
    client = _client(db)

    created = client.post(
        URL, json={"name": "6A", "students": [STUDENT], "identity": IDENTITY, "school_id": OTHER_SCHOOL}
    ).json()
    edited = client.post(URL, json={"id": created["id"], "name": "6B", "section": "B"}).json()
    listed = client.get(URL).json()

    assert (created["teacher"], created["school_id"]) == (TEACHER, SCHOOL)
    assert (edited["name"], edited["section"], edited["students"]) == ("6B", "B", [STUDENT])
    assert [c["id"] for c in listed] == [created["id"]]


async def _members(db):
    (stored,) = await db["classes"].find({}).to_list()
    return stored["students"], stored.get("leaders")


async def test_admin_manages_the_classes_of_a_content_creator(db):
    client = _client(db)
    url = f"/teacher/{CREATOR}/classes"

    created = client.post(url, json={"name": "6A", "students": [STUDENT]}).json()

    assert [c["id"] for c in client.get(url).json()] == [created["id"]]
    assert created["teacher"] == CREATOR


async def test_admin_gets_the_duplicate_class_refusal(db):
    client = _client(db)
    body = {"name": "6A", "students": [STUDENT], "identity": IDENTITY}
    client.post(URL, json=body)

    response = client.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (409, "DUPLICATE_SECTION")


async def test_list_omits_classes_of_another_school(db):
    await _insert_class(db)
    await _insert_class(db, school=OTHER_SCHOOL, name="elsewhere")

    assert [c["name"] for c in _client(db).get(URL).json()] == ["old"]


@pytest.mark.parametrize("teacher_id", [OUTSIDER, STUDENT, str(ObjectId())])
async def test_admin_cannot_reach_a_teacher_outside_the_school(db, teacher_id):
    client = _client(db)
    url = f"/teacher/{teacher_id}/classes"

    assert client.get(url).status_code == 404
    assert client.post(url, json={"name": "x", "students": [STUDENT]}).status_code == 404
    assert await db["classes"].count_documents({}) == 0


@pytest.mark.parametrize(
    "owner, status",
    [({"school": OTHER_SCHOOL}, 404), ({"teacher": COLLEAGUE}, 403)],
)
async def test_admin_cannot_edit_a_class_that_is_not_the_teachers_in_this_school(db, owner, status):
    class_id = await _insert_class(db, **owner)

    response = _client(db).post(URL, json={"id": class_id, "name": "taken"})

    assert response.status_code == status
    assert await db["classes"].count_documents({"name": "old"}) == 1


ROUTES = pytest.mark.parametrize("url, user", [(URL, ADMIN), ("/class", SELF)])


@ROUTES
@pytest.mark.parametrize("field", ["students", "leaders"])
@pytest.mark.parametrize("added", [OUTSIDE_STUDENT, COLLEAGUE, str(ObjectId())])
async def test_only_a_student_of_the_school_can_be_added(db, url, user, field, added):
    client = _client(db, user)
    class_id = await _insert_class(db)
    sent = {"students": [STUDENT], field: [STUDENT, added]}

    for body in ({"name": "x", **sent}, {"id": class_id, **sent}):
        response = client.post(url, json=body)

        assert response.status_code == 422
        assert "not students of your school" in response.json()["message"]
    assert await _members(db) == ([STUDENT], None)


@ROUTES
async def test_ids_already_in_the_class_stay_editable(db, url, user):
    old = [STUDENT, OUTSIDE_STUDENT, str(ObjectId())]
    class_id = await _insert_class(db, students=old, leaders=[OUTSIDE_STUDENT])

    response = _client(db, user).post(
        url, json={"id": class_id, "name": "new", "students": old, "leaders": [OUTSIDE_STUDENT]}
    )

    assert (response.status_code, response.json()["name"]) == (200, "new")
    assert await _members(db) == (old, [OUTSIDE_STUDENT])


async def test_every_student_the_teacher_is_offered_can_be_saved(db):
    client = _client(db, SELF)
    offered = [s["id"] for s in client.get("/student").json()]

    response = client.post("/class", json={"name": "x", "students": offered, "leaders": offered})

    assert offered == [STUDENT]
    assert response.status_code == 200
    assert await _members(db) == ([STUDENT], [STUDENT])


async def test_a_teacher_who_moved_cannot_reach_a_class_of_the_old_school(db):
    client = _client(db, SELF)
    old_id = await _insert_class(db, school=OTHER_SCHOOL)

    assert client.get("/class").json() == []
    assert client.get(f"/class/{old_id}").status_code == 404
    assert client.post("/class", json={"id": old_id, "name": "new"}).status_code == 404
    assert await db["classes"].count_documents({"name": "old"}) == 1


@ROUTES
async def test_a_class_with_an_objectid_school_stays_visible_and_editable(db, url, user):
    class_id = await _insert_class(db, school=ObjectId(SCHOOL))
    client = _client(db, user)

    listed = client.get(url).json()
    edited = client.post(url, json={"id": class_id, "name": "new"})

    assert [c["id"] for c in listed] == [class_id]
    assert edited.status_code == 200


async def test_teacher_deletes_their_own_class(db):
    class_id = await _insert_class(db)

    response = _client(db, SELF).delete(f"/class/{class_id}")

    assert response.status_code == 200
    assert await db["classes"].count_documents({}) == 0


@pytest.mark.parametrize(
    "owner, status",
    [({"school": OTHER_SCHOOL}, 404), ({"teacher": COLLEAGUE}, 403)],
)
async def test_teacher_cannot_delete_a_class_that_is_not_theirs_in_this_school(db, owner, status):
    class_id = await _insert_class(db, **owner)

    response = _client(db, SELF).delete(f"/class/{class_id}")

    assert response.status_code == status
    assert await db["classes"].count_documents({}) == 1


@pytest.mark.parametrize(
    "user",
    [
        {"sub": TEACHER, "role": "teacher", "school_id": SCHOOL},
        {"sub": "t", "role": "tenant", "school_id": SCHOOL},
        {"sub": SCHOOL, "role": "school_admin"},
    ],
)
async def test_only_a_school_admin_with_a_school_may_call(db, user):
    client = _client(db, user)

    assert client.get(URL).status_code == 403
    assert client.post(URL, json={"name": "x", "students": [STUDENT]}).status_code == 403
