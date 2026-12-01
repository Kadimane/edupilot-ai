"""PostgreSQL-only constraint and tenant-scope integration tests."""

import asyncio
import json
import os
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from threading import Event, Thread
from time import monotonic
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import CreateSchema

from edupilot_api.ai import AIProviderError, AIResponse, AIToolCall
from edupilot_api.config import Settings
from edupilot_api.dependencies import get_current_user
from edupilot_api.dev_seed import SCHOOL_SLUG, USERS, seed
from edupilot_api.main import create_app
from edupilot_api.models import (
    ApprovalAuditEvent,
    ApprovalRequest,
    Assessment,
    AttendanceRecord,
    Base,
    Class,
    Enrollment,
    Grade,
    School,
    SchoolMembership,
    Student,
    User,
)
from edupilot_api.schemas import AIChatRequest, ApprovalRequestCreate
from edupilot_api.services import ai_assistant, approvals
from edupilot_api.services.ai_assistant import AssistantToolExecutor, answer_question


@pytest.fixture
def postgres_schema() -> Iterator[tuple[Engine, sessionmaker[Session]]]:
    raw_url = os.getenv("TEST_DATABASE_URL")
    if not raw_url:
        pytest.skip("Set TEST_DATABASE_URL to an isolated PostgreSQL *_test database")
    url: URL = make_url(raw_url)
    if url.get_backend_name() != "postgresql":
        pytest.fail("TEST_DATABASE_URL must use PostgreSQL")
    if os.getenv("GITHUB_ACTIONS", "false").lower() == "true":
        expected_target = ("127.0.0.1", 5432, "edupilot_test", "edupilot_test")
    else:
        expected_target = ("127.0.0.1", 55439, "edupilot_ai_test", "edupilot_test")
    actual_target = (url.host, url.port, url.database, url.username)
    if actual_target != expected_target:
        pytest.fail("Refusing PostgreSQL integration target outside the isolated test setup")

    engine = create_engine(url)
    schema = f"test_{uuid4().hex}"
    scoped_engine = engine.execution_options(schema_translate_map={None: schema})
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
        Base.metadata.create_all(connection.execution_options(schema_translate_map={None: schema}))
    try:
        yield scoped_engine, sessionmaker(bind=scoped_engine, expire_on_commit=False)
    finally:
        # The test target is a disposable PostgreSQL container; schemas are not dropped.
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


def test_development_seed_is_idempotent_and_school_scoped(
    postgres_schema: tuple[Engine, sessionmaker[Session]],
) -> None:
    _, session_factory = postgres_schema
    issuer = "https://identity.example.test/"
    subjects = ("test-admin-subject", "test-maya-subject", "test-daniel-subject")
    with session_factory() as session, session.begin():
        seed(session, issuer, subjects)
    with session_factory() as session, session.begin():
        seed(session, issuer, subjects)
    with (
        session_factory() as session,
        session.begin(),
        pytest.raises(ValueError, match="does not match the seed identity"),
    ):
        seed(session, issuer, ("conflicting-admin-subject", *subjects[1:]))

    with session_factory() as session:
        school = session.scalar(select(School).where(School.slug == SCHOOL_SLUG))
        assert school is not None
        assert school.name == "Willow Creek Academy"
        memberships = list(
            session.scalars(select(SchoolMembership).where(SchoolMembership.school_id == school.id))
        )
        assert len(memberships) == len(USERS) == 3
        assert {membership.role for membership in memberships} == {"school_admin", "teacher"}
        assert {
            membership.user.email: membership.user.oidc_subject for membership in memberships
        } == {
            "admin@willow-creek.example.test": "test-admin-subject",
            "maya@willow-creek.example.test": "test-maya-subject",
            "daniel@willow-creek.example.test": "test-daniel-subject",
        }
        classes = list(session.scalars(select(Class).where(Class.school_id == school.id)))
        assert len(classes) == 3
        assert {
            class_.class_identifier: class_.teacher_membership.user.email for class_ in classes
        } == {
            "G5-A": "maya@willow-creek.example.test",
            "G5-B": "daniel@willow-creek.example.test",
            "G6-A": "maya@willow-creek.example.test",
        }
        assert (
            session.scalar(
                select(func.count()).select_from(Student).where(Student.school_id == school.id)
            )
            == 15
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(Enrollment)
                .where(Enrollment.school_id == school.id)
            )
            == 15
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(AttendanceRecord)
                .where(AttendanceRecord.school_id == school.id)
            )
            == 15
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(Assessment)
                .where(Assessment.school_id == school.id)
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count()).select_from(Grade).where(Grade.school_id == school.id)
            )
            == 5
        )
        assert session.scalar(select(func.count()).select_from(User)) == 3


def seed_ai_world(
    session_factory: sessionmaker[Session],
    *,
    role: str = "school_admin",
    with_staff_target: bool = False,
) -> dict[str, UUID]:
    with session_factory() as session, session.begin():
        school = School(slug=f"ai-{uuid4().hex}", name="AI Integration School")
        requester = User(
            email=f"requester-{uuid4().hex}@example.test",
            oidc_issuer="https://identity.example/",
            oidc_subject=f"requester-{uuid4().hex}",
        )
        session.add_all((school, requester))
        session.flush()
        requester_membership = SchoolMembership(
            school_id=school.id,
            user_id=requester.id,
            role=role,
        )
        session.add(requester_membership)
        second_admin = User(
            email=f"approver-{uuid4().hex}@example.test",
            oidc_issuer="https://identity.example/",
            oidc_subject=f"approver-{uuid4().hex}",
        )
        session.add(second_admin)
        session.flush()
        second_membership = SchoolMembership(
            school_id=school.id,
            user_id=second_admin.id,
            role="school_admin",
        )
        session.add(second_membership)
        session.flush()

        staff_user: User | None = None
        staff_membership: SchoolMembership | None = None
        if with_staff_target:
            staff_user = User(
                email=f"staff-{uuid4().hex}@example.test",
                oidc_issuer="https://identity.example/",
                oidc_subject=f"staff-{uuid4().hex}",
            )
            session.add(staff_user)
            session.flush()
            staff_membership = SchoolMembership(
                school_id=school.id,
                user_id=staff_user.id,
                role="staff",
            )
            session.add(staff_membership)
            session.flush()

        classroom = Class(
            school_id=school.id,
            class_identifier=f"C-{uuid4().hex[:12]}",
            name="Integration Class",
            teacher_membership_id=requester_membership.id if role == "teacher" else None,
        )
        student = Student(
            school_id=school.id,
            student_identifier=f"S-{uuid4().hex[:12]}",
            display_name="Integration Student",
        )
        session.add_all((classroom, student))
        session.flush()
        enrollment = Enrollment(
            school_id=school.id,
            student_id=student.id,
            class_id=classroom.id,
            status="active",
            start_date=date.today(),
        )
        session.add(enrollment)
        session.flush()
        attendance = AttendanceRecord(
            school_id=school.id,
            enrollment_id=enrollment.id,
            student_id=student.id,
            class_id=classroom.id,
            attendance_date=date.today(),
            status="present",
        )
        session.add(attendance)
        session.flush()
        result = {
            "school_id": school.id,
            "requester_id": requester.id,
            "requester_membership_id": requester_membership.id,
            "approver_id": second_admin.id,
            "approver_membership_id": second_membership.id,
            "student_id": student.id,
            "class_id": classroom.id,
            "enrollment_id": enrollment.id,
            "attendance_id": attendance.id,
        }
        if staff_user is not None and staff_membership is not None:
            result["staff_id"] = staff_user.id
            result["staff_membership_id"] = staff_membership.id
    return result


class ScriptedAIProvider:
    model = "postgres-integration-test-model"

    def __init__(self, *responses: AIResponse, fail_on_call: int | None = None) -> None:
        self.responses = iter(responses)
        self.call_number = 0
        self.fail_on_call = fail_on_call

    async def complete(
        self,
        messages: Sequence[dict[str, object]],
        tools: Sequence[dict[str, object]],
    ) -> AIResponse:
        self.call_number += 1
        if self.call_number == self.fail_on_call:
            raise AIProviderError("synthetic integration provider failure")
        return next(self.responses)


def wait_for_blocking_pids(
    engine: Engine,
    waiting_pid: int,
    finished: Event,
    *,
    timeout: float = 5,
) -> list[int]:
    deadline = monotonic() + timeout
    with engine.connect() as connection:
        while monotonic() < deadline:
            blockers = connection.execute(
                text("SELECT pg_blocking_pids(:pid)"),
                {"pid": waiting_pid},
            ).scalar_one()
            if blockers or finished.is_set():
                return blockers
            Event().wait(min(0.02, max(0, deadline - monotonic())))
    pytest.fail("Timed out waiting for PostgreSQL lock state")


def start_membership_update(
    session_factory: sessionmaker[Session],
    membership_id: UUID,
    **values: object,
) -> tuple[Thread, Event, Event, list[int], list[BaseException]]:
    started = Event()
    finished = Event()
    backend_pids: list[int] = []
    errors: list[BaseException] = []

    def update_membership() -> None:
        try:
            with session_factory() as session, session.begin():
                backend_pids.append(session.scalar(text("SELECT pg_backend_pid()")))
                started.set()
                session.execute(
                    update(SchoolMembership)
                    .where(SchoolMembership.id == membership_id)
                    .values(**values)
                )
        except BaseException as error:
            errors.append(error)
        finally:
            finished.set()

    thread = Thread(target=update_membership, daemon=True)
    thread.start()
    return thread, started, finished, backend_pids, errors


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


def test_postgres_ai_read_locks_membership_until_deactivation_finishes(
    postgres_schema: tuple[Engine, sessionmaker[Session]],
) -> None:
    engine, session_factory = postgres_schema
    world = seed_ai_world(session_factory)
    thread: Thread | None = None
    worker_finished: Event | None = None
    worker_errors: list[BaseException] = []

    try:
        with session_factory() as reader, reader.begin():
            reader_pid = int(reader.scalar(text("SELECT pg_backend_pid()")))
            executor = AssistantToolExecutor(
                reader,
                world["school_id"],
                world["requester_id"],
            )
            authorized_rows = json.loads(executor.execute("list_classes", "{}"))
            assert [row["name"] for row in authorized_rows] == ["Integration Class"]

            thread, started, worker_finished, backend_pids, worker_errors = start_membership_update(
                session_factory,
                world["requester_membership_id"],
                is_active=False,
            )
            assert started.wait(5), "deactivation transaction did not start"
            assert backend_pids
            blockers = wait_for_blocking_pids(engine, backend_pids[0], worker_finished)
            assert reader_pid in blockers
            assert not worker_finished.is_set()
            assert json.loads(executor.execute("list_classes", "{}")) == authorized_rows
    finally:
        if thread is not None:
            thread.join(timeout=5)

    assert thread is not None and not thread.is_alive(), "deactivation transaction did not finish"
    assert worker_finished is not None and worker_finished.is_set()
    assert worker_errors == []

    with session_factory() as denied_session, denied_session.begin():
        denied_executor = AssistantToolExecutor(
            denied_session,
            world["school_id"],
            world["requester_id"],
        )
        with pytest.raises(PermissionError):
            denied_executor.execute("list_classes", "{}")


def test_postgres_teacher_read_locks_role_until_scoped_operation_finishes(
    postgres_schema: tuple[Engine, sessionmaker[Session]],
) -> None:
    engine, session_factory = postgres_schema
    world = seed_ai_world(session_factory, role="teacher")
    thread: Thread | None = None
    worker_finished: Event | None = None
    worker_errors: list[BaseException] = []

    try:
        with session_factory() as reader, reader.begin():
            reader_pid = int(reader.scalar(text("SELECT pg_backend_pid()")))
            executor = AssistantToolExecutor(
                reader,
                world["school_id"],
                world["requester_id"],
            )
            students = json.loads(executor.execute("search_students", '{"query":"Integration"}'))
            assert students == [{"student_ref": "student_1", "display_name": "Integration Student"}]

            thread, started, worker_finished, backend_pids, worker_errors = start_membership_update(
                session_factory,
                world["requester_membership_id"],
                role="staff",
            )
            assert started.wait(5), "role downgrade transaction did not start"
            assert backend_pids
            blockers = wait_for_blocking_pids(engine, backend_pids[0], worker_finished)
            assert reader_pid in blockers
            attendance = json.loads(
                executor.execute("attendance_summary", '{"student_ref":"student_1"}')
            )
            assert attendance["statuses"][0]["count"] == 1
    finally:
        if thread is not None:
            thread.join(timeout=5)

    assert thread is not None and not thread.is_alive(), "role downgrade transaction did not finish"
    assert worker_finished is not None and worker_finished.is_set()
    assert worker_errors == []

    with session_factory() as denied_session, denied_session.begin():
        denied_executor = AssistantToolExecutor(
            denied_session,
            world["school_id"],
            world["requester_id"],
        )
        with pytest.raises(PermissionError):
            denied_executor.execute("attendance_summary", '{"student_ref":"student_1"}')


def test_postgres_approval_order_has_no_membership_school_deadlock_and_requires_other_admin(
    postgres_schema: tuple[Engine, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, session_factory = postgres_schema
    world = seed_ai_world(session_factory, with_staff_target=True)
    with session_factory() as session, session.begin():
        prior_proposal = approvals.create_approval_request(
            session,
            world["school_id"],
            world["requester_id"],
            ApprovalRequestCreate(
                action="membership_role_change",
                target_id=world["staff_membership_id"],
                role="teacher",
            ),
        )
        prior_proposal_id = prior_proposal.id

    with (
        session_factory() as requester_session,
        pytest.raises(HTTPException) as requester_error,
        requester_session.begin(),
    ):
        approvals.decide_approval(
            requester_session,
            world["school_id"],
            prior_proposal_id,
            world["requester_id"],
            decision="approve",
        )
    assert requester_error.value.status_code == 409

    with (
        session_factory() as staff_session,
        pytest.raises(HTTPException) as staff_error,
        staff_session.begin(),
    ):
        approvals.decide_approval(
            staff_session,
            world["school_id"],
            prior_proposal_id,
            world["staff_id"],
            decision="approve",
        )
    assert staff_error.value.status_code == 403

    proposal_entered = Event()
    release_proposal = Event()
    proposal_pids: list[int] = []
    decision_pids: list[int] = []
    provider = ScriptedAIProvider(
        AIResponse(
            content=None,
            tool_calls=(
                AIToolCall(
                    id="find",
                    name="search_students",
                    arguments='{"query":"Integration Student"}',
                ),
            ),
        ),
        AIResponse(
            content=None,
            tool_calls=(
                AIToolCall(
                    id="proposal",
                    name="propose_approval_request",
                    arguments=(
                        '{"action":"student_deactivation","target_id":null,'
                        '"student_ref":"student_1","role":null,"status":null,'
                        '"end_date":null}'
                    ),
                ),
            ),
        ),
        AIResponse(content="New proposal queued.", tool_calls=()),
    )
    original_create = ai_assistant.create_approval_request

    def gated_create(
        session: Session,
        school_id: UUID,
        requester_user_id: UUID,
        request: ApprovalRequestCreate,
    ) -> ApprovalRequest:
        proposal_pids.append(int(session.scalar(text("SELECT pg_backend_pid()"))))
        proposal_entered.set()
        if not release_proposal.wait(5):
            raise TimeoutError("proposal synchronization timed out")
        return original_create(session, school_id, requester_user_id, request)

    monkeypatch.setattr(ai_assistant, "create_approval_request", gated_create)
    ai_result: list[str] = []
    ai_errors: list[BaseException] = []

    def create_concurrent_proposal() -> None:
        try:
            ai_result.append(
                asyncio.run(
                    answer_question(
                        provider,  # type: ignore[arg-type]
                        session_factory,
                        world["school_id"],
                        world["requester_id"],
                        AIChatRequest(message="Request student deactivation."),
                    )
                )
            )
        except BaseException as error:
            ai_errors.append(error)

    decision_finished = Event()
    decision_errors: list[BaseException] = []

    def approve_prior_proposal() -> None:
        try:
            with session_factory() as session, session.begin():
                decision_pids.append(int(session.scalar(text("SELECT pg_backend_pid()"))))
                approvals.decide_approval(
                    session,
                    world["school_id"],
                    prior_proposal_id,
                    world["approver_id"],
                    decision="approve",
                )
        except BaseException as error:
            decision_errors.append(error)
        finally:
            decision_finished.set()

    ai_thread = Thread(target=create_concurrent_proposal, daemon=True)
    decision_thread: Thread | None = None
    ai_thread.start()
    try:
        assert proposal_entered.wait(5), "AI proposal did not reach synchronized point"
        decision_thread = Thread(target=approve_prior_proposal, daemon=True)
        decision_thread.start()
        assert decision_finished.wait(5), (
            "approval waited behind a proposal membership lock; possible lock-order inversion"
        )
        release_proposal.set()
    finally:
        release_proposal.set()
        ai_thread.join(timeout=5)
        if decision_thread is not None:
            decision_thread.join(timeout=5)

    assert not ai_thread.is_alive(), "AI proposal transaction did not finish"
    assert decision_thread is not None and not decision_thread.is_alive()
    assert ai_errors == []
    assert decision_errors == []
    assert proposal_pids and decision_pids
    assert ai_result == ["New proposal queued."]
    assert engine.pool.checkedout() == 0

    with session_factory() as session:
        prior = session.get(ApprovalRequest, prior_proposal_id)
        proposals = list(
            session.scalars(select(ApprovalRequest).order_by(ApprovalRequest.created_at))
        )
        events = list(session.scalars(select(ApprovalAuditEvent)))
        staff_membership = session.get(SchoolMembership, world["staff_membership_id"])
    assert prior is not None and prior.status == "executed"
    assert len(proposals) == 2
    assert proposals[1].status == "pending"
    assert staff_membership is not None and staff_membership.role == "teacher"
    assert sum(event.event == "request_created" for event in events) == 2
    assert sum(event.event == "executed" for event in events) == 1


def test_postgres_ai_read_and_provider_failure_release_connections(
    postgres_schema: tuple[Engine, sessionmaker[Session]],
) -> None:
    engine, session_factory = postgres_schema
    world = seed_ai_world(session_factory)
    tool_response = AIResponse(
        content=None,
        tool_calls=(AIToolCall(id="classes", name="list_classes", arguments="{}"),),
    )
    success = asyncio.run(
        answer_question(
            ScriptedAIProvider(tool_response, AIResponse(content="Read complete.", tool_calls=())),
            session_factory,
            world["school_id"],
            world["requester_id"],
            AIChatRequest(message="List classes."),
        )
    )
    assert success == "Read complete."
    assert engine.pool.checkedout() == 0

    with pytest.raises(AIProviderError):
        asyncio.run(
            answer_question(
                ScriptedAIProvider(tool_response, fail_on_call=2),
                session_factory,
                world["school_id"],
                world["requester_id"],
                AIChatRequest(message="List classes."),
            )
        )
    assert engine.pool.checkedout() == 0


def test_postgres_proposal_failures_rollback_and_release_connections(
    postgres_schema: tuple[Engine, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, session_factory = postgres_schema
    world = seed_ai_world(session_factory)
    search = AIResponse(
        content=None,
        tool_calls=(
            AIToolCall(
                id="find",
                name="search_students",
                arguments='{"query":"Integration Student"}',
            ),
        ),
    )
    proposal = AIResponse(
        content=None,
        tool_calls=(
            AIToolCall(
                id="proposal",
                name="propose_approval_request",
                arguments=(
                    '{"action":"student_deactivation","target_id":null,'
                    '"student_ref":"student_1","role":null,"status":null,'
                    '"end_date":null}'
                ),
            ),
        ),
    )

    original_create = ai_assistant.create_approval_request

    def fail_proposal(
        proposal_session: Session,
        school_id: UUID,
        requester_user_id: UUID,
        request: ApprovalRequestCreate,
    ) -> ApprovalRequest:
        original_create(proposal_session, school_id, requester_user_id, request)
        raise HTTPException(status_code=409, detail="synthetic proposal failure")

    monkeypatch.setattr(ai_assistant, "create_approval_request", fail_proposal)
    failure_answer = asyncio.run(
        answer_question(
            ScriptedAIProvider(search, proposal),
            session_factory,
            world["school_id"],
            world["requester_id"],
            AIChatRequest(message="Request student deactivation."),
        )
    )
    assert "pending approval request" in failure_answer.lower()
    assert engine.pool.checkedout() == 0
    with session_factory() as session:
        assert (
            session.scalar(
                select(ApprovalRequest.id).where(ApprovalRequest.school_id == world["school_id"])
            )
            is None
        )
        assert (
            session.scalar(
                select(ApprovalAuditEvent.id).where(
                    ApprovalAuditEvent.school_id == world["school_id"]
                )
            )
            is None
        )

    monkeypatch.setattr(ai_assistant, "create_approval_request", original_create)
    with pytest.raises(AIProviderError):
        asyncio.run(
            answer_question(
                ScriptedAIProvider(
                    search,
                    proposal,
                    AIResponse(content=None, tool_calls=()),
                ),
                session_factory,
                world["school_id"],
                world["requester_id"],
                AIChatRequest(message="Request student deactivation."),
            )
        )
    assert engine.pool.checkedout() == 0
    with session_factory() as session:
        assert (
            session.scalar(
                select(ApprovalRequest.id).where(ApprovalRequest.school_id == world["school_id"])
            )
            is None
        )
        assert (
            session.scalar(
                select(ApprovalAuditEvent.id).where(
                    ApprovalAuditEvent.school_id == world["school_id"]
                )
            )
            is None
        )
    assert engine.pool.checkedout() == 0
