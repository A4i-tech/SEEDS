from __future__ import annotations

import asyncio
import io
import logging
import sys

import pytest
from jose import jwt as jose_jwt
from pymongo.errors import InvalidURI, PyMongoError

from app.models.requests.content_aggregator_requests import ContentAggregatorRegisterRequest
from app.platform.auth.hashing import verify_password
from app.platform.settings import Settings
from app.platform.telemetry import configure_telemetry
from app.services.content_aggregator.auth import ContentAggregatorAuth
from scripts import seed_content_aggregator_client as seed
from tests.support.mongomock_async import AsyncMongoMockClient

SECRET_KEY = "test-secret-key-for-tests-32chars!!"
URI = "mongodb://localhost:27017/seeds_test"


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture(autouse=True)
def _telemetry():
    configure_telemetry(Settings(secret_key=SECRET_KEY))


@pytest.fixture(autouse=True)
def _spec_secret_cost(monkeypatch):
    monkeypatch.setenv("PASSWORD_SALT_ROUNDS", "12")


@pytest.fixture
def settings() -> Settings:
    return Settings(secret_key=SECRET_KEY)


@pytest.fixture
def mongo_client() -> AsyncMongoMockClient:
    return AsyncMongoMockClient()


@pytest.fixture
def mock_db(mongo_client):
    return mongo_client["seeds_test"]


@pytest.fixture
def fake_mongo(monkeypatch, mongo_client):
    monkeypatch.setattr(seed, "AsyncMongoClient", lambda uri: mongo_client)
    return mongo_client


@pytest.fixture
def no_mongo(monkeypatch):
    monkeypatch.setattr(seed, "AsyncMongoClient", lambda uri: pytest.fail("connected"))


def _request(**overrides) -> ContentAggregatorRegisterRequest:
    return ContentAggregatorRegisterRequest(
        **{
            "name": "Partner One",
            "tenant_ids": ["tenant-a"],
            "scopes": ["content:read"],
            **overrides,
        }
    )


def _argv(*extra: str, uri: str = URI) -> list[str]:
    base = ["--name", "Partner One", "--tenant-id", "tenant-a", "--created-by", "ops"]
    return [*base, "--mongo-uri", uri, *extra]


def _clients(mongo_client, **query) -> list[dict]:
    async def _read():
        return await mongo_client["seeds_test"]["integrationClients"].find(query).to_list()

    return asyncio.run(_read())


async def test_seed_client_creates_complete_active_document(mock_db, settings):
    client_id, _ = await seed.seed_client(
        mock_db, settings, _request(scopes=["content:read", "content:write"]), "ops@example.org"
    )

    doc = await mock_db["integrationClients"].find_one({"client_id": client_id})
    assert doc["name"] == "Partner One"
    assert doc["tenant_ids"] == ["tenant-a"]
    assert doc["allowed_scopes"] == ["content:read", "content:write"]
    assert doc["status"] == "active"
    assert doc["created_by"] == "ops@example.org"
    assert doc["created_at"] and doc["updated_at"]
    assert doc["client_secret_hash"]


async def test_seed_client_stores_only_hash_of_secret(mock_db, settings):
    client_id, client_secret = await seed.seed_client(mock_db, settings, _request(), "ops")

    doc = await mock_db["integrationClients"].find_one({"client_id": client_id})
    assert client_secret not in str(doc)
    assert await verify_password(client_secret, doc["client_secret_hash"])


async def test_seeded_credentials_issue_token_with_client_scopes(mock_db, settings):
    client_id, client_secret = await seed.seed_client(
        mock_db, settings, _request(tenant_ids=["tenant-a", "tenant-b"]), "ops"
    )

    result = await ContentAggregatorAuth(mock_db, settings).issue_token(client_id, client_secret)

    claims = jose_jwt.decode(
        result.access_token, SECRET_KEY, algorithms=["HS256"], issuer="content-aggregator"
    )
    assert claims["sub"] == client_id
    assert claims["tenant_ids"] == ["tenant-a", "tenant-b"]
    assert claims["scopes"] == ["content:read"]


async def test_seed_client_stores_normalized_request(mock_db, settings):
    client_id, _ = await seed.seed_client(
        mock_db,
        settings,
        seed.normalize(
            _request(
                name="  Partner One  ",
                tenant_ids=[" tenant-b ", "tenant-a", "tenant-b"],
                scopes=["content:write", "content:read", "content:write"],
            )
        ),
        "ops",
    )

    doc = await mock_db["integrationClients"].find_one({"client_id": client_id})
    assert doc["name"] == "Partner One"
    assert doc["tenant_ids"] == ["tenant-b", "tenant-a"]
    assert doc["allowed_scopes"] == ["content:write", "content:read"]


@pytest.mark.parametrize(
    "duplicate",
    [
        {"tenant_ids": ["tenant-b", "tenant-a"]},
        {"name": "  Partner One "},
        {"name": "PARTNER one"},
        {"tenant_ids": ["tenant-a", " tenant-b", "tenant-a"]},
        {"scopes": ["content:write"]},
    ],
)
async def test_seed_client_refuses_duplicate_active_client(mock_db, settings, duplicate):
    await seed.seed_client(mock_db, settings, _request(tenant_ids=["tenant-a", "tenant-b"]), "ops")

    with pytest.raises(seed.DuplicateClientError):
        await seed.seed_client(
            mock_db,
            settings,
            seed.normalize(_request(**{"tenant_ids": ["tenant-a", "tenant-b"], **duplicate})),
            "ops",
        )
    assert await mock_db["integrationClients"].count_documents({}) == 1


@pytest.mark.parametrize(
    "different",
    [{"name": "Partner Two"}, {"tenant_ids": ["tenant-a"]}, {"name": "Partner.One"}],
)
async def test_seed_client_allows_non_duplicates(mock_db, settings, different):
    await seed.seed_client(mock_db, settings, _request(tenant_ids=["tenant-a", "tenant-b"]), "ops")

    await seed.seed_client(
        mock_db, settings, _request(**{"tenant_ids": ["tenant-a", "tenant-b"], **different}), "ops"
    )

    assert await mock_db["integrationClients"].count_documents({}) == 2


async def test_seed_client_matches_names_with_regex_characters_literally(mock_db, settings):
    await seed.seed_client(mock_db, settings, _request(name="Partner (A+B)"), "ops")

    await seed.seed_client(mock_db, settings, _request(name="Partner (A"), "ops")
    with pytest.raises(seed.DuplicateClientError):
        await seed.seed_client(mock_db, settings, _request(name="Partner (A+B)"), "ops")

    assert await mock_db["integrationClients"].count_documents({}) == 2


@pytest.mark.parametrize("stored_tenants", [["tenant-a", "tenant-a"], [" tenant-a "]])
async def test_seed_client_refuses_duplicate_of_unnormalized_registered_client(
    mock_db, settings, stored_tenants
):
    await mock_db["integrationClients"].insert_one(
        {
            "client_id": "registered-via-api",
            "name": " Partner One ",
            "tenant_ids": stored_tenants,
            "status": "active",
        }
    )

    with pytest.raises(seed.DuplicateClientError):
        await seed.seed_client(mock_db, settings, seed.normalize(_request()), "ops")


async def test_seed_client_force_creates_second_client(mock_db, settings):
    await seed.seed_client(mock_db, settings, _request(), "ops")

    await seed.seed_client(mock_db, settings, _request(), "ops", force=True)

    assert await mock_db["integrationClients"].count_documents({}) == 2


async def test_seed_client_ignores_revoked_client_with_same_name(mock_db, settings):
    client_id, _ = await seed.seed_client(mock_db, settings, _request(), "ops")
    await mock_db["integrationClients"].update_one(
        {"client_id": client_id}, {"$set": {"status": "revoked"}}
    )

    await seed.seed_client(mock_db, settings, _request(), "ops")

    assert await mock_db["integrationClients"].count_documents({"status": "active"}) == 1


def test_main_prints_secret_once_and_never_logs_it(fake_mongo, capsys, caplog):
    caplog.set_level(logging.DEBUG)

    seed.main(_argv("--yes"))

    captured = capsys.readouterr()
    client_secret = captured.out.split("client_secret=")[1].strip()
    assert captured.out.count(client_secret) == 1
    assert client_secret not in captured.err
    assert client_secret not in caplog.text
    [doc] = _clients(fake_mongo)
    assert f"client_id={doc['client_id']}" in captured.out
    assert doc["allowed_scopes"] == ["content:read"]


def test_main_normalizes_repeated_cli_tenants_and_scopes(fake_mongo):
    tenants = ["--tenant-id", " tenant-b ", "--tenant-id", "tenant-a"]
    scopes = ["--scope", "content:write", "--scope", "content:read", "--scope", "content:write"]

    seed.main(_argv("--yes", *tenants, *scopes))

    [doc] = _clients(fake_mongo)
    assert doc["tenant_ids"] == ["tenant-a", "tenant-b"]
    assert doc["allowed_scopes"] == ["content:write", "content:read"]


def test_main_exits_on_duplicate_and_force_creates_another(fake_mongo, capsys):
    seed.main(_argv("--yes"))
    capsys.readouterr()

    with pytest.raises(SystemExit) as exc:
        seed.main(_argv("--yes"))
    assert "already exists" in str(exc.value.code)
    assert "client_secret=" not in capsys.readouterr().out

    seed.main(_argv("--yes", "--force"))
    assert len(_clients(fake_mongo)) == 2


def test_main_shows_sanitized_target_without_credentials_or_options(fake_mongo, capsys):
    seed.main(
        _argv(
            "--yes",
            uri="mongodb://admin:hunter2@db1.example.net:27017,db2.example.net:27017/seeds_test"
            "?authSource=admin&tlsCertificateKeyFilePassword=s3cr3t",
        )
    )

    err = capsys.readouterr().err
    assert (
        "Target:   mongodb://db1.example.net:27017,db2.example.net:27017 (from --mongo-uri)" in err
    )
    assert "Database: seeds_test" in err
    assert "admin" not in err
    assert "hunter2" not in err
    assert "s3cr3t" not in err
    assert "?" not in err


def test_main_reports_platform_settings_as_uri_source(fake_mongo, monkeypatch, capsys):
    monkeypatch.setenv("MONGO_DB_CONNECTION_STRING", URI)
    seed.main(["--name", "P", "--tenant-id", "t", "--created-by", "ops", "--yes"])

    assert "(from platform settings)" in capsys.readouterr().err


def test_main_creates_client_when_operator_types_database_name(fake_mongo, monkeypatch):
    monkeypatch.setattr(sys, "stdin", _Tty("seeds_test\n"))

    seed.main(_argv())

    assert len(_clients(fake_mongo)) == 1


def test_main_aborts_without_writing_when_confirmation_mismatches(fake_mongo, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", _Tty("y\n"))

    with pytest.raises(SystemExit) as exc:
        seed.main(_argv())

    assert "Aborted" in str(exc.value.code)
    assert "client_secret=" not in capsys.readouterr().out
    assert _clients(fake_mongo) == []


def test_main_requires_yes_when_not_interactive(no_mongo, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("seeds_test\n"))

    with pytest.raises(SystemExit) as exc:
        seed.main(_argv())

    assert "--yes" in str(exc.value.code)


@pytest.mark.parametrize(
    "uri",
    [
        "mongodb://evuser:FakePw/Part2@127.0.0.1:27017/seeds_test",
        "mongodb+srv://evuser:FakePw/Part2@cluster0.example.net/seeds_test",
        "mongodb://evuser:Fake@Pw@127.0.0.1:27017/seeds_test",
        "mongodb://evuser:Fake:Pw@127.0.0.1:27017/seeds_test",
        "mongodb://evuser:Fake?Pw@127.0.0.1:27017/seeds_test",
        "mongodb://evuser:Fake%Pw@127.0.0.1:27017/seeds_test",
        "mongodb://evuser:FakePw@/seeds_test",
        "mongodb://evuser:FakePw@127.0.0.1:27017",
        "mongodb://evuser:FakePw@127.0.0.1:27017/",
        "mongodb://evuser:FakePw@127.0.0.1:27017/seeds_test.clients",
        "mongodb://evuser:FakePw@127.0.0.1:27017/seeds%5Ftest",
        "mongodb://evuser:FakePw@127.0.0.1:27017/seeds_test#x",
        "postgres://evuser:FakePw@127.0.0.1/seeds_test",
    ],
)
def test_main_rejects_unidentifiable_uri_without_leaking_or_connecting(
    monkeypatch, mongo_client, capsys, uri
):
    connections = []
    monkeypatch.setattr(seed, "AsyncMongoClient", lambda u: connections.append(u) or mongo_client)

    with pytest.raises(SystemExit) as exc:
        seed.main(_argv("--yes", uri=uri))

    message = str(exc.value.code)
    captured = capsys.readouterr()
    assert message.startswith("Cannot identify the target database")
    for fragment in ("evuser", "FakePw", "Fake@Pw", "Fake:Pw", "Fake?Pw", "Fake%Pw", "Part2"):
        assert fragment not in message
        assert fragment not in captured.out + captured.err
    assert connections == []
    assert _clients(mongo_client) == []


@pytest.mark.parametrize(
    ("uri", "target"),
    [
        ("mongodb://evuser:FakePw@127.0.0.1:27017/seeds_test", "mongodb://127.0.0.1:27017"),
        (
            "mongodb://ev%40user:Fake%2FPw%3APart2%40x%3Fy@127.0.0.1:27017/seeds_test?tls=true",
            "mongodb://127.0.0.1:27017",
        ),
        ("mongodb://evuser:FakePw@[::1]:27017/seeds_test", "mongodb://[::1]:27017"),
        ("mongodb://mongo_db,mongo-2:27018/seeds_test", "mongodb://mongo_db:27017,mongo-2:27018"),
    ],
)
def test_main_accepts_valid_uri_and_shows_only_hosts(fake_mongo, capsys, uri, target):
    seed.main(_argv("--yes", uri=uri))

    err = capsys.readouterr().err
    assert f"Target:   {target} (from --mongo-uri)" in err
    assert "Database: seeds_test" in err
    for fragment in ("evuser", "ev%40user", "ev@user", "FakePw", "Fake%2FPw", "Part2", "?", "tls"):
        assert fragment not in err
    assert len(_clients(fake_mongo)) == 1


def test_describe_target_shows_srv_cluster_name(monkeypatch):
    monkeypatch.setattr(
        seed,
        "parse_uri",
        lambda uri: {"fqdn": "cluster0.example.net", "database": "seeds_test", "collection": None},
    )

    target = seed.describe_target("mongodb+srv://evuser:FakePw@cluster0.example.net/seeds_test")

    assert target == ("mongodb+srv://cluster0.example.net", "seeds_test")


@pytest.mark.parametrize(
    ("extra", "error"),
    [
        (["--tenant-id", " "], "tenant_ids must not contain blank values"),
        (["--scope", "content read"], "scopes must be non-empty, whitespace-free tokens"),
        (["--created-by", " "], "--created-by must not be blank"),
        (["--name", "  "], "name must not be blank"),
    ],
)
def test_main_rejects_invalid_input_before_connecting(no_mongo, capsys, extra, error):
    with pytest.raises(SystemExit) as exc:
        seed.main(_argv("--yes", *extra))

    assert exc.value.code == 2
    assert error in capsys.readouterr().err


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"AZURE_SERVICE_BUS_CONNECTION_STRING": None}, "AZURE_SERVICE_BUS_CONNECTION_STRING"),
        ({"TRANSLATION_PROVIDER": "openai", "TRANSLATION_MODEL": ""}, "TRANSLATION_MODEL"),
    ],
)
def test_main_reports_invalid_settings_without_echoing_values(
    no_mongo, monkeypatch, capsys, env, expected
):
    monkeypatch.setenv("MONGO_DB_CONNECTION_STRING", "mongodb://evuser:FakePw@h/db")
    for name, value in env.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)

    with pytest.raises(SystemExit) as exc:
        seed.main(["--name", "P", "--tenant-id", "t", "--created-by", "ops", "--yes"])

    captured = capsys.readouterr()
    output = f"{captured.out}{captured.err}{exc.value.code}"
    assert "Invalid platform settings (ValidationError)" in str(exc.value.code)
    assert expected in str(exc.value.code)
    assert "FakePw" not in output
    assert "evuser" not in output


def test_main_requires_mongo_uri(no_mongo, monkeypatch):
    monkeypatch.setenv("MONGO_DB_CONNECTION_STRING", "")
    monkeypatch.setenv("DB_CONNECTION", "")

    with pytest.raises(SystemExit) as exc:
        seed.main(["--name", "P", "--tenant-id", "t", "--created-by", "ops", "--yes"])

    assert "MongoDB" in str(exc.value.code)


def test_main_withholds_uri_configuration_error_details(monkeypatch):
    def _raise(uri):
        raise InvalidURI('Bad database name "leaked-fragment"')

    monkeypatch.setattr(seed, "AsyncMongoClient", _raise)

    with pytest.raises(SystemExit) as exc:
        seed.main(_argv("--yes"))

    assert "Invalid MongoDB URI (InvalidURI)" in str(exc.value.code)
    assert "leaked-fragment" not in str(exc.value.code)


def test_main_reports_database_write_failure(fake_mongo, monkeypatch, capsys):
    async def _fail(self, client):
        raise PyMongoError("simulated write failure")

    monkeypatch.setattr(seed.IntegrationClientRepository, "create", _fail)

    with pytest.raises(SystemExit) as exc:
        seed.main(_argv("--yes"))

    message = str(exc.value.code)
    assert message.startswith("MongoDB error (PyMongoError): simulated write failure")
    assert message.endswith("Nothing was created.")
    assert "client_secret=" not in capsys.readouterr().out


def test_main_refuses_secret_cost_below_spec(no_mongo, monkeypatch):
    monkeypatch.setenv("PASSWORD_SALT_ROUNDS", "10")

    with pytest.raises(SystemExit) as exc:
        seed.main(_argv("--yes"))

    assert "PASSWORD_SALT_ROUNDS is 10" in str(exc.value.code)
    assert "Set PASSWORD_SALT_ROUNDS=12" in str(exc.value.code)
