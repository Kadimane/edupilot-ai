"""FastAPI application entry point."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from os import environ

from dotenv import dotenv_values
from fastapi import FastAPI
from sqlalchemy import Engine
from starlette.middleware.cors import CORSMiddleware

from edupilot_api.ai import AIProvider, OpenAIProvider
from edupilot_api.api.ai import router as ai_router
from edupilot_api.api.approvals import router as approvals_router
from edupilot_api.api.attendance import router as attendance_router
from edupilot_api.api.health import router as health_router
from edupilot_api.api.operations import router as operations_router
from edupilot_api.api.schools import router as schools_router
from edupilot_api.authentication import OIDCAuthenticator
from edupilot_api.config import Settings, load_settings
from edupilot_api.database import create_database_engine, create_session_factory
from edupilot_api.logging_config import configure_logging
from edupilot_api.middleware.request_id import RequestIdMiddleware


def create_app(
    settings: Settings | None = None,
    database_engine: Engine | None = None,
    ai_provider: AIProvider | None = None,
) -> FastAPI:
    """Build the application, allowing settings and engine injection in tests."""
    engine = database_engine

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
        nonlocal engine
        app_settings = settings or load_settings()
        configure_logging(app_settings.log_level)
        if engine is None:
            engine = create_database_engine(app_settings)
        application.state.database_engine = engine
        application.state.settings = app_settings
        application.state.session_factory = create_session_factory(engine)
        if ai_provider is not None:
            application.state.ai_provider = ai_provider
        elif app_settings.ai_provider.lower() == "openai" and app_settings.ai_api_key is not None:
            application.state.ai_provider = OpenAIProvider(
                api_key=app_settings.ai_api_key.get_secret_value(),
                model=app_settings.ai_model,
            )
        else:
            application.state.ai_provider = None
        if app_settings.oidc_issuer and app_settings.oidc_audience and app_settings.oidc_jwks_url:
            application.state.oidc_authenticator = OIDCAuthenticator(app_settings)
        else:
            application.state.oidc_authenticator = None
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()

    application = FastAPI(
        title="EduPilot AI API",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.add_middleware(RequestIdMiddleware)
    cors_value = (
        settings.cors_allowed_origins
        if settings is not None
        else environ.get("CORS_ALLOWED_ORIGINS")
        or dotenv_values(".env").get("CORS_ALLOWED_ORIGINS")
        or ""
    )
    cors_origins = [origin.strip() for origin in cors_value.split(",") if origin.strip()]
    if cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Authorization", "Content-Type"],
        )
    application.include_router(health_router)
    application.include_router(schools_router)
    application.include_router(operations_router)
    application.include_router(ai_router)
    application.include_router(approvals_router)
    application.include_router(attendance_router)
    return application


app = create_app()
