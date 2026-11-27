"""School discovery and membership administration routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from edupilot_api.database import get_database_session
from edupilot_api.dependencies import (
    get_current_user,
    require_school_admin,
    require_school_membership,
)
from edupilot_api.models import ApprovalRequest, School, SchoolMembership, User
from edupilot_api.schemas import (
    ApprovalRequestCreate,
    ApprovalRequestResponse,
    MembershipCreate,
    MembershipResponse,
    MembershipRoleUpdate,
    SchoolResponse,
)
from edupilot_api.services.approvals import create_approval_request
from edupilot_api.services.operations import (
    list_user_schools,
)

router = APIRouter(prefix="/schools", tags=["schools"])


@router.get("", response_model=list[SchoolResponse])
def get_schools(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_database_session),
) -> list[School]:
    """List only active schools for which the caller has an active membership."""
    return list_user_schools(session, user.id)


@router.get("/{school_id}/membership", response_model=MembershipResponse)
def get_my_membership(
    membership: SchoolMembership = Depends(require_school_membership),
) -> SchoolMembership:
    """Return only the authenticated user's active membership in this school."""
    return membership


@router.get(
    "/{school_id}/memberships",
    response_model=list[MembershipResponse],
)
def get_memberships(
    school_id: UUID,
    _: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> list[SchoolMembership]:
    return list(
        session.scalars(
            select(SchoolMembership)
            .where(SchoolMembership.school_id == school_id)
            .order_by(SchoolMembership.created_at, SchoolMembership.id)
        )
    )


@router.post(
    "/{school_id}/memberships",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def add_membership(
    school_id: UUID,
    request: MembershipCreate,
    admin: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> ApprovalRequest:
    """Request approval to grant a school role to another provisioned user."""
    return create_approval_request(
        session,
        school_id,
        admin.user_id,
        ApprovalRequestCreate(
            action="membership_role_grant",
            target_id=request.user_id,
            role=request.role,
        ),
    )


@router.patch(
    "/{school_id}/memberships/{membership_id}",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def edit_membership(
    school_id: UUID,
    membership_id: UUID,
    request: MembershipRoleUpdate,
    admin: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> ApprovalRequest:
    """Request an administrator-approved role change for another member."""
    return create_approval_request(
        session,
        school_id,
        admin.user_id,
        ApprovalRequestCreate(
            action="membership_role_change",
            target_id=membership_id,
            role=request.role,
        ),
    )


@router.delete(
    "/{school_id}/memberships/{membership_id}",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def request_membership_deactivation(
    school_id: UUID,
    membership_id: UUID,
    admin: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> ApprovalRequest:
    """Request approval to deactivate another membership."""
    return create_approval_request(
        session,
        school_id,
        admin.user_id,
        ApprovalRequestCreate(
            action="membership_deactivation",
            target_id=membership_id,
        ),
    )
