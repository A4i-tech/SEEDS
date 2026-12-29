from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.controllers.journey_auth_controller import journey_login, journey_me
from app.models.requests.auth_requests import JourneyLoginRequest
from app.platform.auth.hashing import hash_password
from app.services.auth_service import AuthService
from tests.support.mongomock_async import AsyncMongoMockClient

PASSWORD = "secret-pass"


@pytest.fixture(autouse=True)
def _counters(monkeypatch):
    monkeypatch.setattr("app.services.auth_service.get_counter", lambda _name: MagicMock())


@pytest.fixture
def mock_db():
    return AsyncMongoMockClient()["test_seeds"]


async def _class(db, teacher_id, school_id="s1", **fields):
    await db["classes"].insert_one({"school_id": school_id, "name": "n", "teacher": teacher_id, "students": [], **fields})


async def test_login_and_me_return_the_classes_of_this_school(mock_db):
    result = await mock_db["users"].insert_one(
        {"role": "teacher", "name": "T", "phone": "1111111111", "school_id": "s1",
         "hashed_password": await hash_password(PASSWORD)}
    )
    tid = str(result.inserted_id)
    await _class(mock_db, tid, section="B", identity={"grade": 8, "subject": "Maths", "board": "CBSE", "medium": "english"})
    await _class(mock_db, tid, grade=5, subject="Maths")
    await _class(mock_db, tid, identity={"grade": 6, "subject": "Science", "board": "State", "medium": "kannada"})
    await _class(mock_db, tid, name="free named")
    await _class(mock_db, tid, grade=7)
    await _class(mock_db, tid, school_id="s2", identity={"grade": 9, "subject": "Maths", "board": "CBSE", "medium": "english"})

    service = AuthService(mock_db)
    login = await journey_login(JourneyLoginRequest(identifier="1111111111", secret=PASSWORD), service)
    me = await journey_me({"sub": tid}, service)

    expected = [
        {"board": "CBSE", "class": 8, "medium": "english", "subject": "Maths", "section": "B"},
        {"board": "State", "class": 6, "medium": "kannada", "subject": "Science", "section": "A"},
    ]
    for response in (login, me):
        data = response.model_dump(by_alias=True, exclude_none=True)["data"]
        assert data["user"]["profile"]["teacher"]["classes"] == expected
        assert data["permissions"][0]["dep"] == "s1"
