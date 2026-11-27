FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8.15 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:${PATH}"

WORKDIR /app

COPY pyproject.toml uv.lock ./

RUN uv sync --frozen --no-dev --no-install-project \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app \
    && chown -R app:app /app

COPY --chown=app:app backend/src ./backend/src
COPY --chown=app:app alembic.ini ./alembic.ini
COPY --chown=app:app backend/migrations ./backend/migrations

ENV PYTHONPATH=/app/backend/src

USER app

EXPOSE 8000

CMD ["uvicorn", "edupilot_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
