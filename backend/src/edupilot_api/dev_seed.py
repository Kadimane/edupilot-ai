"""Create a small, fictional dataset in an explicitly approved local database."""

from __future__ import annotations

import argparse
import os
from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from edupilot_api.config import Settings
from edupilot_api.database import create_database_engine, create_session_factory
from edupilot_api.models import (
    Assessment,
    AttendanceRecord,
    Class,
    Enrollment,
    Grade,
    School,
    SchoolMembership,
    Student,
    User,
)

SCHOOL_SLUG = "willow-creek-academy"
SAMPLE_ATTENDANCE_DATE = date(2026, 11, 30)
SAMPLE_ASSESSMENT_DATE = date(2026, 11, 28)
SUBJECT_ENV_VARS = (
    "SEED_ADMIN_SUBJECT",
    "SEED_TEACHER_MAYA_SUBJECT",
    "SEED_TEACHER_DANIEL_SUBJECT",
)
USERS = (
    ("admin@willow-creek.example.test", "school_admin"),
    ("maya@willow-creek.example.test", "teacher"),
    ("daniel@willow-creek.example.test", "teacher"),
)
CLASSES = (
    ("G5-A", "Grade 5 - Cedar", 1),
    ("G5-B", "Grade 5 - Maple", 2),
    ("G6-A", "Grade 6 - Oak", 1),
)
STUDENTS = (
    ("WC-501", "Amara Njoroge", 0),
    ("WC-502", "Ethan Kamau", 0),
    ("WC-503", "Leila Otieno", 0),
    ("WC-504", "Noah Mwangi", 0),
    ("WC-505", "Zuri Wambui", 0),
    ("WC-506", "Amani Kiptoo", 1),
    ("WC-507", "Nia Hassan", 1),
    ("WC-508", "Tariq Mutua", 1),
    ("WC-509", "Imani Barasa", 1),
    ("WC-510", "Leo Maina", 1),
    ("WC-601", "Sofia Kilonzo", 2),
    ("WC-602", "Kai Muthoni", 2),
    ("WC-603", "Asha Wekesa", 2),
    ("WC-604", "Milan Kariuki", 2),
    ("WC-605", "Elena Odhiambo", 2),
)


def load_seed_subjects(environ: Mapping[str, str] = os.environ) -> tuple[str, str, str]:
    """Read the three required OIDC subject IDs from process environment values."""
    missing = [name for name in SUBJECT_ENV_VARS if not environ.get(name, "").strip()]
    if missing:
        names = ", ".join(missing)
        raise RuntimeError(f"Missing required OIDC seed subject environment variable(s): {names}")
    return tuple(environ[name].strip() for name in SUBJECT_ENV_VARS)  # type: ignore[return-value]


def seed(session: Session, identity_issuer: str, subjects: tuple[str, str, str]) -> None:
    """Add the demo school's records, creating missing records without overwrites."""
    school = session.scalar(select(School).where(School.slug == SCHOOL_SLUG))
    if school is None:
        school = School(slug=SCHOOL_SLUG, name="Willow Creek Academy")
        session.add(school)
        session.flush()
    elif school.name != "Willow Creek Academy":
        raise ValueError(f"Existing school {SCHOOL_SLUG!r} differs from the seed definition")

    memberships: list[SchoolMembership] = []
    for (email, role), subject in zip(USERS, subjects, strict=True):
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            collision = session.scalar(
                select(User.id).where(
                    User.oidc_issuer == identity_issuer,
                    User.oidc_subject == subject,
                )
            )
            if collision is not None:
                raise ValueError(f"Seed identity {subject!r} is already used by another account")
            user = User(email=email, oidc_issuer=identity_issuer, oidc_subject=subject)
            session.add(user)
            session.flush()
        elif user.oidc_issuer != identity_issuer or user.oidc_subject != subject:
            raise ValueError(f"Existing account {email!r} does not match the seed identity")

        membership = session.scalar(
            select(SchoolMembership).where(
                SchoolMembership.school_id == school.id,
                SchoolMembership.user_id == user.id,
            )
        )
        if membership is None:
            membership = SchoolMembership(school_id=school.id, user_id=user.id, role=role)
            session.add(membership)
            session.flush()
        elif membership.role != role:
            raise ValueError(f"Existing membership for {email!r} has a different role")
        memberships.append(membership)

    classes: list[Class] = []
    for identifier, name, teacher_index in CLASSES:
        class_ = session.scalar(
            select(Class).where(
                Class.school_id == school.id,
                Class.class_identifier == identifier,
            )
        )
        teacher = memberships[teacher_index]
        if class_ is None:
            class_ = Class(
                school_id=school.id,
                class_identifier=identifier,
                name=name,
                teacher_membership_id=teacher.id,
            )
            session.add(class_)
            session.flush()
        elif class_.name != name or class_.teacher_membership_id != teacher.id:
            raise ValueError(f"Existing class {identifier!r} differs from the seed definition")
        classes.append(class_)

    enrollments: dict[str, Enrollment] = {}
    for identifier, display_name, class_index in STUDENTS:
        student = session.scalar(
            select(Student).where(
                Student.school_id == school.id,
                Student.student_identifier == identifier,
            )
        )
        if student is None:
            student = Student(
                school_id=school.id,
                student_identifier=identifier,
                display_name=display_name,
            )
            session.add(student)
            session.flush()
        elif student.display_name != display_name:
            raise ValueError(f"Existing student {identifier!r} differs from the seed definition")

        enrollment = session.scalar(
            select(Enrollment).where(
                Enrollment.school_id == school.id,
                Enrollment.student_id == student.id,
                Enrollment.class_id == classes[class_index].id,
                Enrollment.status == "active",
            )
        )
        if enrollment is None:
            enrollment = Enrollment(
                school_id=school.id,
                student_id=student.id,
                class_id=classes[class_index].id,
                status="active",
                start_date=date(2026, 1, 12),
            )
            session.add(enrollment)
            session.flush()
        enrollments[identifier] = enrollment

    assessment = session.scalar(
        select(Assessment).where(
            Assessment.school_id == school.id,
            Assessment.class_id == classes[0].id,
            Assessment.title == "Fractions Check-in",
        )
    )
    if assessment is None:
        assessment = Assessment(
            school_id=school.id,
            class_id=classes[0].id,
            assessment_type="quiz",
            title="Fractions Check-in",
            maximum_score=Decimal("20"),
            assessment_date=SAMPLE_ASSESSMENT_DATE,
        )
        session.add(assessment)
        session.flush()

    for index, (student_identifier, _, class_index) in enumerate(STUDENTS):
        enrollment = enrollments[student_identifier]
        if class_index == 0:
            grade = session.scalar(
                select(Grade).where(
                    Grade.school_id == school.id,
                    Grade.assessment_id == assessment.id,
                    Grade.enrollment_id == enrollment.id,
                    Grade.attempt_number == 1,
                )
            )
            if grade is None:
                session.add(
                    Grade(
                        school_id=school.id,
                        assessment_id=assessment.id,
                        enrollment_id=enrollment.id,
                        class_id=classes[0].id,
                        score=Decimal(str(12 + (index % 9))),
                        teacher_feedback="Good progress with equivalent fractions.",
                    )
                )

        attendance_date = SAMPLE_ATTENDANCE_DATE
        attendance = session.scalar(
            select(AttendanceRecord).where(
                AttendanceRecord.school_id == school.id,
                AttendanceRecord.student_id == enrollment.student_id,
                AttendanceRecord.class_id == enrollment.class_id,
                AttendanceRecord.attendance_date == attendance_date,
            )
        )
        if attendance is None:
            session.add(
                AttendanceRecord(
                    school_id=school.id,
                    enrollment_id=enrollment.id,
                    student_id=enrollment.student_id,
                    class_id=enrollment.class_id,
                    attendance_date=attendance_date,
                    status="absent" if index == 7 else "present",
                )
            )


def ensure_safe_target(settings: Settings) -> None:
    """Require explicit opt-in and a loopback, recognized development database."""
    environment = os.environ.get("EDUPILOT_SEED_ENV", "").lower()
    if environment not in {"development", "test"}:
        raise RuntimeError("Set EDUPILOT_SEED_ENV=development or test to authorize demo seeding")
    if settings.database_host.lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Refusing to seed a non-loopback database host")
    allowed_databases = {"edupilot", "edupilot_dev", "edupilot_test", "edupilot_ai_test"}
    if settings.database_name not in allowed_databases:
        raise RuntimeError("Refusing to seed an unrecognized development database name")


def main() -> None:
    """Seed the local development database. This command never applies migrations."""
    argparse.ArgumentParser(description=__doc__).parse_args()
    subjects = load_seed_subjects()
    # Do not allow Pydantic to load .env: authorization and connection details must be explicit.
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    ensure_safe_target(settings)
    if not settings.oidc_issuer:
        raise RuntimeError("Configure OIDC_ISSUER to match the local identity provider")
    engine = create_database_engine(settings)
    factory = create_session_factory(engine)
    try:
        with factory() as session, session.begin():
            seed(session, settings.oidc_issuer, subjects)
    finally:
        engine.dispose()
    print("Development sample data is ready.")


if __name__ == "__main__":
    main()
