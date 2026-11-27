"""Provider-independent OIDC token verification."""

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import jwt
from jwt import PyJWKClient, PyJWKClientError, PyJWTError

from edupilot_api.config import Settings


class AuthenticationUnavailable(Exception):
    """Authentication cannot be performed because configuration or keys are unavailable."""


class InvalidAccessToken(Exception):
    """The supplied bearer token is not a valid access token for this API."""


@dataclass(frozen=True)
class OIDCIdentity:
    """Stable identity asserted by a validated OIDC token."""

    issuer: str
    subject: str


class OIDCAuthenticator:
    """Validate signed OIDC JWTs against a configured issuer, audience, and JWKS endpoint."""

    def __init__(self, settings: Settings) -> None:
        if not settings.oidc_issuer or not settings.oidc_audience or not settings.oidc_jwks_url:
            raise AuthenticationUnavailable("OIDC authentication is not configured")
        issuer_url = urlsplit(settings.oidc_issuer)
        jwks_url = urlsplit(settings.oidc_jwks_url)
        if (
            issuer_url.scheme != "https"
            or not issuer_url.netloc
            or issuer_url.username is not None
            or issuer_url.password is not None
            or issuer_url.query
            or issuer_url.fragment
            or jwks_url.scheme != "https"
            or not jwks_url.netloc
            or jwks_url.username is not None
            or jwks_url.password is not None
            or jwks_url.fragment
        ):
            raise AuthenticationUnavailable("OIDC issuer and JWKS must use valid HTTPS URLs")
        self.issuer = settings.oidc_issuer
        self.audience = settings.oidc_audience
        self.jwks_client = PyJWKClient(settings.oidc_jwks_url, timeout=5)

    def validate(self, token: str) -> OIDCIdentity:
        """Validate standard claims and signature, then return the issuer/subject pair."""
        try:
            signing_key = self.jwks_client.get_signing_key_from_jwt(token)
            claims: dict[str, Any] = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256", "ES256"],
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except PyJWKClientError as error:
            raise AuthenticationUnavailable("OIDC signing keys are unavailable") from error
        except PyJWTError as error:
            raise InvalidAccessToken from error

        subject = claims.get("sub")
        issuer = claims.get("iss")
        if not isinstance(subject, str) or not subject or not isinstance(issuer, str):
            raise InvalidAccessToken
        return OIDCIdentity(issuer=issuer, subject=subject)
