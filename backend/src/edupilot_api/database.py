"""PostgreSQL engine construction and readiness connectivity check."""

from collections.abc import Generator

from fastapi import Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from edupilot_api.config import Settings

READINESS_STATEMENT_TIMEOUT = "1000ms"


def create_database_engine(settings: Settings) -> Engine:
    """Create the PostgreSQL engine with bounded connection and pool waits."""
    return create_engine(
        settings.database_url(),
        connect_args={"connect_timeout": 2},
        pool_pre_ping=True,
        pool_timeout=1,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create the application session factory for request-scoped transactions."""
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_database_session(request: Request) -> Generator[Session, None, None]:
    """Provide one session and transaction per request."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session, session.begin():
        yield session


def check_database(engine: Engine) -> None:
    """Run a bounded read-only query to verify PostgreSQL connectivity."""
    with engine.connect() as connection, connection.begin():
        connection.execute(text(f"SET LOCAL statement_timeout = '{READINESS_STATEMENT_TIMEOUT}'"))
        connection.execute(text("SELECT 1"))
