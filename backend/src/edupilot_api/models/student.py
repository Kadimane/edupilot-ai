"""Minimal school-scoped student model."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from edupilot_api.models.base import Base, TimestampMixin, uuid_primary_key

if TYPE_CHECKING:
    from edupilot_api.models.attendance import AttendanceRecord
    from edupilot_api.models.enrollment import Enrollment
    from edupilot_api.models.guardian import StudentGuardian
    from edupilot_api.models.school import School


class Student(TimestampMixin, Base):
    """A student identified only by school operations data."""

    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint("school_id", "id", name="uq_students_school_id"),
        UniqueConstraint("school_id", "student_identifier", name="uq_students_school_identifier"),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    student_identifier: Mapped[str] = mapped_column(String(100), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    school: Mapped[School] = relationship(foreign_keys=[school_id], viewonly=True)
    guardian_links: Mapped[list[StudentGuardian]] = relationship(
        back_populates="student",
        primaryjoin=(
            "and_(Student.id == foreign(StudentGuardian.student_id), "
            "Student.school_id == StudentGuardian.school_id)"
        ),
        passive_deletes="all",
    )
    enrollments: Mapped[list[Enrollment]] = relationship(
        back_populates="student",
        primaryjoin=(
            "and_(Student.id == foreign(Enrollment.student_id), "
            "Student.school_id == Enrollment.school_id)"
        ),
        passive_deletes="all",
    )
    attendance_records: Mapped[list[AttendanceRecord]] = relationship(
        back_populates="student",
        primaryjoin=(
            "and_(Student.id == foreign(AttendanceRecord.student_id), "
            "Student.school_id == AttendanceRecord.school_id)"
        ),
        passive_deletes="all",
    )
