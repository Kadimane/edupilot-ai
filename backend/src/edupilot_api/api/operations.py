"""School-scoped student, guardian, class, and enrollment routes."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from edupilot_api.database import get_database_session
from edupilot_api.dependencies import require_school_admin, require_school_membership
from edupilot_api.models import (
    ApprovalRequest,
    Class,
    Enrollment,
    Guardian,
    SchoolMembership,
    Student,
    StudentGuardian,
)
from edupilot_api.schemas import (
    ApprovalRequestCreate,
    ApprovalRequestResponse,
    ClassCreate,
    ClassResponse,
    EnrollmentCreate,
    EnrollmentResponse,
    EnrollmentUpdate,
    GuardianCreate,
    GuardianResponse,
    StudentCreate,
    StudentGuardianCreate,
    StudentGuardianResponse,
    StudentResponse,
    StudentUpdate,
)
from edupilot_api.services.approvals import create_approval_request
from edupilot_api.services.operations import (
    create_class,
    create_enrollment,
    create_guardian,
    create_student,
    create_student_guardian,
    list_enrollments,
    update_student,
)

router = APIRouter(prefix="/schools/{school_id}", tags=["school operations"])


def _require_roles(membership: SchoolMembership, *roles: str) -> None:
    if membership.role not in roles:
        raise HTTPException(status_code=403, detail="Insufficient role")


@router.get("/students", response_model=list[StudentResponse])
def get_students(
    school_id: UUID,
    _: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> list[Student]:
    return list(
        session.scalars(
            select(Student)
            .where(Student.school_id == school_id, Student.is_active.is_(True))
            .order_by(Student.display_name, Student.id)
        )
    )


@router.post(
    "/students",
    response_model=StudentResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_student(
    school_id: UUID,
    request: StudentCreate,
    membership: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> Student:
    _require_roles(membership, "school_admin", "teacher", "staff")
    return create_student(session, school_id, request)


@router.patch(
    "/students/{student_id}",
    response_model=StudentResponse | ApprovalRequestResponse,
)
def edit_student(
    school_id: UUID,
    student_id: UUID,
    request: StudentUpdate,
    response: Response,
    membership: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> Student | ApprovalRequest:
    _require_roles(membership, "school_admin", "teacher", "staff")
    if request.is_active is False:
        if request.display_name is not None:
            raise HTTPException(
                status_code=422,
                detail="Change the display name separately from requesting deactivation",
            )
        response.status_code = status.HTTP_202_ACCEPTED
        return create_approval_request(
            session,
            school_id,
            membership.user_id,
            ApprovalRequestCreate(
                action="student_deactivation",
                target_id=student_id,
            ),
        )
    return update_student(session, school_id, student_id, request)


@router.get("/guardians", response_model=list[GuardianResponse])
def get_guardians(
    school_id: UUID,
    _: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> list[Guardian]:
    return list(
        session.scalars(
            select(Guardian)
            .where(Guardian.school_id == school_id, Guardian.is_active.is_(True))
            .order_by(Guardian.name, Guardian.id)
        )
    )


@router.post(
    "/guardians",
    response_model=GuardianResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_guardian(
    school_id: UUID,
    request: GuardianCreate,
    membership: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> Guardian:
    _require_roles(membership, "school_admin", "teacher", "staff")
    return create_guardian(session, school_id, request)


@router.post(
    "/students/{student_id}/guardians",
    response_model=StudentGuardianResponse,
    status_code=status.HTTP_201_CREATED,
)
def link_guardian(
    school_id: UUID,
    student_id: UUID,
    request: StudentGuardianCreate,
    membership: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> StudentGuardian:
    _require_roles(membership, "school_admin", "teacher", "staff")
    return create_student_guardian(session, school_id, student_id, request)


@router.get("/classes", response_model=list[ClassResponse])
def get_classes(
    school_id: UUID,
    _: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> list[Class]:
    return list(
        session.scalars(
            select(Class)
            .where(Class.school_id == school_id, Class.is_active.is_(True))
            .order_by(Class.name, Class.id)
        )
    )


@router.post(
    "/classes",
    response_model=ClassResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_class(
    school_id: UUID,
    request: ClassCreate,
    _: SchoolMembership = Depends(require_school_admin),
    session: Session = Depends(get_database_session),
) -> Class:
    return create_class(session, school_id, request)


@router.get("/enrollments", response_model=list[EnrollmentResponse])
def get_enrollments(
    school_id: UUID,
    _: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> list[Enrollment]:
    return list_enrollments(session, school_id)


@router.post(
    "/enrollments",
    response_model=EnrollmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_enrollment(
    school_id: UUID,
    request: EnrollmentCreate,
    membership: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> Enrollment:
    _require_roles(membership, "school_admin", "teacher")
    return create_enrollment(session, school_id, request)


@router.patch(
    "/enrollments/{enrollment_id}",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def edit_enrollment(
    school_id: UUID,
    enrollment_id: UUID,
    request: EnrollmentUpdate,
    membership: SchoolMembership = Depends(require_school_membership),
    session: Session = Depends(get_database_session),
) -> ApprovalRequest:
    _require_roles(membership, "school_admin", "teacher")
    return create_approval_request(
        session,
        school_id,
        membership.user_id,
        ApprovalRequestCreate(
            action="enrollment_status_change",
            target_id=enrollment_id,
            status=request.status,
            end_date=request.end_date,
        ),
    )
