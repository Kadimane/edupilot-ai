"""Shared test fixtures."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from edupilot_api.config import Settings
from edupilot_api.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    return Settings.model_validate(
        {
            "database_password": "test-only-password",
        }
    )


@pytest.fixture
def client(test_settings: Settings) -> Iterator[TestClient]:
    application = create_app(settings=test_settings)
    with TestClient(application) as test_client:
        yield test_client
