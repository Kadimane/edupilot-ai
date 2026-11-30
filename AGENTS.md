# Repository Guidelines

## Project Structure & Module Organization

The FastAPI service is a modular Python package in `backend/src/edupilot_api/`; Alembic schema revisions live in `backend/migrations/versions/`. Backend tests are in `backend/tests/`. The React and TypeScript dashboard is under `frontend/src/`, with Vite configuration and browser test setup in `frontend/`. Docker Compose and root configuration support local PostgreSQL and Keycloak development. Keep secrets in ignored `.env` files; use the checked-in `.env.example` files for placeholders.

## Build, Test, and Development Commands

- `uv sync --frozen` installs the Python dependencies from the lockfile.
- `uv run uvicorn edupilot_api.main:app --app-dir backend/src --reload --port 8001` runs the API locally (requires configured PostgreSQL).
- `uv run alembic upgrade head` applies reviewed database migrations explicitly.
- `uv run pytest` runs backend tests; `uv run ruff check`, `uv run ruff format --check`, and `uv run mypy` check Python quality and types.
- From `frontend/`, `npm ci` installs locked dependencies, `npm run dev` starts Vite, `npm test` runs Vitest, `npm run lint` runs ESLint, and `npm run build` type-checks and builds the app.
- `docker compose up -d db keycloak` starts local database and identity services.

## Coding Style & Naming Conventions

Python targets 3.12, uses four-space indentation, and is formatted and linted by Ruff with a 100-character line limit. Keep backend modules and tests descriptive (`test_*.py`); use type annotations, especially at API and service boundaries. Frontend code is TypeScript/React: use `.tsx` for components and `.test.ts`/`.test.tsx` for Vitest tests. Run the relevant formatter/linter before submitting changes.

## Testing Guidelines

Add focused regression coverage alongside the affected feature. Backend tests use pytest; PostgreSQL integration tests accept only `127.0.0.1:55439/edupilot_ai_test` with user `edupilot_test` locally, or the GitHub Actions test service at `127.0.0.1:5432/edupilot_test` with that user. Use disposable test-only PostgreSQL instances; the fixture creates unique schemas and does not drop them. Never point `TEST_DATABASE_URL` at development or production. Frontend tests use Vitest with Testing Library and a jsdom setup. Run both test suites when changing behavior across the API and UI.

## Commit & Pull Request Guidelines

Recent history follows Conventional Commit prefixes such as `feat:`, `chore:`, and `fix:`; use an imperative, concise subject (for example, `fix: validate school membership`). Pull requests should explain the behavior and motivation, list relevant checks run, link related issues when applicable, and include screenshots for visible dashboard changes. Call out migration or configuration changes and update examples or documentation as needed.

## Security & Configuration

Never commit real credentials, tokens, or local `.env` files. Keep authentication fail-closed and school-scoped; do not add demo records or bypasses to make the UI appear authenticated. Migrations are operator-run and must not execute during API startup.
