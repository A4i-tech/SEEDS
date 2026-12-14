# Content Aggregator Partner Onboarding

How to create, verify, rotate and revoke an `integrationClients` entry for a content
aggregator partner. There is no admin UI for v1; onboarding is done with
`scripts/seed_content_aggregator_client.py`.

## Where it runs

Run the script from a developer checkout of this repository, inside `platform/`. It is not
part of the deployed image: the platform `Dockerfile` copies only `app/`, so
`scripts/` and `docs/` are not in the container.

## Prerequisites

- Python 3.12 and Poetry; `poetry install` in `platform/`.
- Network access and write permission to the target environment's MongoDB (VPN / IP allowlist
  as required).
- From the partner: a display name, the SEEDS `tenant_id`(s) they may access, and the scopes
  they need (default `content:read`).
- Access to the team secrets vault, to hand over the generated secret.
- `PLATFORM_URL` set to the base URL of the target environment's platform API (for example
  `https://<platform-host>`), for [Verify authentication](#verify-authentication).
- On Windows, a PowerShell or cmd terminal. Do not use Git Bash: its terminal is not detected as
  interactive, so the database-name confirmation cannot be shown (see `--yes` below).

## Environment

The script loads the platform `Settings`, so every setting that `Settings` requires must be
present even when the script does not use it.

| Variable | Required | Value for this script |
|---|---|---|
| `MONGO_DB_CONNECTION_STRING` (or `DB_CONNECTION`), or `--mongo-uri` for a local database | Yes | **Real.** Must include the database name: `mongodb[+srv]://[user:password@]host[:port]/<database>`. Set it for the current session only (see [Create the client](#create-the-client)). |
| `PASSWORD_SALT_ROUNDS` | No (default 10) | **Real.** Use the target environment's value. bcrypt stores the cost in the hash, so a different value still verifies, but keep it equal for consistent strength. |
| `AZURE_SERVICE_BUS_CONNECTION_STRING` | Yes, non-empty | **Placeholder is fine.** The script never connects to Service Bus. |
| `TRANSLATION_MODEL` | Yes while `TRANSLATION_PROVIDER` is `openai` (the default) | **Placeholder is fine.** Not used by the script. If you set `TRANSLATION_PROVIDER=azure` instead, `AZURE_TRANSLATION_KEY` and `TTS_REGION` become required (placeholders are fine). |

`SECRET_KEY` is not needed to create a client; tokens are signed by the running API.

### `.env` loading and choosing the right environment

- `Settings` reads a `.env` file from the **current directory** (`platform/.env` when you follow
  this runbook). Real environment variables override `.env` values.
- A local `.env` written for development can therefore point the script at the wrong database.
- To avoid this, set `MONGO_DB_CONNECTION_STRING` in the current session for any non-local
  environment, as shown in [Create the client](#create-the-client); it overrides `.env`.
- Before writing, the script prints the target with credentials and URI options removed, the
  database name, and where the URI came from (`--mongo-uri` or `platform settings`, meaning the
  environment or `.env`):

  ```
  Target:   mongodb+srv://cluster0.example.mongodb.net (from platform settings)
  Database: seeds
  Client:   name='Partner Name' tenant_ids=['<tenant_id>'] scopes=['content:read']
  Type the database name (seeds) to create this client:
  ```

  Check all three lines, then type the database name to continue. Anything else aborts and
  writes nothing.
- The script refuses a URI with no database name, or with a `<database>.<collection>` path.
  (The API falls back to `seeds_platform` when there is no database; name it explicitly.)

## Create the client

The examples read the MongoDB URI with a hidden prompt into a session variable and delete it
afterwards, so the password is not in the process list or in shell history.

PowerShell (Windows):

```powershell
cd platform
$env:AZURE_SERVICE_BUS_CONNECTION_STRING = "placeholder"
$env:TRANSLATION_MODEL = "placeholder"
$env:MONGO_DB_CONNECTION_STRING = [System.Net.NetworkCredential]::new("", (Read-Host -AsSecureString -Prompt "MongoDB URI with database")).Password
poetry run python -m scripts.seed_content_aggregator_client `
  --name "Partner Name" `
  --tenant-id "<tenant_id>" `
  --scope content:read `
  --created-by "<your-email>"
Remove-Item Env:MONGO_DB_CONNECTION_STRING
```

bash (Linux or macOS):

```bash
cd platform
read -rsp "MongoDB URI with database: " MONGO_DB_CONNECTION_STRING && echo
export MONGO_DB_CONNECTION_STRING
AZURE_SERVICE_BUS_CONNECTION_STRING=placeholder TRANSLATION_MODEL=placeholder \
poetry run python -m scripts.seed_content_aggregator_client \
  --name "Partner Name" \
  --tenant-id "<tenant_id>" \
  --scope content:read \
  --created-by "<your-email>"
unset MONGO_DB_CONNECTION_STRING
```

For a local database without a password you can pass `--mongo-uri "mongodb://127.0.0.1:27017/<database>"`
instead. Do not use `--mongo-uri` for a URI that contains a password: command-line arguments are
visible in the process list and saved in shell history.

Options:

- `--tenant-id` and `--scope` can be repeated. Surrounding whitespace is removed from the name
  and tenant IDs, and repeated tenant IDs or scopes are dropped (order kept). Blank values and
  scopes containing whitespace are rejected before connecting.
- Tenant IDs are **not** checked against any registry; there is no confirmed tenant registry for
  this integration. Double-check them with the partner.
- `--yes` skips the confirmation prompt. It is required when stdin is not interactive (for
  example in a pipeline). If the script says stdin is not interactive while you are typing in a
  terminal (Git Bash on Windows), switch to PowerShell or cmd instead of adding `--yes`; the
  database-name confirmation is the main guard against writing to the wrong database.
- `--force` creates a client even if a duplicate exists (see below).

Output (stdout; the prompts and warnings go to stderr):

```
client_id=<uuid>
client_secret=<secret>
```

### Duplicate protection

An **active** client is treated as a duplicate when its name matches case-insensitively (after
trimming) and it has the same set of tenant IDs (order and repeats ignored). Scopes are not part
of the comparison. A duplicate is refused unless `--force` is passed.

This is a read-then-insert check without a database constraint. It protects against re-running
the script by mistake, not against two operators onboarding the same partner at the same moment.
Coordinate onboarding in the team channel.

## One-time secret display

- The secret is shown **once**. Only its bcrypt hash is stored; it cannot be recovered.
- Copy both values straight into the secrets vault and share them with the partner through the
  vault (or another approved secret-sharing channel). Never paste the secret into chat,
  tickets, email or logs, and clear your terminal scrollback afterwards.
- Do not redirect the script's stdout to a file unless that file is deleted immediately after
  the values are in the vault.
- If the secret is lost, rotate the client (below).

## Verify authentication

PowerShell:

PowerShell (prints the status, the `Cache-Control` header and the response field names, not the
tokens):

```powershell
$body = @{ client_id = "<client_id>"; client_secret = "<client_secret>" } | ConvertTo-Json
$response = Invoke-WebRequest -Method Post -Uri "$env:PLATFORM_URL/v1/auth/token" `
  -ContentType "application/json" -Body $body -UseBasicParsing
$response.StatusCode
$response.Headers["Cache-Control"]
($response.Content | ConvertFrom-Json).PSObject.Properties.Name
```

bash (`-i` prints the response headers; the body contains live tokens, so do not paste it
anywhere):

```bash
curl -sS -i -X POST "$PLATFORM_URL/v1/auth/token" \
  -H "Content-Type: application/json" \
  -d '{"client_id":"<client_id>","client_secret":"<client_secret>"}'
```

Expected: HTTP 200 with `access_token`, `refresh_token`, `token_type` (`Bearer`) and
`expires_in`, plus `Cache-Control: no-store`.

| Response | Meaning |
|---|---|
| `401 UNAUTHORIZED` | Wrong secret, unknown `client_id` (both return `Invalid client credentials`), or the client was created in a different database than the API uses. |
| `403 TENANT_NOT_ALLOWED` | The client is revoked. |
| `429 RATE_LIMITED` | More than 10 token requests for this `client_id` in 60 seconds (see below). |

### Token rate limit

`POST /v1/auth/token` allows 10 requests per `client_id` per rolling 60 seconds. The counter is
kept **in memory in each API process**: it is not shared between workers or replicas (so the
effective limit is 10 × number of processes) and it resets when a process restarts. Every
request counts, including ones with wrong credentials, because the limit is checked before the
credentials are.

## Rotate the secret

There is no in-place rotation. Issue a new client and retire the old one:

1. Create a new client with the same name, tenants and scopes, adding `--force`.
2. Hand the new credentials to the partner and wait for them to switch over.
3. Revoke the old `client_id` (below).

## Revoke a client

```javascript
db.integrationClients.updateOne(
  { client_id: "<client_id>" },
  { $set: { status: "revoked", updated_at: new Date() } }
)
```

After this:

- `POST /v1/auth/token` returns `403 TENANT_NOT_ALLOWED`.
- `POST /v1/auth/token/refresh` with a refresh token issued before the revocation returns
  `403 TENANT_NOT_ALLOWED`. The presented refresh token is consumed in the process, so retrying it
  returns `401 Invalid refresh token`.
- Access tokens already issued are not revoked and stay valid until they expire
  (`CONTENT_AGGREGATOR_ACCESS_TOKEN_EXPIRES_IN`, default 15 minutes).

## Troubleshooting MongoDB connections

| Message | Likely cause |
|---|---|
| `Cannot identify the target database` | The URI cannot be parsed or names no database: no `/<database>` path, a `/<database>.<collection>` path, no host, a scheme other than `mongodb` / `mongodb+srv`, or an unescaped `@`, `/` or `:` in the username or password. Percent-encode those characters (for example with Python's `urllib.parse.quote_plus`). For `mongodb+srv`, a failed DNS lookup of the cluster name also gives this message. The URI is never echoed. |
| `Invalid MongoDB URI (...)` | The driver rejected the connection settings (`ConfigurationError`) when connecting. The details are withheld because they can contain parts of the URI; check the URI options. |
| `MongoDB error (ServerSelectionTimeoutError)` after about 30 seconds | Host unreachable: VPN, IP allowlist, firewall, or a wrong host name. |
| `MongoDB error (OperationFailure): Authentication failed` | Wrong username, password or `authSource`. |
| `Invalid platform settings (ValidationError): azure_service_bus_connection_string: Field required`, or `Invalid platform settings (ValidationError): settings: Value error, TRANSLATION_MODEL is empty. …` | Required settings are missing; see [Environment](#environment). |

Nothing is written when any of these errors occur.

## Initial webhook

Not supported yet. Partner webhook registration lands with A4i-tech/SEEDS#291; this runbook
will be updated when it is merged.

## NFR values

| Value | Status |
|---|---|
| Token rate limit 10 / 60 s per `client_id`, per process | Verified in code (`app/platform/auth/rate_limit.py`) |
| Access token 15 min, refresh token 30 days | Verified in code (`app/platform/settings.py` defaults) |
| API rate limits, maximum webhook count, webhook retry attempts (spec NFR-01 to NFR-11) | **Unverified.** The Docmost specification ("SEEDS 2.0 – Content Aggregators – Integration Technical Specification") has not been checked against these values. |
