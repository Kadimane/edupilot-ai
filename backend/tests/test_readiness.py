"""Tests for PostgreSQL readiness behavior."""

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from edupilot_api.api import health
from edupilot_api.config import Settings
from edupilot_api.main import create_app


def test_readiness_reports_ready_when_database_check_succeeds(
    monkeypatch: pytest.MonkeyPatch,
    test_settings: Settings,
) -> None:
    monkeypatch.setattr(health, "check_database", lambda _: None)
    with TestClient(create_app(settings=test_settings)) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_hides_database_error_and_logs_no_connection_details(
    monkeypatch: pytest.MonkeyPatch,
    test_settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail_with_database_error(_: Engine) -> None:
        raise OperationalError(
            "connect",
            {},
            Exception("secret-host/password-should-not-be-logged"),
        )

    monkeypatch.setattr(health, "check_database", fail_with_database_error)
    with (
        TestClient(create_app(settings=test_settings)) as client,
        caplog.at_level(logging.WARNING),
    ):
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert "secret-host" not in response.text
    assert "password-should-not-be-logged" not in caplog.text
    assert "Database readiness check failed" in caplog.text
