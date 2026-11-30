"""Tests for fail-closed OIDC token verification."""

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine

from edupilot_api import authentication
from edupilot_api.authentication import (
    AuthenticationUnavailable,
    InvalidAccessToken,
    OIDCAuthenticator,
)
from edupilot_api.config import Settings
from edupilot_api.main import create_app


class StaticSigningKey:
    def __init__(self, key: Any) -> None:
        self.key = key


class StaticJWKSClient:
    key: Any

    def __init__(self, *_: Any, **__: Any) -> None:
        del _, __

    def get_signing_key_from_jwt(self, _: str) -> StaticSigningKey:
        return StaticSigningKey(self.key)


@pytest.fixture
def oidc_keys(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    StaticJWKSClient.key = private_key.public_key()
    monkeypatch.setattr(authentication, "PyJWKClient", StaticJWKSClient)
    return private_key, private_key.public_key()


def build_token(private_key: Any, **claims: Any) -> str:
    now = datetime.now(UTC)
    payload = {
        "iss": "https://identity.example/",
        "aud": "edupilot-api",
        "sub": "provider-user-123",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        **claims,
    }
    return jwt.encode(payload, private_key, algorithm="RS256")


def test_oidc_validates_signature_issuer_audience_and_subject(oidc_keys: tuple[Any, Any]) -> None:
    private_key, _ = oidc_keys
    settings = Settings(
        database_password=SecretStr("test-only"),
        oidc_issuer="https://identity.example/",
        oidc_audience="edupilot-api",
        oidc_jwks_url="https://identity.example/keys",
    )
    authenticator = OIDCAuthenticator(settings)

    identity = authenticator.validate(build_token(private_key))

    assert identity.issuer == "https://identity.example/"
    assert identity.subject == "provider-user-123"


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://other.example/"},
        {"aud": "other-api"},
        {"sub": ""},
        {"exp": datetime.now(UTC) - timedelta(minutes=1)},
    ],
)
def test_oidc_rejects_invalid_required_claims(
    oidc_keys: tuple[Any, Any],
    claims: dict[str, Any],
) -> None:
    private_key, _ = oidc_keys
    settings = Settings(
        database_password=SecretStr("test-only"),
        oidc_issuer="https://identity.example/",
        oidc_audience="edupilot-api",
        oidc_jwks_url="https://identity.example/keys",
    )
    authenticator = OIDCAuthenticator(settings)

    with pytest.raises(InvalidAccessToken):
        authenticator.validate(build_token(private_key, **claims))


def test_oidc_fails_closed_when_configuration_is_incomplete() -> None:
    settings = Settings(
        database_password=SecretStr("test-only"),
        oidc_issuer="https://identity.example/",
        oidc_audience=None,
        oidc_jwks_url=None,
    )

    with pytest.raises(AuthenticationUnavailable):
        OIDCAuthenticator(settings)


def test_protected_routes_fail_closed_without_oidc_configuration() -> None:
    engine = create_engine("sqlite://")
    application = create_app(
        settings=Settings(
            database_password=SecretStr("test-only"),
            oidc_issuer=None,
            oidc_audience=None,
            oidc_jwks_url=None,
        ),
        database_engine=engine,
    )
    with TestClient(application) as client:
        response = client.get("/schools")

    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication is not configured"}
