"""School-scoped operations and controlled membership services."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from edupilot_api.models import (
    Class,
    Enrollment,
    Guardian,
    School,
    SchoolMembership,
    Student,
    StudentGuardian,
    User,
)
from edupilot_api.schemas import (
    ClassCreate,
    EnrollmentCreate,
    EnrollmentUpdate,
    GuardianCreate,
    MembershipCreate,
    MembershipRoleUpdate,
    StudentCreate,
    StudentGuardianCreate,
    StudentUpdate,
)


def _insert_or_conflict[T](session: Session, record: T, message: str) -> T:
    try:
        with session.begin_nested():
            session.add(record)
            session.flush()
    except IntegrityError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message) from error
    return record


def list_user_schools(session: Session, user_id: UUID) -> list[School]:
    return list(
        session.scalars(
            select(School)
            .join(SchoolMembership, SchoolMembership.school_id == School.id)
            .where(
                SchoolMembership.user_id == user_id,
                SchoolMembership.is_active.is_(True),
                School.is_active.is_(True),
            )
            .order_by(School.name, School.id)
        )
    )


def create_membership(
    session: Session,
    school_id: UUID,
    creator_id: UUID,
    request: MembershipCreate,
) -> SchoolMembership:
    if request.user_id == creator_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot assign a role to your own account",
        )
    target_user = session.scalar(
        select(User).where(
            User.id == request.user_id,
            User.is_active.is_(True),
            User.oidc_issuer.is_not(None),
            User.oidc_subject.is_not(None),
        )
    )
    if target_user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    membership = SchoolMembership(
        school_id=school_id,
        user_id=target_user.id,
        role=request.role,
        is_active=True,
    )
    return _insert_or_conflict(session, membership, "Membership already exists")


def update_membership_role(
    session: Session,
    school_id: UUID,
    membership_id: UUID,
    actor_membership_id: UUID,
    request: MembershipRoleUpdate,
) -> SchoolMembership:
    membership = session.scalar(
        select(SchoolMembership).where(
            SchoolMembership.id == membership_id,
            SchoolMembership.school_id == school_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Membership not found")
    if membership.id == actor_membership_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot change your own role",
        )
    if (
        membership.role == "school_admin"
        and request.role != "school_admin"
        and membership.is_active
    ):
        active_admins = session.scalar(
            select(SchoolMembership.id)
            .where(
                SchoolMembership.school_id == school_id,
                SchoolMembership.role == "school_admin",
                SchoolMembership.is_active.is_(True),
                SchoolMembership.id != membership.id,
            )
            .limit(1)
        )
        if active_admins is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot demote the last school administrator",
            )
    membership.role = request.role
    return membership


def deactivate_membership(
    session: Session,
    school_id: UUID,
    membership_id: UUID,
    actor_membership_id: UUID,
) -> SchoolMembership:
    session.scalar(select(School).where(School.id == school_id).with_for_update())
    membership = session.scalar(
        select(SchoolMembership)
        .where(
            SchoolMembership.id == membership_id,
            SchoolMembership.school_id == school_id,
        )
        .with_for_update()
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Membership not found")
    if membership.id == actor_membership_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot deactivate your own membership",
        )
    remaining_admin = session.scalar(
        select(SchoolMembership.id)
        .where(
            SchoolMembership.school_id == school_id,
            SchoolMembership.role == "school_admin",
            SchoolMembership.is_active.is_(True),
            SchoolMembership.id != membership.id,
        )
        .limit(1)
    )
    if membership.role == "school_admin" and membership.is_active and remaining_admin is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot deactivate the last school administrator",
        )
    membership.is_active = False
    return membership


def create_student(session: Session, school_id: UUID, request: StudentCreate) -> Student:
    student = Student(
        school_id=school_id,
        student_identifier=request.student_identifier,
        display_name=request.display_name,
    )
    return _insert_or_conflict(session, student, "Student identifier already exists")


def create_guardian(session: Session, school_id: UUID, request: GuardianCreate) -> Guardian:
    guardian = Guardian(
        school_id=school_id,
        name=request.name,
        phone_number=request.phone_number,
        email=request.email,
    )
    return _insert_or_conflict(session, guardian, "Unable to create guardian")


def create_student_guardian(
    session: Session,
    school_id: UUID,
    student_id: UUID,
    request: StudentGuardianCreate,
) -> StudentGuardian:
    require_student(session, school_id, student_id)
    guardian = session.scalar(
        select(Guardian).where(
            Guardian.id == request.guardian_id,
            Guardian.school_id == school_id,
            Guardian.is_active.is_(True),
        )
    )
    if guardian is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guardian not found")
    link = StudentGuardian(
        school_id=school_id,
        student_id=student_id,
        guardian_id=guardian.id,
        relationship_type=request.relationship_type,
    )
    return _insert_or_conflict(session, link, "Guardian link already exists")


def create_class(session: Session, school_id: UUID, request: ClassCreate) -> Class:
    if request.teacher_membership_id is not None:
        teacher = session.scalar(
            select(SchoolMembership).where(
                SchoolMembership.id == request.teacher_membership_id,
                SchoolMembership.school_id == school_id,
                SchoolMembership.role == "teacher",
                SchoolMembership.is_active.is_(True),
            )
        )
        if teacher is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Active teacher membership not found",
            )
    classroom = Class(
        school_id=school_id,
        class_identifier=request.class_identifier,
        name=request.name,
        teacher_membership_id=request.teacher_membership_id,
    )
    return _insert_or_conflict(session, classroom, "Class identifier already exists")


def create_enrollment(session: Session, school_id: UUID, request: EnrollmentCreate) -> Enrollment:
    if (
        request.start_date is not None
        and request.end_date is not None
        and request.end_date < request.start_date
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date range"
        )
    student = session.scalar(
        select(Student).where(
            Student.id == request.student_id,
            Student.school_id == school_id,
            Student.is_active.is_(True),
        )
    )
    classroom = session.scalar(
        select(Class).where(
            Class.id == request.class_id,
            Class.school_id == school_id,
            Class.is_active.is_(True),
        )
    )
    if student is None or classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Student or class not found"
        )
    enrollment = Enrollment(
        school_id=school_id,
        student_id=student.id,
        class_id=classroom.id,
        status=request.status,
        start_date=request.start_date,
        end_date=request.end_date,
    )
    return _insert_or_conflict(session, enrollment, "A pending or active enrollment already exists")


def update_enrollment(
    session: Session, school_id: UUID, enrollment_id: UUID, request: EnrollmentUpdate
) -> Enrollment:
    enrollment = session.scalar(
        select(Enrollment).where(
            Enrollment.id == enrollment_id,
            Enrollment.school_id == school_id,
        )
    )
    if enrollment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Enrollment not found")
    if (
        enrollment.start_date is not None
        and request.end_date is not None
        and request.end_date < enrollment.start_date
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid date range"
        )
    enrollment.status = request.status
    enrollment.end_date = request.end_date
    try:
        session.flush()
    except IntegrityError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending or active enrollment already exists",
        ) from error
    return enrollment


def require_student(session: Session, school_id: UUID, student_id: UUID) -> Student:
    student = session.scalar(
        select(Student).where(Student.id == student_id, Student.school_id == school_id)
    )
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")
    return student


def update_student(
    session: Session, school_id: UUID, student_id: UUID, request: StudentUpdate
) -> Student:
    student = require_student(session, school_id, student_id)
    if request.display_name is not None:
        student.display_name = request.display_name
    if request.is_active is not None:
        student.is_active = request.is_active
    return student


def list_enrollments(session: Session, school_id: UUID) -> list[Enrollment]:
    return list(
        session.scalars(
            select(Enrollment)
            .where(Enrollment.school_id == school_id)
            .order_by(Enrollment.created_at, Enrollment.id)
        )
    )
