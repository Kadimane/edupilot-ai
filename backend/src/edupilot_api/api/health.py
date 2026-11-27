"""Liveness and PostgreSQL readiness routes."""

import logging
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse

from edupilot_api.database import check_database

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


class HealthResponse(BaseModel):
    """Public health response without internal dependency details."""

    status: Literal["live", "ready", "not_ready"]


@router.get("/live", response_model=HealthResponse)
def liveness() -> HealthResponse:
    """Report that the application process can serve requests."""
    return HealthResponse(status="live")


@router.get("/ready", response_model=HealthResponse)
def readiness(request: Request) -> JSONResponse:
    """Report readiness only when PostgreSQL accepts a bounded query."""
    engine: Engine = request.app.state.database_engine
    try:
        check_database(engine)
    except SQLAlchemyError:
        logger.warning("Database readiness check failed")
        return JSONResponse(
            status_code=503,
            content=HealthResponse(status="not_ready").model_dump(),
        )
    return JSONResponse(
        status_code=200,
        content=HealthResponse(status="ready").model_dump(),
    )
