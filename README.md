# EduPilot AI

EduPilot AI is an intelligent school operations assistant. The project includes
a typed FastAPI service, PostgreSQL persistence and migrations,
provider-independent OIDC authentication, school-scoped operational APIs, a
provider-abstraction-based AI chat route, request-correlated structured logs,
health checks, and a responsive React operations dashboard.

## Architecture

The backend is a modular Python package under `backend/src/edupilot_api`.
FastAPI exposes HTTP routes; Pydantic Settings reads environment configuration;
SQLAlchemy connects to PostgreSQL using `psycopg`. SQLAlchemy sessions and
transactions are scoped to requests. Alembic migrations are invoked explicitly
and are not run during API startup. Request IDs are held in a `ContextVar`,
included in the response `X-Request-ID` header, and attached to structured JSON
log records. Readiness runs a short-timeout `SELECT 1` check; the public
response and ordinary application log do not include database exception
details. The React + TypeScript frontend lives in `frontend/`; it uses the
existing school-scoped API and does not contain synthetic production records.

## Requirements

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- Node.js 20.19+ (or 22.12+) and npm
- Docker Engine and Docker Compose for container-based development

Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`.
`uv sync --frozen` installs the locked runtime and development dependency set.
Frontend dependencies are pinned by `frontend/package-lock.json`; install them
with `npm ci` from `frontend/`.

## Local setup

```bash
cp .env.example .env
```

Replace the `DATABASE_PASSWORD` and `KEYCLOAK_ADMIN_PASSWORD` placeholders in
the ignored `.env` with separate, locally chosen passwords. The Keycloak value
sets the local Admin Console password for the `admin` account. Never put
production credentials in `.env.example` or commit a real `.env`. If a password
contains `$`, use a single-quoted value in `.env` so Compose does not
interpolate it.

Install dependencies and run the API:

```bash
uv sync --frozen
uv run uvicorn edupilot_api.main:app --app-dir backend/src --reload --port 8001
```

The local application expects a reachable PostgreSQL instance at the configured
host and port. Use the Compose setup below for a ready-to-use local database.
Apply reviewed schema migrations explicitly with `uv run alembic upgrade head`.
The command is not part of API startup.

## Docker Compose

Start PostgreSQL and local HTTPS Keycloak:

```bash
mkdir -p certs
mkcert -install
mkcert -cert-file certs/localhost+2.pem -key-file certs/localhost+2-key.pem localhost 127.0.0.1 ::1 keycloak
export MKCERT_CAROOT="$(mkcert -CAROOT)"
docker compose up -d db keycloak
```

Install `mkcert` using your operating system's package instructions first. These
commands create the certificate files at the paths mounted by Compose and add
the local CA to the host trust store. Keep `localhost+2-key.pem` and the mkcert
CA private key on your machine; never commit or share private keys. The
certificate files are intentionally ignored by Git.

Run the API on the host with the local Keycloak JWKS endpoint configured in
`.env`; the API is bound to `127.0.0.1:8001`. Running it on the host preserves
TLS hostname verification for `https://localhost:8443`. PostgreSQL uses the pinned
`postgres:16-alpine` image, a persistent named volume, and a `pg_isready` check.
The API waits for PostgreSQL health and has its own readiness health check.

Useful container commands:

```bash
docker compose ps
docker compose logs -f api
docker compose down
```

For an API running on the host, use `https://localhost:8443` for both
`OIDC_ISSUER` and `OIDC_JWKS_URL`. In Docker Compose, `localhost` means the API
container itself. The Compose API therefore fetches signing keys from
`https://keycloak:8443` while preserving the public issuer in tokens as
`https://localhost:8443/realms/edupilot`. Compose mounts the mkcert root CA
read-only and adds it to the API's system CA bundle, so normal TLS validation
remains enabled. Set `MKCERT_CAROOT` to the output of `mkcert -CAROOT` before
starting Compose if it is not already exported. The Keycloak certificate must
include `keycloak` as a subject alternative name, as in the command above.

To run the API in Compose, start all three services with
`docker compose up -d db keycloak api`. The host-run API command below continues
to use the public `localhost` JWKS endpoint configured for host access.

`docker compose down` preserves the database volume. Removing persistent data
requires an explicit volume-removal command; do this only when local data can be
discarded.

## Frontend setup and complete local run

The browser app uses an OIDC Authorization Code + PKCE public client. There is
no local-password login or authentication bypass. Configure a client in the
same trusted OIDC provider used by the API, enable the authorization-code flow
and PKCE (`S256`), and register `http://localhost:5173` as a redirect URI.
The client must be allowed to request the API audience configured in
`OIDC_AUDIENCE`. Configure discovery and token-endpoint CORS for the local
frontend origin if the provider requires it.

The root `.env.example` contains local Keycloak issuer, API audience, JWKS, and
password placeholders. Keep the OIDC values aligned with the realm. Configure
the browser client:

```bash
cp frontend/.env.example frontend/.env
```

Set `VITE_OIDC_ISSUER`, `VITE_OIDC_CLIENT_ID`, and `VITE_OIDC_AUDIENCE` in
`frontend/.env`. The audience must match the backend `OIDC_AUDIENCE`. The
frontend uses a transient PKCE verifier during sign-in and keeps the access
token in memory only; refresh the page or sign out to clear the session.

### One-time Keycloak setup

In the `edupilot` realm, configure `edupilot-frontend` as a public OpenID
Connect client: turn client authentication off, enable Standard Flow, require
PKCE with `S256`, and leave Direct Access Grants off. Register
`http://localhost:5173` as both a valid redirect URI and a valid post-logout
redirect URI, and add the exact origin `http://localhost:5173` to Web Origins.

Keycloak does not turn the `VITE_OIDC_AUDIENCE` value into a token claim by
itself. Add an Audience protocol mapper to this client (or a default client
scope assigned to it) with custom audience `edupilot-api` and “Add to access
token” enabled. The API rejects tokens whose signed `aud` claim does not
include `edupilot-api`.

Create a local Keycloak user through the Admin Console and set that user's
password there; do not put a user password in this repository or provisioning
command. Copy the user's Keycloak ID (the OIDC `sub`) and use it in the
operator provisioning command below. Provisioning creates the school and first
`school_admin` membership in PostgreSQL; it does not create or authenticate a
Keycloak account.

Start the full local application in this order. The database migration is an
explicit operator command, not part of application startup:

```bash
cp .env.example .env
# Replace DATABASE_PASSWORD and KEYCLOAK_ADMIN_PASSWORD with local-only values.
# Configure AI_API_KEY only if you want live AI responses.
uv sync --frozen
docker compose up -d db keycloak
DATABASE_PORT=5434 uv run alembic upgrade head
uv run uvicorn edupilot_api.main:app --app-dir backend/src --host 127.0.0.1 --port 8001
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

The frontend's default `/api` URL is proxied by Vite to
`http://127.0.0.1:8001`; set `VITE_API_PROXY_TARGET` to override that local
target. For a separately hosted frontend, set `VITE_API_BASE_URL` to the API
origin and set the comma-separated `CORS_ALLOWED_ORIGINS` in the root `.env`
to the exact browser origin(s). CORS does not enable credentials or bypass
authorization.

The API must have OIDC configured and the user's OIDC subject must already be
provisioned with an active school membership. An administrator provisions the
first school and administrator using the `edupilot-provision-school` command
described below. The UI shows setup/access errors rather than simulating a
successful sign-in. AI replies require a configured `AI_API_KEY`; without it,
the backend returns an explicit 503 and the frontend displays that error.

Frontend checks:

```bash
cd frontend
npm run lint
npm test
npm run build
```

## Development commands

```bash
uv run ruff format
uv run ruff format --check
uv run ruff check
uv run mypy
uv run pytest
```

The test suite uses a mocked database connectivity check for readiness cases,
while PostgreSQL integration tests use a unique schema in a strictly
allowlisted test database. Locally, the fixture accepts only
`127.0.0.1:55439/edupilot_ai_test` with user `edupilot_test`; in GitHub Actions,
it accepts only the job's `127.0.0.1:5432/edupilot_test` service with the same
test user. It rejects all other targets before connecting. Use a disposable
PostgreSQL instance with test-only credentials; never point `TEST_DATABASE_URL`
at development or production. The fixture does not drop its schemas, so the
local test instance must use temporary storage and be stopped after the run.
For a local isolated run:

```bash
set -eu
TEST_DB_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
docker run --rm -d --name edupilot-ai-pg-test \
  --publish 127.0.0.1:55439:5432 \
  --tmpfs /var/lib/postgresql/data:rw,noexec,nosuid,size=512m \
  --env POSTGRES_USER=edupilot_test \
  --env "POSTGRES_PASSWORD=$TEST_DB_PASSWORD" \
  --env POSTGRES_DB=edupilot_ai_test \
  postgres:16-alpine
cleanup() { docker stop edupilot-ai-pg-test >/dev/null 2>&1 || true; }
trap cleanup EXIT
for attempt in $(seq 1 30); do
  if docker exec edupilot-ai-pg-test pg_isready -U edupilot_test -d edupilot_ai_test >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec edupilot-ai-pg-test pg_isready -U edupilot_test -d edupilot_ai_test >/dev/null
TEST_DATABASE_URL="postgresql+psycopg://edupilot_test:${TEST_DB_PASSWORD}@127.0.0.1:55439/edupilot_ai_test" \
  uv run pytest backend/tests/test_postgres_integration.py
```

CI starts its own disposable PostgreSQL 16 service. The suite also covers OIDC
claim validation, auth fail-closed behavior, database constraints, tenant
scope, health behavior, request IDs, settings, and URL credential encoding.

## Configuration

| Variable | Default | Description |
|---|---:|---|
| `DATABASE_USER` | `edupilot` | PostgreSQL username |
| `DATABASE_PASSWORD` | Required | Local PostgreSQL password; store in ignored `.env` |
| `KEYCLOAK_ADMIN_PASSWORD` | Required for Compose Keycloak | Local-only bootstrap password for the Keycloak `admin` account |
| `DATABASE_NAME` | `edupilot` | PostgreSQL database name |
| `DATABASE_HOST` | `localhost` | PostgreSQL hostname (Compose overrides to `db`) |
| `DATABASE_PORT` | `5434` | PostgreSQL host port |
| `API_PORT` | `8001` | Host port for the API in Compose |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `OIDC_ISSUER` | unset | Exact trusted OIDC issuer; required for protected routes |
| `OIDC_AUDIENCE` | unset | API audience expected in access tokens |
| `OIDC_JWKS_URL` | unset | Trusted provider JWKS endpoint |
| `AI_PROVIDER` | `openai` | Configured provider (`openai` is currently supported) |
| `AI_API_KEY` | unset | OpenAI API key; required only to enable AI responses |
| `AI_MODEL` | `gpt-4o-mini` | Model identifier sent to the AI provider |
| `CORS_ALLOWED_ORIGINS` | empty | Optional comma-separated browser origins for a separately hosted frontend |

The password is represented as a Pydantic `SecretStr` and the SQLAlchemy URL is
constructed with `URL.create`, so credential special characters are handled
without manual URL concatenation.

Protected routes validate bearer JWT signatures against the configured JWKS,
issuer, and audience. Authentication configuration is fail-closed; there is no
development authentication bypass. Only previously provisioned OIDC identities
can authenticate, and users cannot create schools or grant themselves roles.
An operator provisions the initial school administrator with
`edupilot-provision-school`; additional identities can be registered without
roles using `edupilot-provision-user`. School administrators can then grant
those users membership roles in their school.

## School-scoped API

- `GET /schools` — list active schools for the authenticated user's active
  memberships.
- `/schools/{school_id}/memberships` — list and grant memberships as a school
  administrator; memberships are deactivated rather than deleted.
- `/schools/{school_id}/students` — list/create students and update a student's
  display name or active status.
- `/schools/{school_id}/guardians` and
  `/schools/{school_id}/students/{student_id}/guardians` — manage minimal,
  school-scoped guardian records and links.
- `/schools/{school_id}/classes` — list classes and create classes as a school
  administrator.
- `/schools/{school_id}/enrollments` — list, create, and update enrollment
  lifecycle status while preserving history.
- `GET /schools/{school_id}/membership` — return the caller's own active
  membership role for presentation in the frontend.
- `GET /schools/{school_id}/attendance/summary` — return school-scoped,
  date-bounded attendance counts (last 30 days by default); administrator and
  teacher roles only.

Every school route checks the authenticated user's active membership, and
database queries include the authorized school scope. Composite foreign keys
provide an additional database-level tenant consistency check.

## AI assistant API

- `POST /schools/{school_id}/ai/chat` — send a question and optional bounded
  conversation history to the authenticated school's assistant.

The assistant uses a provider interface with the official OpenAI Python SDK
adapter. `AI_PROVIDER=openai`, `AI_API_KEY`, and `AI_MODEL` configure it.
Provider calls use a bounded timeout, SDK retries, and response token limit.
The server starts normally when `AI_API_KEY` is absent; the chat endpoint
returns HTTP 503 with a configuration message until the key is configured.
Provider errors return HTTP 502.

Available read-only tools:

- `list_classes` — active class names and identifiers.
- `search_students` — search active students by display name, returning only
  the name and internal student ID.
- `student_enrollments` — enrollment statuses and dates for a student.
- `attendance_summary` — attendance counts grouped by status and date range.
- `assessment_grade_summary` — up to 20 recent scores, without teacher feedback.
- `operational_summary` — active student/class totals and enrollment/attendance
  counts by status.
- `propose_approval_request` — create a pending request for a supported
  sensitive action when explicitly asked; it cannot approve or execute it.

Every tool call rechecks the caller's active membership and role, and queries
are scoped to the route's verified school. The model cannot provide school or
user identity, submit SQL, or invoke unregistered functions. There are no
tools that approve or execute sensitive operations. Its sole proposal tool can
create a pending approval request only when asked; a different active school
administrator must approve it. Attendance and grade details require an
administrator or teacher role; other read tools allow any active school role.
Prompt instructions and conversation history are treated as untrusted; student
information is minimized. Do not send sensitive records in prompts.
Conversation history is caller-supplied and is not stored by the service.

## Sensitive operation approvals

The following existing mutations now return HTTP 202 and create a pending
approval rather than changing the record immediately: membership role grants
and changes, membership deactivation, student deactivation, and enrollment
status changes. Pending requests expire after 24 hours.

- `POST /schools/{school_id}/approvals` — create a validated pending proposal.
- `GET /schools/{school_id}/approvals/pending` — list pending requests (school
  administrator only).
- `POST /schools/{school_id}/approvals/{approval_id}/approve` — approve and
  execute atomically.
- `POST /schools/{school_id}/approvals/{approval_id}/reject` — reject.
- `GET /schools/{school_id}/approvals/{approval_id}/audit` — view preserved
  request, decision, expiration, and execution events (school administrator
  only).
- `GET /schools/{school_id}/approvals/history` — return the 100 most recent
  school-scoped approval requests and their audit events (school administrator
  only).

Only a different active school administrator may approve or reject. The service
revalidates both approver and requester membership immediately before execution,
scopes the request and target to the path school, and locks the request row.
Execution and audit events share a transaction; retries on an executed request
return its existing result without repeating the action. Rejections and expired
requests remain in history. The approval model and audit table are introduced
by Alembic revision `d8e41f69c302`; review it and apply explicitly with
`uv run alembic upgrade head`.

For the supported host-based run, set the local database and Keycloak passwords
in `.env`, then follow the complete local run sequence above. If you run the API
inside Compose, use `https://keycloak:8443/realms/edupilot/protocol/openid-connect/certs`
for `OIDC_JWKS_URL`, keep `OIDC_ISSUER` matched to the issuer in tokens, and
configure the API container to trust the local certificate CA. The default
Compose setup does not mount that CA, so the host-based API command is the
ready-to-run option.

Provision an administrator using the subject asserted by your trusted OIDC
provider (replace the sample values):

```bash
DATABASE_PORT=5434 uv run edupilot-provision-school \
  --slug demo-school \
  --school-name "Demo School" \
  --admin-email admin@example.test \
  --admin-issuer '<configured OIDC_ISSUER URL>' \
  --admin-subject '<OIDC subject>'
```

### Development sample school

After applying the reviewed migrations explicitly, run the development seed
against a local database. The command requires an explicit development/test
marker, a loopback database host, a recognized development database name, and
`OIDC_ISSUER`. It reads connection settings from the process environment and
does not load `.env`, apply migrations, or change records that conflict with
its sample definitions.

Set `DATABASE_USER`, `DATABASE_PASSWORD`, `DATABASE_NAME`, and `OIDC_ISSUER` in
the shell first. The local Compose defaults are `edupilot` and
`https://localhost:8443/realms/edupilot` for the database name and issuer. The
seed command does not load `.env`.

In the local Keycloak Admin Console at `https://localhost:8443`, select the
existing `edupilot` realm. Under **Users**, create each account below using its
email as its username and email address. Save the user, set its password under
**Credentials**, then open its **Details** page and copy the generated **ID**.
The API receives that Keycloak user ID as the OIDC `sub` claim. Use each
account's actual ID; do not use its email or username as the subject.

The sample identities are:

| Role | Email | OIDC subject environment variable |
|---|---|---|
| School administrator | `admin@willow-creek.example.test` | `SEED_ADMIN_SUBJECT` |
| Teacher | `maya@willow-creek.example.test` | `SEED_TEACHER_MAYA_SUBJECT` |
| Teacher | `daniel@willow-creek.example.test` | `SEED_TEACHER_DANIEL_SUBJECT` |

Export the three copied IDs in the shell where you will run the seed:

```bash
export SEED_ADMIN_SUBJECT='<copied administrator user ID>'
export SEED_TEACHER_MAYA_SUBJECT='<copied Maya user ID>'
export SEED_TEACHER_DANIEL_SUBJECT='<copied Daniel user ID>'
```

After configuring the local database and identity-provider environment
variables, run the seed:

```bash
EDUPILOT_SEED_ENV=development \
DATABASE_HOST=127.0.0.1 DATABASE_PORT=5434 DATABASE_NAME=edupilot \
OIDC_ISSUER=https://localhost:8443/realms/edupilot \
uv run edupilot-dev-seed
```

The command requires all three subject variables and fails before connecting
if any is missing or blank. Do not put the database password in the command;
keep it set in the shell environment.

EduPilot authenticates through OIDC; its user model has no password field or
password hashing. Set passwords in Keycloak to sign in. The seed creates one
school, three classes, 15 students, enrollment, attendance, and a small
gradebook. Re-running it is safe; conflicting existing sample records cause an
error rather than being overwritten.

Obtain a valid bearer token from that OIDC provider and the school ID from
`GET /schools`, set them below, then call the assistant:

```bash
ACCESS_TOKEN='<valid OIDC access token>'
SCHOOL_ID='<school ID>'
curl "http://127.0.0.1:8001/schools/$SCHOOL_ID/ai/chat" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"message":"Summarize attendance for a student named Alex"}'
```

Run `uv run pytest` to test without making live provider calls or requiring an
API key.

## Health and API documentation

- `GET /health/live` — process liveness, independent of PostgreSQL.
- `GET /health/ready` — PostgreSQL-backed readiness; returns HTTP 503 with a
  generic response when the database check fails.
- `GET /docs` — interactive FastAPI OpenAPI documentation.

## CI

GitHub Actions uses Python 3.12 and the committed `uv.lock` to run formatting,
linting, mypy, and pytest. No OpenAI key or live provider call is needed.
