"""Shared authentication and school authorization dependencies."""

from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from edupilot_api.authentication import (
    AuthenticationUnavailable,
    InvalidAccessToken,
    OIDCAuthenticator,
)
from edupilot_api.database import get_database_session
from edupilot_api.models import School, SchoolMembership, User


@dataclass(frozen=True, slots=True)
class AISchoolContext:
    """Minimal verified identity context for an AI request."""

    user_id: UUID
    school_id: UUID


def get_current_user(
    request: Request,
    session: Session = Depends(get_database_session),
) -> User:
    """Resolve a validated OIDC identity to an active, pre-provisioned user."""
    authenticator: OIDCAuthenticator | None = request.app.state.oidc_authenticator
    if authenticator is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is not configured",
        )
    authorization = request.headers.get("authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        identity = authenticator.validate(token.strip())
    except InvalidAccessToken as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except AuthenticationUnavailable as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable",
        ) from error

    user = session.scalar(
        select(User).where(
            User.oidc_issuer == identity.issuer,
            User.oidc_subject == identity.subject,
            User.is_active.is_(True),
        )
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not provisioned",
        )
    return user


def require_school_membership(
    school_id: UUID,
    session: Session = Depends(get_database_session),
    user: User = Depends(get_current_user),
) -> SchoolMembership:
    """Return only the caller's active membership for the requested school."""
    membership = session.scalar(
        select(SchoolMembership)
        .where(
            SchoolMembership.school_id == school_id,
            SchoolMembership.user_id == user.id,
            SchoolMembership.is_active.is_(True),
            School.is_active.is_(True),
        )
        .join(School, School.id == SchoolMembership.school_id)
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")
    return membership


def require_ai_school_context(school_id: UUID, request: Request) -> AISchoolContext:
    """Authenticate and authorize an AI request, then close its session before provider I/O."""
    factory = request.app.state.session_factory
    with factory() as session, session.begin():
        user = get_current_user(request, session)
        require_school_membership(school_id, session, user)
        return AISchoolContext(user_id=user.id, school_id=school_id)


def require_school_admin(
    membership: SchoolMembership = Depends(require_school_membership),
) -> SchoolMembership:
    """Require the database-backed school administrator role."""
    if membership.role != "school_admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role")
    return membership
