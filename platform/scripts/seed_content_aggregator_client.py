"""Create a content aggregator integration client and print its credentials once.

See docs/content-aggregator-onboarding.md.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys

from pydantic import ValidationError
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import ConfigurationError, PyMongoError
from pymongo.uri_parser import parse_uri

from app.models.content_aggregator import IntegrationClientStatus
from app.models.requests.content_aggregator_requests import ContentAggregatorRegisterRequest
from app.platform.database import _extract_db_name
from app.platform.settings import Settings, get_settings
from app.repositories.integration_client_repository import IntegrationClientRepository
from app.services.content_aggregator.auth import ContentAggregatorAuth


class DuplicateClientError(Exception):
    pass


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def normalize(request: ContentAggregatorRegisterRequest) -> ContentAggregatorRegisterRequest:
    return request.model_copy(
        update={
            "name": request.name.strip(),
            "tenant_ids": _unique([tenant_id.strip() for tenant_id in request.tenant_ids]),
            "scopes": _unique(request.scopes),
        }
    )


_MIN_SECRET_COST = 12
_UNIDENTIFIED_TARGET = (
    "Cannot identify the target database. The MongoDB URI must look like "
    "mongodb[+srv]://[user:password@]host[:port]/<database>, with special characters "
    "in the username and password percent-encoded and a plain database name "
    "(no percent-encoding, '#' or '.<collection>'). "
    "For mongodb+srv, a failed DNS lookup of the cluster name also gives this message. "
    "Note: the API falls back to 'seeds_platform' when the URI has no database; "
    "name it explicitly here."
)


def describe_target(mongo_uri: str) -> tuple[str, str]:
    try:
        parsed = parse_uri(mongo_uri)
    except (ConfigurationError, ValueError):
        raise ValueError(_UNIDENTIFIED_TARGET) from None
    if not parsed["database"] or parsed["database"] != _extract_db_name(mongo_uri):
        raise ValueError(_UNIDENTIFIED_TARGET)
    hosts = parsed["fqdn"] or ",".join(
        f"[{host}]:{port}" if ":" in host else f"{host}:{port}" for host, port in parsed["nodelist"]
    )
    return f"{mongo_uri.partition('://')[0]}://{hosts}", parsed["database"]


async def seed_client(
    db: AsyncDatabase,
    settings: Settings,
    request: ContentAggregatorRegisterRequest,
    created_by: str,
    force: bool = False,
) -> tuple[str, str]:
    same_name = await (
        db[IntegrationClientRepository.COLLECTION]
        .find(
            {
                "name": {"$regex": f"^\\s*{re.escape(request.name)}\\s*$", "$options": "i"},
                "status": IntegrationClientStatus.ACTIVE,
            }
        )
        .to_list()
    )
    tenants = set(request.tenant_ids)
    existing = next(
        (doc for doc in same_name if {t.strip() for t in doc["tenant_ids"]} == tenants), None
    )
    if existing and not force:
        raise DuplicateClientError(
            f"Active client '{existing['name']}' already exists for these tenants "
            f"(client_id={existing['client_id']}). Pass --force to create another."
        )
    return await ContentAggregatorAuth(db, settings).register_client(
        name=request.name,
        tenant_ids=request.tenant_ids,
        scopes=request.scopes,
        created_by=created_by,
    )


def _confirm(db_name: str, assume_yes: bool) -> None:
    if assume_yes:
        return
    if not sys.stdin.isatty():
        sys.exit("Refusing to write without confirmation: stdin is not interactive. Pass --yes.")
    print(f"Type the database name ({db_name}) to create this client: ", end="", file=sys.stderr)
    if sys.stdin.readline().strip() != db_name:
        sys.exit("Aborted: confirmation did not match. Nothing was written.")


async def _run(
    mongo_uri: str,
    db_name: str,
    settings: Settings,
    request: ContentAggregatorRegisterRequest,
    created_by: str,
    force: bool,
) -> tuple[str, str]:
    client = AsyncMongoClient(mongo_uri)
    try:
        return await seed_client(client[db_name], settings, request, created_by, force)
    finally:
        await client.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", required=True)
    parser.add_argument("--tenant-id", dest="tenant_ids", action="append", required=True)
    parser.add_argument(
        "--scope", dest="scopes", action="append", help="Repeatable. Default: content:read"
    )
    parser.add_argument(
        "--created-by", required=True, help="Operator identity recorded on the client."
    )
    parser.add_argument(
        "--mongo-uri",
        help="Local use. Default: MONGO_DB_CONNECTION_STRING or DB_CONNECTION from platform settings.",
    )
    parser.add_argument(
        "--force", action="store_true", help="Create even if an active duplicate exists."
    )
    parser.add_argument(
        "--yes", action="store_true", help="Skip the interactive database confirmation."
    )
    args = parser.parse_args(argv)

    if not args.created_by.strip():
        parser.error("--created-by must not be blank")
    fields = {"name": args.name, "tenant_ids": args.tenant_ids}
    if args.scopes:
        fields["scopes"] = args.scopes
    try:
        request = normalize(ContentAggregatorRegisterRequest(**fields))
    except ValidationError as exc:
        parser.error(str(exc))

    try:
        settings = get_settings()
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, error['loc'])) or 'settings'}: {error['msg']}"
            for error in exc.errors()
        )
        sys.exit(f"Invalid platform settings (ValidationError): {problems}")
    if settings.password_salt_rounds < _MIN_SECRET_COST:
        sys.exit(
            f"PASSWORD_SALT_ROUNDS is {settings.password_salt_rounds}; client secrets need a "
            f"bcrypt cost of at least {_MIN_SECRET_COST}. Set PASSWORD_SALT_ROUNDS="
            f"{_MIN_SECRET_COST} and run again. Nothing was created."
        )
    mongo_uri = args.mongo_uri or settings.effective_mongo_connection_string
    if not mongo_uri:
        sys.exit("No MongoDB URI: pass --mongo-uri or set MONGO_DB_CONNECTION_STRING.")
    try:
        target, db_name = describe_target(mongo_uri)
    except ValueError as exc:
        sys.exit(str(exc))

    print(
        f"Target:   {target} (from {'--mongo-uri' if args.mongo_uri else 'platform settings'})",
        file=sys.stderr,
    )
    print(f"Database: {db_name}", file=sys.stderr)
    print(
        f"Client:   name={request.name!r} tenant_ids={request.tenant_ids} scopes={request.scopes}",
        file=sys.stderr,
    )
    _confirm(db_name, args.yes)

    try:
        client_id, client_secret = asyncio.run(
            _run(mongo_uri, db_name, settings, request, args.created_by.strip(), args.force)
        )
    except DuplicateClientError as exc:
        sys.exit(str(exc))
    except ConfigurationError as exc:
        sys.exit(
            f"Invalid MongoDB URI ({type(exc).__name__}); message withheld because it can echo "
            "URI fragments. Check the URI options. Nothing was created."
        )
    except PyMongoError as exc:
        sys.exit(f"MongoDB error ({type(exc).__name__}): {exc}. Nothing was created.")

    print(f"client_id={client_id}")
    print(f"client_secret={client_secret}")
    print(
        "Store client_secret in the secrets vault now. "
        "It is not stored in plaintext and cannot be shown again.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
