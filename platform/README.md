# platform

Unified FastAPI backend replacing `backend-server`, `ConferenceV2`, and `IVRv2` as a single deployable service. Supports split workloads — run API and consumer tiers independently with the same image.

## Structure

```
platform/
├── app/
│   ├── main.py                  # FastAPI app + lifespan + conditional router mount
│   ├── router.py                # Single router — all controllers registered here
│   ├── platform/                # Cross-cutting: settings, auth, logging, telemetry, error handling
│   │   └── auth/                # JWT, bcrypt, Firebase + native providers, FastAPI deps
│   ├── models/                  # Pydantic domain models (user, conference, ivr_state, content, …)
│   ├── repositories/            # PyMongo async data access (one file per domain)
│   ├── services/                # Business logic
│   │   └── fsm/                 # IVR finite state machine engine
│   ├── controllers/             # HTTP handlers grouped by function (not origin service)
│   ├── consumers/               # Async background consumers (audio, IVR queues, content jobs)
│   └── providers/               # External clients (Vonage, Azure Service Bus, Blob, WebSocket)
│       └── vonage_actions/      # NCCO action builders
├── migrations/                  # MongoDB migration scripts (with verify + rollback pairs)
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── security/
│   └── regression/
└── tools/
    └── parity_check.py          # Endpoint parity verification against golden contracts
```

## Prerequisites

- Python >= 3.12
- [Poetry](https://python-poetry.org/docs/#installation)
- MongoDB (local or Atlas)
- `ffmpeg` on PATH (required for content job consumer audio processing)

## Install

```bash
cd platform
poetry install
```

## Configure

Copy `env.example` to `.env` and fill in values:

```bash
cp env.example .env
```

### Key variables

| Variable | Required | Description |
|----------|----------|-------------|
| `APP_MODE` | no | `api` \| `consumer` \| `all` (default: `all`) |
| `ENV` | no | `development` \| `staging` \| `production` (default: `development`) |
| `MONGO_DB_CONNECTION_STRING` | yes | MongoDB connection string |
| `SECRET_KEY` | yes | JWT signing secret |
| `AUTH_TYPE` | no | `native` \| `firebase` (default: `native`) |
| `JWT_EXPIRES_IN` | no | Token expiry in ms or duration string (default: `3000000`) |
| `VONAGE_API_KEY` | for calls | Vonage API key |
| `VONAGE_API_SECRET` | for calls | Vonage API secret |
| `VONAGE_CONFERENCE_APPLICATION_ID` | for calls | Vonage application ID for the Conference application |
| `VONAGE_CONFERENCE_APPLICATION_PRIVATE_KEY64` | for calls | Base64-encoded private key for the Conference application |
| `VONAGE_IVR_APPLICATION_ID` | for calls | Vonage application ID for the IVR application |
| `VONAGE_IVR_APPLICATION_PRIVATE_KEY64` | for calls | Base64-encoded private key for the IVR application |
| `QUEUE_PROVIDER` | no | `nats` \| `azure_service_bus` (default: `azure_service_bus`) |
| `NATS_URL` | for `nats` | NATS server URL with JetStream (default: `nats://localhost:4222`) |
| `NATS_STREAM` | no | JetStream stream that holds all four queues (default: `SEEDS`) |
| `NATS_ACK_WAIT_SECONDS` | no | Seconds before an unacknowledged message is redelivered (default: `60`) |
| `NATS_MAX_DELIVERIES` | no | Max handles per message on `nats` before dead-letter (default: `3`) |
| `AZURE_SERVICE_BUS_QUEUE_NAME` | no | Queue-name suffix for both providers |
| `AZURE_SERVICE_BUS_CONNECTION_STRING` | for `azure_service_bus` | Azure Service Bus connection string |
| `STORAGE_BACKEND` | no | `azure` \| `s3` (default: `azure`). Any other value stops start-up |
| `AZURE_STORAGE_CONNECTION_STRING` | on Azure, unless `AZURE_STORAGE_ACCOUNT_NAME` is set | Azure Blob Storage connection string. It must contain `AccountName` and `AccountKey` |
| `AZURE_STORAGE_ACCOUNT_NAME` | on Azure, unless the connection string is set | Storage account name. Without an account key, the platform signs links with a user delegation key from `DefaultAzureCredential` |
| `S3_ENDPOINT_URL` | when `s3` | Endpoint of the S3-compatible store, for example `http://objectnode:17410` |
| `S3_ACCESS_KEY_ID` | when `s3` | Access key |
| `S3_SECRET_ACCESS_KEY` | when `s3` | Secret key |
| `S3_BUCKET_NAME` | when `s3` | Bucket that replaces `AZURE_STORAGE_CONTAINER` |
| `S3_PUBLIC_ENDPOINT_URL` | no | Host in links for browsers and phones (default: `S3_ENDPOINT_URL`) |
| `S3_REGION` | no | Signing region (default: `us-east-1`) |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | no | App Insights (telemetry disabled if absent) |
| `WS_CONTROL_SECRET` | for prod | Shared secret for websocket-service control channel |
| `CORS_ALLOWED_ORIGINS` | for staging/prod | Comma-separated allowed origins (ignored in development; if unset, staging/prod reject all cross-origin requests) |

## Blob storage

The platform uses [obstore](https://developmentseed.org/obstore/) for blob storage. Azure Blob is the default. Set `STORAGE_BACKEND=s3` to use any S3-compatible store: MinIO, CubeFS ObjectNode, RustFS, AWS S3, or Ceph RGW.

With `STORAGE_BACKEND=azure`, set `AZURE_STORAGE_CONNECTION_STRING` or `AZURE_STORAGE_ACCOUNT_NAME`. The platform stops at start-up when both are missing. The platform signs Azure links with `azure-storage-blob`, because obstore signs a percent-encoded blob name that Azure rejects.

With `STORAGE_BACKEND=s3`, set `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, and `S3_BUCKET_NAME`. The platform stops at start-up and names each missing setting. Set `S3_PUBLIC_ENDPOINT_URL` when browsers and phones reach the store at a different host than the platform does.

The platform never creates a container or a bucket. Ops must create all of these before the first start. A container name on Azure is a bucket name on S3:

| Name | Source |
|------|--------|
| `input-container` | Browser uploads of MP3 and TXT files |
| `output-container` | Processed content audio |
| `experience-titles` | Title audio |
| `theme-titles` | Theme audio |
| `pull-model-menus` | IVR menu audio |
| `conference` | Conference system audio |
| `subodha` (`SUBODHA_ASSET_CONTAINER`) | Subodha course assets |
| `seedsstagingblob` (`AZURE_STORAGE_CONTAINER`, or `S3_BUCKET_NAME` on S3) | Textbook remediation files |
| `seedsstagingblob` (`AUDIO_CAPTURE_CONTAINER`) | Conference audio recordings |

### Browser upload

The browser sends a `PUT` request to a presigned link from `GET /content/sasToken`. Add this CORS rule to the `input-container` bucket on S3, and to the storage account on Azure:

- Allowed methods: `GET`, `PUT`
- Allowed headers: `Content-Type`, `x-ms-blob-type`
- Allowed origins: the web app origins

### CubeFS

- A bucket is a CubeFS volume. Create it with `cfs-cli volume create <name> <owner>`.
- ObjectNode uses path-style addressing. The platform uses it by default.
- Set `S3_ENDPOINT_URL` to the ObjectNode address. Use the owner access key and secret key of the volume.
- ObjectNode in CubeFS 3.5 ignores `If-None-Match`.

### Known limits

- A presigned upload link allows `PUT` only. It does not allow a read.

## Run

### Local (API + consumers together)

```bash
APP_MODE=all poetry run uvicorn app.main:app --reload --port 8000
```

### API tier only

```bash
APP_MODE=api poetry run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Consumer tier only

```bash
APP_MODE=consumer poetry run uvicorn app.main:app --host 0.0.0.0 --port 8001
```

Consumer pods expose `/health` only — no business routes. Scale independently based on Azure Service Bus queue depth (KEDA).

### Docker

```bash
docker build -t platform .

# API workload
docker run -p 8000:8000 --env-file .env -e APP_MODE=api platform

# Consumer workload
docker run -p 8001:8001 --env-file .env -e APP_MODE=consumer platform
```

## API Docs

Available at `http://localhost:8000/docs` when `ENV != production`.

All original endpoint URLs preserved exactly:

| Origin | Prefix | Controller |
|--------|--------|------------|
| backend-server | `/teacher`, `/student`, `/user`, `/tenant` | `auth_controller`, `users_controller` |
| backend-server | `/school`, `/class` | `school_controller` |
| backend-server | `/content` | `content_controller` |
| backend-server | `/call`, `/log` | `call_controller`, `audit_controller` |
| ConferenceV2 | `/conference/*` | `call_controller`, `playback_controller`, `participants_controller` |
| ConferenceV2 | `/webhooks/*`, `/websocket/*` | `webhook_controller`, `websocket_controller` |
| IVRv2 | `/event`, `/webhook`, `/rtc-event`, `/dtmf`, `/input` | `webhook_controller` |
| IVRv2 | `/start-call`, `/transfer`, `/hangup`, `/answer`, `/call_webhook` | `call_controller` |
| IVRv2 | `/ivr-structure`, `/ivr/{id}`, `/start-ivr` | `ivr_structure_controller` |

## Test

```bash
# All tests
poetry run pytest tests/ -v

# Unit tests only
poetry run pytest tests/unit/ -v

# Integration tests only
poetry run pytest tests/integration/ -v

# Security tests
poetry run pytest tests/security/ -v

# FSM parity regression (IVR behaviour)
poetry run pytest tests/regression/ -v

# With coverage report
poetry run pytest tests/ --cov=app --cov-report=term-missing

# Security scan
poetry run bandit -r app/ -ll
```

Expected: **1012 tests, 0 failures, 70% coverage, 0 bandit HIGH findings**.

## Consumers

Six background consumers start when `APP_MODE` is `consumer` or `all`:

| Consumer | Source | What it does |
|----------|--------|--------------|
| `AudioRecordingConsumer` | WebSocket audio frames | Buffers and writes WAV segments to Azure Blob |
| `AudioAnalysisConsumer` | WAV segments from above | VAD, hold detection, transcription → updates ConferenceState |
| `CallEventConsumer` | Azure SB `call_event_*` queue | Processes IVR call status updates via FSM |
| `DtmfConsumer` | Azure SB `dtmf_input_*` queue | Processes DTMF keypad input via FSM |
| `CallWebhookConsumer` | Azure SB `call_webhook_*` queue | Creates/updates call records from missed-call notifications |
| `ContentJobConsumer` | MongoDB pending jobs | FFmpeg audio transcode + TTS generation + Blob upload |

All consumers: 3x retry with exponential backoff on transient errors; dead-letter with reason on permanent failures.

## Migrations

Run before first production deployment, in order:

```bash
# 1. Unify users (teachers + students + tenants → users collection)
python migrations/001_unify_users.py --mongo-uri "$MONGO_DB_CONNECTION_STRING" --dry-run
python migrations/001_unify_users.py --mongo-uri "$MONGO_DB_CONNECTION_STRING"
python migrations/001_verify_unify_users.py --mongo-uri "$MONGO_DB_CONNECTION_STRING"

# 2. Add tenant-scoped compound indexes
python migrations/002_tenant_scoped_indexes.py --mongo-uri "$MONGO_DB_CONNECTION_STRING" --dry-run
python migrations/002_tenant_scoped_indexes.py --mongo-uri "$MONGO_DB_CONNECTION_STRING"
python migrations/002_verify_tenant_scoped_indexes.py --mongo-uri "$MONGO_DB_CONNECTION_STRING"
```

Each migration is idempotent. Rollback available for migration 001:

```bash
python migrations/001_rollback_unify_users.py --mongo-uri "$MONGO_DB_CONNECTION_STRING"
```

## Security

- Vonage webhook HMAC verification enforced in `production` mode (bypass in `development`)
- WebSocket control channel requires `WS_CONTROL_SECRET` header when set
- WebSocket connections rejected for unregistered conference IDs
- `GET /user/participants` requires authentication (was unprotected in legacy `backend-server`)
- All tenant-scoped resources enforce `assert_same_tenant` — cross-tenant access returns 403
- Conference mutating operations require ownership check — non-owner returns 403
- Passwords excluded from all API responses (`UserPublic` schema)
- Sensitive fields (keys, tokens, phone numbers) masked in structured logs

See `READINESS_REPORT.md` for full pre-production cutover checklist.
