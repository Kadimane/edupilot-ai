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

Replace the placeholder `DATABASE_PASSWORD` in the ignored `.env` with a
locally chosen password. The same value is used by PostgreSQL and the API.
Never put production credentials in `.env.example` or commit a real `.env`.
If the password contains `$`, use a single-quoted value in `.env` so Compose
does not interpolate it.

Install dependencies and run the API:

```bash
uv sync --frozen
uv run uvicorn edupilot_api.main:app --app-dir backend/src --reload
```

The local application expects a reachable PostgreSQL instance at the configured
host and port. Use the Compose setup below for a ready-to-use local database.
Apply reviewed schema migrations explicitly with `uv run alembic upgrade head`.
The command is not part of API startup.

## Docker Compose

Start the API and PostgreSQL:

```bash
docker compose up --build
```

The API is bound to `127.0.0.1:8000` by default. PostgreSQL uses the pinned
`postgres:16-alpine` image, a persistent named volume, and a `pg_isready` check.
The API waits for PostgreSQL health and has its own readiness health check.

Useful container commands:

```bash
docker compose ps
docker compose logs -f api
docker compose down
```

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

Set `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, and (if using the AI
assistant) `AI_API_KEY` in the ignored root `.env`. Then configure the browser
client:

```bash
cp frontend/.env.example frontend/.env
```

Set `VITE_OIDC_ISSUER`, `VITE_OIDC_CLIENT_ID`, and `VITE_OIDC_AUDIENCE` in
`frontend/.env`. The audience must match the backend `OIDC_AUDIENCE`. The
frontend uses a transient PKCE verifier during sign-in and keeps the access
token in memory only; refresh the page or sign out to clear the session.

Start the full local application in this order. The database migration is an
explicit operator command, not part of application startup:

```bash
cp .env.example .env
# Set DATABASE_PASSWORD and the OIDC/AI settings in .env.
uv sync --frozen
docker compose up -d db
DATABASE_PORT=5433 uv run alembic upgrade head
docker compose up --build -d api
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

The frontend's default `/api` URL is proxied by Vite to
`http://127.0.0.1:8000`; set `VITE_API_PROXY_TARGET` to override that local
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
while PostgreSQL integration tests use a unique temporary schema inside the
database named by `TEST_DATABASE_URL`. The integration fixture accepts only a
PostgreSQL database named `test` or ending in `_test`. CI starts a disposable
PostgreSQL 16 service for these tests. The suite also covers OIDC claim
validation, auth fail-closed behavior, database constraints, tenant scope,
health behavior, request IDs, settings, and URL credential encoding.

## Configuration

| Variable | Default | Description |
|---|---:|---|
| `DATABASE_USER` | `edupilot` | PostgreSQL username |
| `DATABASE_PASSWORD` | Required | Local PostgreSQL password; store in ignored `.env` |
| `DATABASE_NAME` | `edupilot` | PostgreSQL database name |
| `DATABASE_HOST` | `localhost` | PostgreSQL hostname (Compose overrides to `db`) |
| `DATABASE_PORT` | `5432` | PostgreSQL port |
| `API_PORT` | `8000` | Host port for the API in Compose |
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

To run locally, set the database password, trusted OIDC issuer/audience/JWKS,
`AI_PROVIDER`, `AI_API_KEY`, and `AI_MODEL` in the ignored `.env` file. The
Compose API container receives both OIDC and AI settings. Start and migrate the
local database, then start the API:

```bash
uv sync --frozen
docker compose up -d db
DATABASE_PORT=5433 uv run alembic upgrade head
docker compose up --build -d api
```

Provision an administrator using the subject asserted by your trusted OIDC
provider (replace the sample values):

```bash
DATABASE_PORT=5433 uv run edupilot-provision-school \
  --slug demo-school \
  --school-name "Demo School" \
  --admin-email admin@example.test \
  --admin-issuer '<configured OIDC_ISSUER URL>' \
  --admin-subject '<OIDC subject>'
```

Obtain a valid bearer token from that OIDC provider and the school ID from
`GET /schools`, set them below, then call the assistant:

```bash
ACCESS_TOKEN='<valid OIDC access token>'
SCHOOL_ID='<school ID>'
curl "http://127.0.0.1:8000/schools/$SCHOOL_ID/ai/chat" \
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
