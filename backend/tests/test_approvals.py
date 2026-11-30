"""Synthetic tests for the school-scoped approval workflow."""

import asyncio
from collections.abc import Iterator, Sequence
from datetime import date
from uuid import UUID

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from edupilot_api.ai import AIProviderError, AIResponse, AIToolCall
from edupilot_api.config import Settings
from edupilot_api.dependencies import get_current_user
from edupilot_api.main import create_app
from edupilot_api.models import (
    ApprovalAuditEvent,
    ApprovalRequest,
    AttendanceRecord,
    Base,
    Class,
    Enrollment,
    School,
    SchoolMembership,
    Student,
    User,
)
from edupilot_api.schemas import AIChatRequest, ApprovalRequestCreate
from edupilot_api.services import approvals
from edupilot_api.services.ai_assistant import answer_question

DB_TABLES = (
    School.__table__,
    User.__table__,
    SchoolMembership.__table__,
    Student.__table__,
    Class.__table__,
    Enrollment.__table__,
    AttendanceRecord.__table__,
    ApprovalRequest.__table__,
    ApprovalAuditEvent.__table__,
)


@pytest.fixture
def approval_database() -> Iterator[tuple[Engine, sessionmaker[Session], dict[str, UUID]]]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection: object, _: object) -> None:
        cursor = connection.cursor()  # type: ignore[attr-defined]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine, tables=list(DB_TABLES))
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as session, session.begin():
        school_a = School(slug="approval-a", name="Approval A")
        school_b = School(slug="approval-b", name="Approval B")
        requester = User(
            email="requester@example.test",
            oidc_issuer="https://issuer.example/",
            oidc_subject="requester",
        )
        approver = User(
            email="approver@example.test",
            oidc_issuer="https://issuer.example/",
            oidc_subject="approver",
        )
        teacher = User(
            email="teacher@example.test",
            oidc_issuer="https://issuer.example/",
            oidc_subject="teacher",
        )
        other_admin = User(
            email="other-admin@example.test",
            oidc_issuer="https://issuer.example/",
            oidc_subject="other-admin",
        )
        target = User(
            email="target@example.test",
            oidc_issuer="https://issuer.example/",
            oidc_subject="target",
        )
        session.add_all((school_a, school_b, requester, approver, teacher, other_admin, target))
        session.flush()
        requester_membership = SchoolMembership(
            school_id=school_a.id,
            user_id=requester.id,
            role="school_admin",
        )
        approver_membership = SchoolMembership(
            school_id=school_a.id,
            user_id=approver.id,
            role="school_admin",
        )
        teacher_membership = SchoolMembership(
            school_id=school_a.id,
            user_id=teacher.id,
            role="teacher",
        )
        other_membership = SchoolMembership(
            school_id=school_b.id,
            user_id=other_admin.id,
            role="school_admin",
        )
        session.add_all(
            (requester_membership, approver_membership, teacher_membership, other_membership)
        )
        student_a = Student(
            school_id=school_a.id,
            student_identifier="A-1",
            display_name="Synthetic Student A",
        )
        student_b = Student(
            school_id=school_b.id,
            student_identifier="B-1",
            display_name="Synthetic Student B",
        )
        classroom = Class(school_id=school_a.id, class_identifier="A-MATH", name="Math")
        session.add_all((student_a, student_b, classroom))
        session.flush()
        enrollment = Enrollment(
            school_id=school_a.id,
            student_id=student_a.id,
            class_id=classroom.id,
            status="active",
        )
        session.add(enrollment)
        session.flush()
        values = {
            "school_a": school_a.id,
            "school_b": school_b.id,
            "requester": requester.id,
            "approver": approver.id,
            "teacher": teacher.id,
            "other_admin": other_admin.id,
            "target_user": target.id,
            "requester_membership": requester_membership.id,
            "approver_membership": approver_membership.id,
            "teacher_membership": teacher_membership.id,
            "student_a": student_a.id,
            "student_b": student_b.id,
            "class_a": classroom.id,
            "enrollment": enrollment.id,
        }
    yield engine, factory, values
    engine.dispose()


def create_student_deactivation(
    factory: sessionmaker[Session],
    world: dict[str, UUID],
    requester_id: UUID | None = None,
) -> UUID:
    with factory() as session, session.begin():
        request = approvals.create_approval_request(
            session,
            world["school_a"],
            requester_id or world["requester"],
            ApprovalRequestCreate(
                action="student_deactivation",
                target_id=world["student_a"],
            ),
        )
        return request.id


class ProposalProvider:
    model = "test-model"

    def __init__(
        self,
        *,
        fail_after_proposal: bool = False,
        invalid_tool_after_proposal: bool = False,
    ) -> None:
        self.call_number = 0
        self.fail_after_proposal = fail_after_proposal
        self.invalid_tool_after_proposal = invalid_tool_after_proposal

    async def complete(
        self,
        messages: Sequence[dict[str, object]],
        tools: Sequence[dict[str, object]],
    ) -> AIResponse:
        self.call_number += 1
        if self.call_number == 1:
            return AIResponse(
                content=None,
                tool_calls=(
                    AIToolCall(
                        id="search",
                        name="search_students",
                        arguments='{"query":"Synthetic Student A"}',
                    ),
                ),
            )
        if self.call_number == 2:
            return AIResponse(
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
        if self.fail_after_proposal:
            raise AIProviderError("synthetic provider failure")
        if self.invalid_tool_after_proposal:
            return AIResponse(
                content=None,
                tool_calls=(
                    AIToolCall(
                        id="invalid",
                        name="delete_student",
                        arguments='{"student_id":"forbidden"}',
                    ),
                ),
            )
        return AIResponse(content="Pending approval requested.", tool_calls=())


def test_ai_proposal_and_audit_commit_together_after_final_response(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    _, factory, world = approval_database
    answer = asyncio.run(
        answer_question(
            ProposalProvider(),  # type: ignore[arg-type]
            factory,
            world["school_a"],
            world["requester"],
            AIChatRequest(message="Please request student deactivation."),
        )
    )

    assert answer == "Pending approval requested."
    with factory() as session:
        proposals = list(session.scalars(select(ApprovalRequest)))
        events = list(session.scalars(select(ApprovalAuditEvent)))
    assert len(proposals) == 1
    assert proposals[0].status == "pending"
    assert len(events) == 1
    assert events[0].approval_request_id == proposals[0].id
    assert events[0].event == "request_created"


def test_ai_provider_failure_rolls_back_proposal_and_audit_together(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    _, factory, world = approval_database

    with pytest.raises(AIProviderError):
        asyncio.run(
            answer_question(
                ProposalProvider(fail_after_proposal=True),  # type: ignore[arg-type]
                factory,
                world["school_a"],
                world["requester"],
                AIChatRequest(message="Please request student deactivation."),
            )
        )

    with factory() as session:
        assert session.scalar(select(ApprovalRequest.id)) is None
        assert session.scalar(select(ApprovalAuditEvent.id)) is None


def test_ai_subsequent_invalid_tool_rolls_back_proposal_and_audit_together(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    _, factory, world = approval_database
    answer = asyncio.run(
        answer_question(
            ProposalProvider(invalid_tool_after_proposal=True),  # type: ignore[arg-type]
            factory,
            world["school_a"],
            world["requester"],
            AIChatRequest(message="Please request student deactivation."),
        )
    )

    assert "authorized school reads" in answer
    with factory() as session:
        assert session.scalar(select(ApprovalRequest.id)) is None
        assert session.scalar(select(ApprovalAuditEvent.id)) is None


def test_approval_api_gates_membership_role_change_and_executes_as_admin(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    engine, _, world = approval_database
    acting_user = {"id": world["requester"]}

    def current_user() -> User:
        with Session(engine) as session:
            user = session.get(User, acting_user["id"])
            assert user is not None
            return user

    app = create_app(
        settings=Settings(database_password="test-only"),
        database_engine=engine,
    )
    app.dependency_overrides[get_current_user] = current_user

    with TestClient(app) as client:
        pending = client.patch(
            f"/schools/{world['school_a']}/memberships/{world['teacher_membership']}",
            json={"role": "staff"},
        )
        assert pending.status_code == 202
        assert pending.json()["status"] == "pending"

        acting_user["id"] = world["approver"]
        approval_id = pending.json()["id"]
        queue = client.get(f"/schools/{world['school_a']}/approvals/pending")
        executed = client.post(
            f"/schools/{world['school_a']}/approvals/{approval_id}/approve",
            json={},
        )
        with Session(engine) as session:
            membership = session.get(SchoolMembership, world["teacher_membership"])

    assert queue.status_code == 200
    assert [item["id"] for item in queue.json()] == [approval_id]
    assert executed.status_code == 200
    assert executed.json()["status"] == "executed"
    assert membership is not None
    assert membership.role == "staff"


def test_school_summary_and_approval_history_routes_are_scoped_and_authorized(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    engine, factory, world = approval_database
    with factory() as session, session.begin():
        session.add(
            AttendanceRecord(
                school_id=world["school_a"],
                enrollment_id=world["enrollment"],
                student_id=world["student_a"],
                class_id=world["class_a"],
                attendance_date=date(2026, 11, 26),
                status="present",
            )
        )
    approval_id = create_student_deactivation(factory, world)
    acting_user = {"id": world["approver"]}

    def current_user() -> User:
        with Session(engine) as session:
            user = session.get(User, acting_user["id"])
            assert user is not None
            return user

    app = create_app(settings=Settings(database_password="test-only"), database_engine=engine)
    app.dependency_overrides[get_current_user] = current_user

    with TestClient(app) as client:
        membership = client.get(f"/schools/{world['school_a']}/membership")
        summary = client.get(
            f"/schools/{world['school_a']}/attendance/summary",
            params={"start_date": "2026-11-01", "end_date": "2026-11-30"},
        )
        history = client.get(f"/schools/{world['school_a']}/approvals/history")
        acting_user["id"] = world["teacher"]
        forbidden_history = client.get(f"/schools/{world['school_a']}/approvals/history")
        teacher_summary = client.get(f"/schools/{world['school_a']}/attendance/summary")

    assert membership.status_code == 200
    assert membership.json()["role"] == "school_admin"
    assert summary.status_code == 200
    assert summary.json()["total_records"] == 1
    assert summary.json()["statuses"] == [{"status": "present", "count": 1}]
    assert history.status_code == 200
    assert [item["approval"]["id"] for item in history.json()] == [str(approval_id)]
    assert forbidden_history.status_code == 403
    assert teacher_summary.status_code == 200


def test_cross_school_and_non_admin_approval_attempts_are_denied(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    _, factory, world = approval_database
    approval_id = create_student_deactivation(factory, world)

    with factory() as session, session.begin(), pytest.raises(HTTPException) as cross_school:
        approvals.decide_approval(
            session,
            world["school_b"],
            approval_id,
            world["other_admin"],
            decision="approve",
        )
    assert cross_school.value.status_code == 404

    with factory() as session, session.begin(), pytest.raises(HTTPException) as teacher:
        approvals.decide_approval(
            session,
            world["school_a"],
            approval_id,
            world["teacher"],
            decision="approve",
        )
    assert teacher.value.status_code == 403


def test_requester_cannot_approve_own_request(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    _, factory, world = approval_database
    approval_id = create_student_deactivation(factory, world)

    with factory() as session, session.begin(), pytest.raises(HTTPException) as error:
        approvals.decide_approval(
            session,
            world["school_a"],
            approval_id,
            world["requester"],
            decision="approve",
        )

    assert error.value.status_code == 409


def test_execution_is_idempotent_and_audited_once(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    _, factory, world = approval_database
    approval_id = create_student_deactivation(factory, world)

    for _ in range(2):
        with factory() as session, session.begin():
            result = approvals.decide_approval(
                session,
                world["school_a"],
                approval_id,
                world["approver"],
                decision="approve",
            )
            assert result.status == "executed"

    with factory() as session:
        student = session.get(Student, world["student_a"])
        events = list(
            session.scalars(
                select(ApprovalAuditEvent)
                .where(ApprovalAuditEvent.approval_request_id == approval_id)
                .order_by(ApprovalAuditEvent.event)
            )
        )
        assert student is not None and student.is_active is False
        assert sorted(event.event for event in events) == [
            "approved",
            "executed",
            "request_created",
        ]
        assert all(event.actor_user_id is not None for event in events)


def test_expired_request_is_marked_and_cannot_execute(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    _, factory, world = approval_database
    approval_id = create_student_deactivation(factory, world)
    with factory() as session, session.begin():
        request = session.get(ApprovalRequest, approval_id)
        assert request is not None
        from datetime import UTC, datetime, timedelta

        request.expires_at = datetime.now(UTC) - timedelta(seconds=1)

    with factory() as session, session.begin():
        result = approvals.decide_approval(
            session,
            world["school_a"],
            approval_id,
            world["approver"],
            decision="approve",
        )
        assert result.status == "expired"

    with factory() as session:
        student = session.get(Student, world["student_a"])
        expired_event = session.scalar(
            select(ApprovalAuditEvent).where(
                ApprovalAuditEvent.approval_request_id == approval_id,
                ApprovalAuditEvent.event == "expired",
            )
        )
        assert student is not None and student.is_active is True
        assert expired_event is not None and expired_event.actor_type == "system"


def test_rejection_preserves_request_and_records_reason(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    _, factory, world = approval_database
    approval_id = create_student_deactivation(factory, world)

    with factory() as session, session.begin():
        result = approvals.decide_approval(
            session,
            world["school_a"],
            approval_id,
            world["approver"],
            decision="reject",
            reason="Please review the student record first.",
        )

    with factory() as session:
        event_row = session.scalar(
            select(ApprovalAuditEvent).where(
                ApprovalAuditEvent.approval_request_id == approval_id,
                ApprovalAuditEvent.event == "rejected",
            )
        )
        assert result.status == "rejected"
        assert event_row is not None
        assert event_row.outcome["reason"] == "Please review the student record first."


def test_failed_action_rolls_back_decision_action_and_audit(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, factory, world = approval_database
    approval_id = create_student_deactivation(factory, world)

    def fail_action(*_: object, **__: object) -> None:
        raise HTTPException(status_code=409, detail="synthetic execution failure")

    monkeypatch.setattr(approvals, "update_student", fail_action)
    with factory() as session, pytest.raises(HTTPException), session.begin():
        approvals.decide_approval(
            session,
            world["school_a"],
            approval_id,
            world["approver"],
            decision="approve",
        )

    with factory() as session:
        request = session.get(ApprovalRequest, approval_id)
        student = session.get(Student, world["student_a"])
        events = list(
            session.scalars(
                select(ApprovalAuditEvent).where(
                    ApprovalAuditEvent.approval_request_id == approval_id
                )
            )
        )
        assert request is not None and request.status == "pending"
        assert student is not None and student.is_active is True
        assert [event.event for event in events] == ["request_created"]


def test_role_grant_requires_approval_and_never_grants_requester_role(
    approval_database: tuple[Engine, sessionmaker[Session], dict[str, UUID]],
) -> None:
    _, factory, world = approval_database
    with factory() as session, session.begin():
        request = approvals.create_approval_request(
            session,
            world["school_a"],
            world["requester"],
            ApprovalRequestCreate(
                action="membership_role_grant",
                target_id=world["target_user"],
                role="teacher",
            ),
        )
        request_id = request.id
        target_membership = session.scalar(
            select(SchoolMembership).where(
                SchoolMembership.school_id == world["school_a"],
                SchoolMembership.user_id == world["target_user"],
            )
        )
        assert request.status == "pending"
        assert target_membership is None

    with factory() as session, session.begin():
        approvals.decide_approval(
            session,
            world["school_a"],
            request_id,
            world["approver"],
            decision="approve",
        )

    with factory() as session:
        membership = session.scalar(
            select(SchoolMembership).where(
                SchoolMembership.school_id == world["school_a"],
                SchoolMembership.user_id == world["target_user"],
            )
        )
        assert membership is not None and membership.role == "teacher"
