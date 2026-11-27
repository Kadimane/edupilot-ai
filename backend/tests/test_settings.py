"""Tests for validated application configuration."""

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy.engine import make_url

from edupilot_api.config import Settings, load_settings


def test_database_url_safely_handles_special_characters_in_credentials() -> None:
    settings = Settings(
        database_user="school user",
        database_password=SecretStr("p@ss:/word?"),
        database_host="localhost",
        database_name="edupilot",
    )

    url = settings.database_url()
    parsed = make_url(url.render_as_string(hide_password=False))

    assert parsed.username == "school user"
    assert parsed.password == "p@ss:/word?"
    assert parsed.drivername == "postgresql+psycopg"


def test_database_password_is_required() -> None:
    with pytest.raises(ValidationError, match="database_password"):
        Settings.model_validate({"database_password": None})


def test_settings_load_secret_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_PASSWORD", "configured-test-secret")

    settings = load_settings()

    assert settings.database_password.get_secret_value() == "configured-test-secret"
