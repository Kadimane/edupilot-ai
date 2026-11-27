"""Historical student-to-class enrollment model."""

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
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from edupilot_api.models.base import Base, TimestampMixin, uuid_primary_key

if TYPE_CHECKING:
    from edupilot_api.models.assessment import Grade
    from edupilot_api.models.attendance import AttendanceRecord
    from edupilot_api.models.classroom import Class
    from edupilot_api.models.school import School
    from edupilot_api.models.student import Student


class Enrollment(TimestampMixin, Base):
    """A student's enrollment history in a school class.

    Set school_id explicitly along with student_id and class_id. Assigning the
    student or class relationship does not set the tenant scope.
    """

    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("school_id", "id", name="uq_enrollments_school_id"),
        UniqueConstraint(
            "school_id",
            "id",
            "class_id",
            name="uq_enrollments_school_id_class",
        ),
        UniqueConstraint(
            "school_id",
            "id",
            "student_id",
            "class_id",
            name="uq_enrollments_school_id_student_class",
        ),
        ForeignKeyConstraint(
            ["school_id", "student_id"],
            ["students.school_id", "students.id"],
            name="fk_enrollments_student",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["school_id", "class_id"],
            ["classes.school_id", "classes.id"],
            name="fk_enrollments_class",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('pending', 'active', 'withdrawn', 'completed')",
            name="valid_status",
        ),
        CheckConstraint(
            "start_date IS NULL OR end_date IS NULL OR end_date >= start_date",
            name="valid_date_range",
        ),
        Index(
            "uq_enrollments_one_pending_or_active",
            "school_id",
            "student_id",
            "class_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'active')"),
        ),
        Index("ix_enrollments_school_student", "school_id", "student_id"),
        Index("ix_enrollments_school_class", "school_id", "class_id"),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[UUID] = mapped_column(nullable=False)
    class_id: Mapped[UUID] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)

    school: Mapped[School] = relationship(foreign_keys=[school_id], viewonly=True)
    student: Mapped[Student] = relationship(
        back_populates="enrollments",
        primaryjoin=(
            "and_(Student.id == foreign(Enrollment.student_id), "
            "Student.school_id == Enrollment.school_id)"
        ),
    )
    class_: Mapped[Class] = relationship(
        back_populates="enrollments",
        primaryjoin=(
            "and_(Class.id == foreign(Enrollment.class_id), "
            "Class.school_id == Enrollment.school_id)"
        ),
    )
    attendance_records: Mapped[list[AttendanceRecord]] = relationship(
        back_populates="enrollment",
        primaryjoin=(
            "and_(Enrollment.id == foreign(AttendanceRecord.enrollment_id), "
            "Enrollment.school_id == AttendanceRecord.school_id, "
            "Enrollment.student_id == AttendanceRecord.student_id, "
            "Enrollment.class_id == AttendanceRecord.class_id)"
        ),
        passive_deletes="all",
    )
    grades: Mapped[list[Grade]] = relationship(
        back_populates="enrollment",
        primaryjoin=(
            "and_(Enrollment.id == foreign(Grade.enrollment_id), "
            "Enrollment.school_id == Grade.school_id, "
            "Enrollment.class_id == Grade.class_id)"
        ),
        passive_deletes="all",
    )
