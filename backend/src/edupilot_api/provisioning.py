"""Operator-controlled initial school and school-admin provisioning."""

import argparse

from sqlalchemy import func, select

from edupilot_api.authentication import AuthenticationUnavailable
from edupilot_api.config import load_settings
from edupilot_api.database import create_database_engine, create_session_factory
from edupilot_api.models import School, SchoolMembership, User


def main() -> None:
    """Provision one school and its first administrator from an operator shell."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--school-name", required=True)
    parser.add_argument("--admin-email", required=True)
    parser.add_argument("--admin-issuer", required=True)
    parser.add_argument("--admin-subject", required=True)
    args = parser.parse_args()

    settings = load_settings()
    if not settings.oidc_issuer:
        raise AuthenticationUnavailable("Configure OIDC_ISSUER before provisioning")
    if args.admin_issuer != settings.oidc_issuer:
        raise AuthenticationUnavailable("Admin issuer must match configured OIDC_ISSUER")

    engine = create_database_engine(settings)
    factory = create_session_factory(engine)
    try:
        with factory() as session, session.begin():
            if session.scalar(select(School.id).where(School.slug == args.slug)) is not None:
                raise ValueError("School slug is already provisioned")
            identity_exists = session.scalar(
                select(User.id).where(
                    User.oidc_issuer == args.admin_issuer,
                    User.oidc_subject == args.admin_subject,
                )
            )
            if identity_exists is not None:
                raise ValueError("OIDC identity is already provisioned")
            email_exists = session.scalar(
                select(User.id).where(func.lower(User.email) == args.admin_email.lower())
            )
            if email_exists is not None:
                raise ValueError("Admin email is already in use; resolve identity manually")

            school = School(slug=args.slug, name=args.school_name)
            session.add(school)
            session.flush()
            user = User(
                email=args.admin_email,
                oidc_issuer=args.admin_issuer,
                oidc_subject=args.admin_subject,
            )
            session.add(user)
            session.flush()
            session.add(
                SchoolMembership(
                    school_id=school.id,
                    user_id=user.id,
                    role="school_admin",
                )
            )
    finally:
        engine.dispose()
    print("School administrator provisioning completed.")


def provision_user_main() -> None:
    """Provision an OIDC identity without granting school membership or roles."""
    parser = argparse.ArgumentParser(description=provision_user_main.__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--subject", required=True)
    args = parser.parse_args()

    settings = load_settings()
    if not settings.oidc_issuer:
        raise AuthenticationUnavailable("Configure OIDC_ISSUER before provisioning")

    engine = create_database_engine(settings)
    factory = create_session_factory(engine)
    try:
        with factory() as session, session.begin():
            identity_exists = session.scalar(
                select(User.id).where(
                    User.oidc_issuer == settings.oidc_issuer,
                    User.oidc_subject == args.subject,
                )
            )
            email_exists = session.scalar(
                select(User.id).where(func.lower(User.email) == args.email.lower())
            )
            if identity_exists is not None or email_exists is not None:
                raise ValueError("OIDC identity or email is already provisioned")
            session.add(
                User(
                    email=args.email,
                    oidc_issuer=settings.oidc_issuer,
                    oidc_subject=args.subject,
                )
            )
    finally:
        engine.dispose()
    print("OIDC user provisioning completed.")


if __name__ == "__main__":
    main()
