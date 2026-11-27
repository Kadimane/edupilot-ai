"""School-scoped approval request and decision routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from edupilot_api.database import get_database_session
from edupilot_api.dependencies import require_school_admin, require_school_membership
from edupilot_api.models import ApprovalAuditEvent, ApprovalRequest, SchoolMembership
from edupilot_api.schemas import (
    ApprovalAuditResponse,
    ApprovalDecisionRequest,
    ApprovalHistoryResponse,
    ApprovalRequestCreate,
    ApprovalRequestResponse,
)
from edupilot_api.services.approvals import (
    create_approval_request,
    decide_approval,
    list_approval_audit,
    list_approval_history,
    list_pending_approvals,
)

router = APIRouter(prefix="/schools/{school_id}/approvals", tags=["approvals"])


@router.post(
    "",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_approval(
    school_id: UUID,
    request: ApprovalRequestCreate,
    membership: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> ApprovalRequest:
    return create_approval_request(session, school_id, membership.user_id, request)


@router.get("/pending", response_model=list[ApprovalRequestResponse])
def get_pending_approvals(
    school_id: UUID,
    membership: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> list[ApprovalRequest]:
    return list_pending_approvals(session, school_id, membership.user_id)


@router.post(
    "/{approval_id}/approve",
    response_model=ApprovalRequestResponse,
)
def approve_request(
    school_id: UUID,
    approval_id: UUID,
    request: ApprovalDecisionRequest,
    membership: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> ApprovalRequest:
    return decide_approval(
        session,
        school_id,
        approval_id,
        membership.user_id,
        decision="approve",
        reason=request.reason,
    )


@router.post(
    "/{approval_id}/reject",
    response_model=ApprovalRequestResponse,
)
def reject_request(
    school_id: UUID,
    approval_id: UUID,
    request: ApprovalDecisionRequest,
    membership: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> ApprovalRequest:
    return decide_approval(
        session,
        school_id,
        approval_id,
        membership.user_id,
        decision="reject",
        reason=request.reason,
    )


@router.get(
    "/{approval_id}/audit",
    response_model=list[ApprovalAuditResponse],
)
def get_approval_audit(
    school_id: UUID,
    approval_id: UUID,
    membership: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> list[ApprovalAuditEvent]:
    return list_approval_audit(
        session,
        school_id,
        approval_id,
        membership.user_id,
    )


@router.get(
    "/history",
    response_model=list[ApprovalHistoryResponse],
)
def get_approval_history(
    school_id: UUID,
    membership: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> list[ApprovalHistoryResponse]:
    return [
        ApprovalHistoryResponse(
            approval=ApprovalRequestResponse.model_validate(approval),
            events=[ApprovalAuditResponse.model_validate(event) for event in events],
        )
        for approval, events in list_approval_history(session, school_id, membership.user_id)
    ]
