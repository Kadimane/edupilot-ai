"""School-scoped attendance summary routes."""

from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from edupilot_api.database import get_database_session
from edupilot_api.dependencies import require_school_membership
from edupilot_api.models import AttendanceRecord, SchoolMembership
from edupilot_api.schemas import AttendanceStatusCount, AttendanceSummaryResponse

router = APIRouter(prefix="/schools/{school_id}/attendance", tags=["attendance"])


@router.get("/summary", response_model=AttendanceSummaryResponse)
def get_attendance_summary(
    school_id: UUID,
    start_date: date | None = None,
    end_date: date | None = None,
    membership: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> AttendanceSummaryResponse:
    """Summarize recorded attendance for this school and a bounded date window."""
    if membership.role not in ("school_admin", "teacher"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient role",
        )
    until = end_date or date.today()
    since = start_date or until - timedelta(days=29)
    if since > until:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")

    rows = session.execute(
        select(AttendanceRecord.status, func.count(AttendanceRecord.id))
        .where(
            AttendanceRecord.school_id == school_id,
            AttendanceRecord.attendance_date >= since,
            AttendanceRecord.attendance_date <= until,
        )
        .group_by(AttendanceRecord.status)
        .order_by(AttendanceRecord.status)
    )
    statuses = [
        AttendanceStatusCount.model_validate({"status": attendance_status, "count": count})
        for attendance_status, count in rows
    ]
    return AttendanceSummaryResponse(
        start_date=since,
        end_date=until,
        total_records=sum(item.count for item in statuses),
        statuses=statuses,
    )
