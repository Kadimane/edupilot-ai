"""Attendance records linked to the enrollment they document."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from edupilot_api.models.base import Base, TimestampMixin, uuid_primary_key

if TYPE_CHECKING:
    from edupilot_api.models.classroom import Class
    from edupilot_api.models.enrollment import Enrollment
    from edupilot_api.models.school import School
    from edupilot_api.models.student import Student


class AttendanceRecord(TimestampMixin, Base):
    """One student's attendance status for a class on a calendar date.

    Set school_id, student_id, class_id, and enrollment_id explicitly.
    The composite foreign key protects their consistency. The write service
    must also validate attendance_date against the enrollment date range.
    """

    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint(
            "school_id",
            "student_id",
            "class_id",
            "attendance_date",
            name="uq_attendance_student_class_date",
        ),
        ForeignKeyConstraint(
            ["school_id", "enrollment_id", "student_id", "class_id"],
            [
                "enrollments.school_id",
                "enrollments.id",
                "enrollments.student_id",
                "enrollments.class_id",
            ],
            name="fk_attendance_records_enrollment",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["school_id", "student_id"],
            ["students.school_id", "students.id"],
            name="fk_attendance_records_student",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["school_id", "class_id"],
            ["classes.school_id", "classes.id"],
            name="fk_attendance_records_class",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('present', 'absent', 'tardy', 'excused')",
            name="valid_status",
        ),
        Index("ix_attendance_records_school_date", "school_id", "attendance_date"),
        Index("ix_attendance_records_school_enrollment", "school_id", "enrollment_id"),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    enrollment_id: Mapped[UUID] = mapped_column(nullable=False)
    student_id: Mapped[UUID] = mapped_column(nullable=False)
    class_id: Mapped[UUID] = mapped_column(nullable=False)
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)

    school: Mapped[School] = relationship(foreign_keys=[school_id], viewonly=True)
    enrollment: Mapped[Enrollment] = relationship(
        back_populates="attendance_records",
        primaryjoin=(
            "and_(Enrollment.id == foreign(AttendanceRecord.enrollment_id), "
            "Enrollment.school_id == AttendanceRecord.school_id, "
            "Enrollment.student_id == AttendanceRecord.student_id, "
            "Enrollment.class_id == AttendanceRecord.class_id)"
        ),
    )
    student: Mapped[Student] = relationship(
        back_populates="attendance_records",
        primaryjoin=(
            "and_(Student.id == foreign(AttendanceRecord.student_id), "
            "Student.school_id == AttendanceRecord.school_id)"
        ),
    )
    class_: Mapped[Class] = relationship(
        back_populates="attendance_records",
        primaryjoin=(
            "and_(Class.id == foreign(AttendanceRecord.class_id), "
            "Class.school_id == AttendanceRecord.school_id)"
        ),
    )
