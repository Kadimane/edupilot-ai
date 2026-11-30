"""School-scoped approval requests and atomic execution of approved actions."""

from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from edupilot_api.models import (
    ApprovalAuditEvent,
    ApprovalRequest,
    Enrollment,
    School,
    SchoolMembership,
    Student,
    User,
)
from edupilot_api.schemas import (
    ApprovalRequestCreate,
    EnrollmentUpdate,
    MembershipCreate,
    MembershipRoleUpdate,
    StudentUpdate,
)
from edupilot_api.services.operations import (
    create_membership,
    deactivate_membership,
    update_enrollment,
    update_membership_role,
    update_student,
)

REQUEST_TTL = timedelta(hours=24)
ACTION_ROLES: dict[str, tuple[str, ...]] = {
    "membership_role_grant": ("school_admin",),
    "membership_role_change": ("school_admin",),
    "membership_deactivation": ("school_admin",),
    "student_deactivation": ("school_admin", "teacher", "staff"),
    "enrollment_status_change": ("school_admin", "teacher"),
}


def _active_membership(
    session: Session,
    school_id: UUID,
    user_id: UUID,
    allowed_roles: tuple[str, ...],
    *,
    lock: bool = False,
) -> SchoolMembership | None:
    query = (
        select(SchoolMembership)
        .join(School, School.id == SchoolMembership.school_id)
        .where(
            SchoolMembership.school_id == school_id,
            SchoolMembership.user_id == user_id,
            SchoolMembership.is_active.is_(True),
            SchoolMembership.role.in_(allowed_roles),
            School.is_active.is_(True),
        )
    )
    if lock:
        school = session.scalar(
            select(School.id)
            .where(School.id == school_id, School.is_active.is_(True))
            .with_for_update()
        )
        if school is None:
            return None
        query = query.with_for_update(of=SchoolMembership)
    return session.scalar(query)


def _audit(
    session: Session,
    approval: ApprovalRequest,
    *,
    event: Literal["request_created", "approved", "executed", "rejected", "expired"],
    actor_user_id: UUID | None,
    actor_membership_id: UUID | None,
    decision: str | None,
    outcome: dict[str, Any],
) -> ApprovalAuditEvent:
    record = ApprovalAuditEvent(
        school_id=approval.school_id,
        approval_request_id=approval.id,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        actor_type="user" if actor_user_id is not None else "system",
        event=event,
        decision=decision,
        outcome=outcome,
    )
    session.add(record)
    return record


def _validate_target(
    session: Session,
    school_id: UUID,
    requester: SchoolMembership,
    request: ApprovalRequestCreate,
) -> None:
    if request.action == "membership_role_grant":
        target_user = session.scalar(
            select(User).where(
                User.id == request.target_id,
                User.is_active.is_(True),
                User.oidc_issuer.is_not(None),
                User.oidc_subject.is_not(None),
            )
        )
        if target_user is None:
            raise HTTPException(status_code=404, detail="Approval target not found")
        if target_user.id == requester.user_id:
            raise HTTPException(
                status_code=400,
                detail="You cannot request a role for your own account",
            )
        existing_membership = session.scalar(
            select(SchoolMembership.id).where(
                SchoolMembership.school_id == school_id,
                SchoolMembership.user_id == target_user.id,
            )
        )
        if existing_membership is not None:
            raise HTTPException(status_code=409, detail="Membership already exists")
    elif request.action in ("membership_role_change", "membership_deactivation"):
        target_membership = session.scalar(
            select(SchoolMembership).where(
                SchoolMembership.id == request.target_id,
                SchoolMembership.school_id == school_id,
            )
        )
        if target_membership is None:
            raise HTTPException(status_code=404, detail="Approval target not found")
        if target_membership.id == requester.id:
            raise HTTPException(
                status_code=400,
                detail="You cannot request a change to your own membership",
            )
    elif request.action == "student_deactivation":
        target_student_id = session.scalar(
            select(Student.id).where(
                Student.id == request.target_id,
                Student.school_id == school_id,
                Student.is_active.is_(True),
            )
        )
        if target_student_id is None:
            raise HTTPException(status_code=404, detail="Approval target not found")
    elif request.action == "enrollment_status_change":
        target_enrollment = session.scalar(
            select(Enrollment).where(
                Enrollment.id == request.target_id,
                Enrollment.school_id == school_id,
            )
        )
        if target_enrollment is None:
            raise HTTPException(status_code=404, detail="Approval target not found")
        if (
            target_enrollment.start_date is not None
            and request.end_date is not None
            and request.end_date < target_enrollment.start_date
        ):
            raise HTTPException(status_code=422, detail="Invalid enrollment date range")


def create_approval_request(
    session: Session,
    school_id: UUID,
    requester_user_id: UUID,
    request: ApprovalRequestCreate,
) -> ApprovalRequest:
    """Create a pending proposal after checking the requester's scoped role."""
    allowed_roles = ACTION_ROLES[request.action]
    requester = _active_membership(
        session,
        school_id,
        requester_user_id,
        allowed_roles,
        lock=True,
    )
    if requester is None:
        raise HTTPException(status_code=403, detail="Insufficient role for approval request")
    _validate_target(session, school_id, requester, request)

    payload = request.model_dump(
        mode="json",
        exclude={"action", "target_id"},
        exclude_none=True,
    )
    approval = ApprovalRequest(
        school_id=school_id,
        requested_by_user_id=requester.user_id,
        requested_by_membership_id=requester.id,
        action=request.action,
        target_id=request.target_id,
        payload=payload,
        expires_at=datetime.now(UTC) + REQUEST_TTL,
    )
    session.add(approval)
    session.flush()
    _audit(
        session,
        approval,
        event="request_created",
        actor_user_id=requester.user_id,
        actor_membership_id=requester.id,
        decision="pending",
        outcome={"status": "pending"},
    )
    return approval


def _mark_expired(
    session: Session,
    approval: ApprovalRequest,
    *,
    now: datetime,
    actor_user_id: UUID | None,
    actor_membership_id: UUID | None,
) -> ApprovalRequest:
    approval.status = "expired"
    approval.decided_by_user_id = actor_user_id
    approval.decided_at = now
    approval.outcome = {"status": "expired", "reason": "approval window elapsed"}
    _audit(
        session,
        approval,
        event="expired",
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        decision="expired",
        outcome=approval.outcome,
    )
    return approval


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def list_pending_approvals(
    session: Session,
    school_id: UUID,
    viewer_user_id: UUID,
) -> list[ApprovalRequest]:
    """Expire stale requests, then return only this school's pending requests."""
    viewer = _active_membership(session, school_id, viewer_user_id, ("school_admin",), lock=True)
    if viewer is None:
        raise HTTPException(status_code=403, detail="School administrator role required")
    now = datetime.now(UTC)
    expired = session.scalars(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.school_id == school_id,
            ApprovalRequest.status == "pending",
            ApprovalRequest.expires_at <= now,
        )
        .with_for_update()
    )
    for approval in expired:
        _mark_expired(
            session,
            approval,
            now=now,
            actor_user_id=None,
            actor_membership_id=None,
        )
    return list(
        session.scalars(
            select(ApprovalRequest)
            .where(
                ApprovalRequest.school_id == school_id,
                ApprovalRequest.status == "pending",
                ApprovalRequest.expires_at > now,
            )
            .order_by(ApprovalRequest.created_at, ApprovalRequest.id)
        )
    )


def _execute_action(
    session: Session,
    approval: ApprovalRequest,
    approver: SchoolMembership,
) -> dict[str, object]:
    try:
        proposal = ApprovalRequestCreate.model_validate(
            {
                "action": approval.action,
                "target_id": approval.target_id,
                **approval.payload,
            }
        )
    except ValueError as error:
        raise HTTPException(status_code=409, detail="Approval payload is invalid") from error

    if proposal.action == "membership_role_grant":
        if proposal.role is None:
            raise HTTPException(status_code=409, detail="Approval payload is invalid")
        create_membership(
            session,
            approval.school_id,
            approver.user_id,
            MembershipCreate(user_id=approval.target_id, role=proposal.role),
        )
    elif proposal.action == "membership_role_change":
        if proposal.role is None:
            raise HTTPException(status_code=409, detail="Approval payload is invalid")
        update_membership_role(
            session,
            approval.school_id,
            approval.target_id,
            approver.id,
            MembershipRoleUpdate(role=proposal.role),
        )
    elif proposal.action == "membership_deactivation":
        deactivate_membership(
            session,
            approval.school_id,
            approval.target_id,
            approver.id,
        )
    elif proposal.action == "student_deactivation":
        update_student(
            session,
            approval.school_id,
            approval.target_id,
            StudentUpdate(is_active=False),
        )
    elif proposal.action == "enrollment_status_change":
        if proposal.status is None:
            raise HTTPException(status_code=409, detail="Approval payload is invalid")
        update_enrollment(
            session,
            approval.school_id,
            approval.target_id,
            EnrollmentUpdate(status=proposal.status, end_date=proposal.end_date),
        )
    else:
        raise HTTPException(status_code=409, detail="Approval action is not supported")
    return {"status": "executed", "action": approval.action}


def decide_approval(
    session: Session,
    school_id: UUID,
    approval_id: UUID,
    approver_user_id: UUID,
    *,
    decision: Literal["approve", "reject"],
    reason: str | None = None,
) -> ApprovalRequest:
    """Record a decision and, for approval, execute the action atomically."""
    approver = _active_membership(
        session,
        school_id,
        approver_user_id,
        ("school_admin",),
        lock=True,
    )
    if approver is None:
        raise HTTPException(status_code=403, detail="School administrator role required")
    approval = session.scalar(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.school_id == school_id,
        )
        .with_for_update()
    )
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if approval.status == "executed" and decision == "approve":
        return approval
    if approval.status != "pending":
        raise HTTPException(status_code=409, detail="Approval request is no longer pending")

    now = datetime.now(UTC)
    if _utc(approval.expires_at) <= now:
        return _mark_expired(
            session,
            approval,
            now=now,
            actor_user_id=None,
            actor_membership_id=None,
        )
    if decision == "reject":
        approval.status = "rejected"
        approval.decided_by_user_id = approver.user_id
        approval.decided_at = now
        approval.outcome = {"status": "rejected", "reason": reason}
        _audit(
            session,
            approval,
            event="rejected",
            actor_user_id=approver.user_id,
            actor_membership_id=approver.id,
            decision="rejected",
            outcome=approval.outcome,
        )
        return approval

    if approval.requested_by_user_id == approver_user_id:
        raise HTTPException(status_code=409, detail="Requesters cannot approve their own request")

    session.scalar(select(School.id).where(School.id == school_id).with_for_update())
    approver = _active_membership(
        session,
        school_id,
        approver_user_id,
        ("school_admin",),
        lock=True,
    )
    requester = _active_membership(
        session,
        school_id,
        approval.requested_by_user_id,
        ACTION_ROLES[approval.action],
        lock=True,
    )
    if approver is None or requester is None:
        raise HTTPException(status_code=403, detail="Approval authorization is no longer valid")
    if requester.id == approver.id:
        raise HTTPException(status_code=409, detail="Requesters cannot approve their own request")

    _audit(
        session,
        approval,
        event="approved",
        actor_user_id=approver.user_id,
        actor_membership_id=approver.id,
        decision="approved",
        outcome={"status": "execution_started"},
    )
    approval.outcome = _execute_action(session, approval, approver)
    approval.status = "executed"
    approval.decided_by_user_id = approver.user_id
    approval.decided_at = now
    _audit(
        session,
        approval,
        event="executed",
        actor_user_id=approver.user_id,
        actor_membership_id=approver.id,
        decision="executed",
        outcome=approval.outcome,
    )
    session.flush()
    return approval


def list_approval_audit(
    session: Session,
    school_id: UUID,
    approval_id: UUID,
    viewer_user_id: UUID,
) -> list[ApprovalAuditEvent]:
    viewer = _active_membership(session, school_id, viewer_user_id, ("school_admin",))
    if viewer is None:
        raise HTTPException(status_code=403, detail="School administrator role required")
    exists = session.scalar(
        select(ApprovalRequest.id).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.school_id == school_id,
        )
    )
    if exists is None:
        raise HTTPException(status_code=404, detail="Approval request not found")
    return list(
        session.scalars(
            select(ApprovalAuditEvent)
            .where(
                ApprovalAuditEvent.school_id == school_id,
                ApprovalAuditEvent.approval_request_id == approval_id,
            )
            .order_by(ApprovalAuditEvent.occurred_at, ApprovalAuditEvent.id)
        )
    )


def list_approval_history(
    session: Session,
    school_id: UUID,
    viewer_user_id: UUID,
) -> list[tuple[ApprovalRequest, list[ApprovalAuditEvent]]]:
    """Return recent approval decisions and audit events for a school administrator."""
    viewer = _active_membership(session, school_id, viewer_user_id, ("school_admin",))
    if viewer is None:
        raise HTTPException(status_code=403, detail="School administrator role required")

    list_pending_approvals(session, school_id, viewer_user_id)
    approvals = list(
        session.scalars(
            select(ApprovalRequest)
            .where(ApprovalRequest.school_id == school_id)
            .order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id.desc())
            .limit(100)
        )
    )
    if not approvals:
        return []

    approval_ids = [approval.id for approval in approvals]
    audit_events = session.scalars(
        select(ApprovalAuditEvent)
        .where(
            ApprovalAuditEvent.school_id == school_id,
            ApprovalAuditEvent.approval_request_id.in_(approval_ids),
        )
        .order_by(ApprovalAuditEvent.occurred_at, ApprovalAuditEvent.id)
    )
    events_by_approval: dict[UUID, list[ApprovalAuditEvent]] = {
        approval_id: [] for approval_id in approval_ids
    }
    for event in audit_events:
        events_by_approval[event.approval_request_id].append(event)
    return [(approval, events_by_approval[approval.id]) for approval in approvals]
