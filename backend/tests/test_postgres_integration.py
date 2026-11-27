"""PostgreSQL-only constraint and tenant-scope integration tests."""

import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from edupilot_api.config import Settings
from edupilot_api.dependencies import get_current_user
from edupilot_api.main import create_app
from edupilot_api.models import (
    ApprovalAuditEvent,
    ApprovalRequest,
    Base,
    Class,
    Enrollment,
    School,
    SchoolMembership,
    Student,
    User,
)


@pytest.fixture
def postgres_schema() -> Iterator[tuple[Engine, sessionmaker[Session]]]:
    raw_url = os.getenv("TEST_DATABASE_URL")
    if not raw_url:
        pytest.skip("Set TEST_DATABASE_URL to an isolated PostgreSQL *_test database")
    url: URL = make_url(raw_url)
    if not url.database or not (url.database == "test" or url.database.endswith("_test")):
        pytest.fail("TEST_DATABASE_URL database name must be 'test' or end in '_test'")
    if url.get_backend_name() != "postgresql":
        pytest.fail("TEST_DATABASE_URL must use PostgreSQL")

    engine = create_engine(url)
    schema = f"test_{uuid4().hex}"
    scoped_engine = engine.execution_options(schema_translate_map={None: schema})
    try:
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
            Base.metadata.create_all(
                connection.execution_options(schema_translate_map={None: schema})
            )
        yield scoped_engine, sessionmaker(bind=scoped_engine, expire_on_commit=False)
    finally:
        with engine.begin() as connection:
            Base.metadata.drop_all(
                connection.execution_options(schema_translate_map={None: schema})
            )
            connection.execute(DropSchema(schema))
        engine.dispose()


def seed_tenants(session_factory: sessionmaker[Session]) -> tuple[User, School, School]:
    with session_factory() as session, session.begin():
        user = User(
            email="operator@example.test",
            oidc_issuer="https://identity.example/",
            oidc_subject="test-subject",
        )
        school_a = School(slug="tenant-a", name="Tenant A")
        school_b = School(slug="tenant-b", name="Tenant B")
        session.add_all((user, school_a, school_b))
        session.flush()
        session.add(
            SchoolMembership(
                school_id=school_a.id,
                user_id=user.id,
                role="school_admin",
            )
        )
        session.add_all(
            (
                Student(
                    school_id=school_a.id,
                    student_identifier="A-1",
                    display_name="Student A",
                ),
                Student(
                    school_id=school_b.id,
                    student_identifier="B-1",
                    display_name="Student B",
                ),
            )
        )
        session.flush()
        session.expunge(user)
        return user, school_a, school_b


def test_school_queries_are_membership_scoped(
    postgres_schema: tuple[Engine, sessionmaker[Session]],
) -> None:
    engine, session_factory = postgres_schema
    user, school_a, school_b = seed_tenants(session_factory)
    application = create_app(
        settings=Settings(database_password=SecretStr("test-only")),
        database_engine=engine,
    )
    application.dependency_overrides[get_current_user] = lambda: user

    with TestClient(application) as client:
        own_students = client.get(f"/schools/{school_a.id}/students")
        foreign_students = client.get(f"/schools/{school_b.id}/students")
        schools = client.get("/schools")
        self_promotion = client.post(
            f"/schools/{school_a.id}/memberships",
            json={"user_id": str(user.id), "role": "school_admin"},
        )

    assert own_students.status_code == 200
    assert [student["display_name"] for student in own_students.json()] == ["Student A"]
    assert foreign_students.status_code == 404
    assert [school["id"] for school in schools.json()] == [str(school_a.id)]
    assert self_promotion.status_code == 400


def test_postgres_enforces_composite_tenant_fk_and_active_enrollment_uniqueness(
    postgres_schema: tuple[Engine, sessionmaker[Session]],
) -> None:
    _, session_factory = postgres_schema
    _, school_a, school_b = seed_tenants(session_factory)
    with session_factory() as session:
        student = session.scalar(select(Student).where(Student.school_id == school_a.id))
        foreign_class = Class(
            school_id=school_b.id,
            class_identifier="B-CLASS",
            name="Tenant B Class",
        )
        own_class = Class(
            school_id=school_a.id,
            class_identifier="A-CLASS",
            name="Tenant A Class",
        )
        session.add_all((foreign_class, own_class))
        session.commit()
        assert student is not None
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                Enrollment(
                    school_id=school_a.id,
                    student_id=student.id,
                    class_id=foreign_class.id,
                    status="active",
                )
            )
            session.flush()
        session.rollback()

    with session_factory() as session, session.begin():
        student = session.scalar(select(Student).where(Student.school_id == school_a.id))
        own_class = session.scalar(select(Class).where(Class.school_id == school_a.id))
        assert student is not None
        assert own_class is not None
        session.add(
            Enrollment(
                school_id=school_a.id,
                student_id=student.id,
                class_id=own_class.id,
                status="pending",
            )
        )

    with session_factory() as session:
        student = session.scalar(select(Student).where(Student.school_id == school_a.id))
        own_class = session.scalar(select(Class).where(Class.school_id == school_a.id))
        assert student is not None
        assert own_class is not None
        with pytest.raises(IntegrityError), session.begin_nested():
            session.add(
                Enrollment(
                    school_id=school_a.id,
                    student_id=student.id,
                    class_id=own_class.id,
                    status="active",
                )
            )
            session.flush()


def test_postgres_approval_audit_cannot_cross_school_scope(
    postgres_schema: tuple[Engine, sessionmaker[Session]],
) -> None:
    _, session_factory = postgres_schema
    user, school_a, school_b = seed_tenants(session_factory)

    with session_factory() as session, session.begin():
        membership = session.scalar(
            select(SchoolMembership).where(
                SchoolMembership.school_id == school_a.id,
                SchoolMembership.user_id == user.id,
            )
        )
        assert membership is not None
        student = session.scalar(select(Student).where(Student.school_id == school_a.id))
        assert student is not None
        approval = ApprovalRequest(
            school_id=school_a.id,
            requested_by_user_id=user.id,
            requested_by_membership_id=membership.id,
            action="student_deactivation",
            target_id=student.id,
            payload={},
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        session.add(approval)
        session.flush()
        approval_id = approval.id

    with session_factory() as session, pytest.raises(IntegrityError), session.begin_nested():
        session.add(
            ApprovalAuditEvent(
                school_id=school_b.id,
                approval_request_id=approval_id,
                actor_user_id=None,
                actor_membership_id=None,
                actor_type="system",
                event="request_created",
                decision="pending",
                outcome={"status": "pending"},
            )
        )
        session.flush()
