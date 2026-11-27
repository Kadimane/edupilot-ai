"""School class or learning-group model."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from edupilot_api.models.base import Base, TimestampMixin, uuid_primary_key

if TYPE_CHECKING:
    from edupilot_api.models.assessment import Assessment, Grade
    from edupilot_api.models.attendance import AttendanceRecord
    from edupilot_api.models.enrollment import Enrollment
    from edupilot_api.models.membership import SchoolMembership
    from edupilot_api.models.school import School


class Class(TimestampMixin, Base):
    """A learning group belonging to exactly one school."""

    __tablename__ = "classes"
    __table_args__ = (
        UniqueConstraint("school_id", "id", name="uq_classes_school_id"),
        UniqueConstraint("school_id", "class_identifier", name="uq_classes_school_identifier"),
        ForeignKeyConstraint(
            ["school_id", "teacher_membership_id"],
            ["school_memberships.school_id", "school_memberships.id"],
            name="fk_classes_teacher_membership",
            ondelete="RESTRICT",
        ),
        Index("ix_classes_school_teacher", "school_id", "teacher_membership_id"),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    class_identifier: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    teacher_membership_id: Mapped[UUID | None] = mapped_column()
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    school: Mapped[School] = relationship(foreign_keys=[school_id], viewonly=True)
    teacher_membership: Mapped[SchoolMembership | None] = relationship(
        back_populates="classes_taught",
        primaryjoin=(
            "and_(SchoolMembership.id == foreign(Class.teacher_membership_id), "
            "SchoolMembership.school_id == Class.school_id)"
        ),
    )
    enrollments: Mapped[list[Enrollment]] = relationship(
        back_populates="class_",
        primaryjoin=(
            "and_(Class.id == foreign(Enrollment.class_id), "
            "Class.school_id == Enrollment.school_id)"
        ),
        passive_deletes="all",
    )
    assessments: Mapped[list[Assessment]] = relationship(
        back_populates="class_",
        primaryjoin=(
            "and_(Class.id == foreign(Assessment.class_id), "
            "Class.school_id == Assessment.school_id)"
        ),
        passive_deletes="all",
    )
    attendance_records: Mapped[list[AttendanceRecord]] = relationship(
        back_populates="class_",
        primaryjoin=(
            "and_(Class.id == foreign(AttendanceRecord.class_id), "
            "Class.school_id == AttendanceRecord.school_id)"
        ),
        passive_deletes="all",
    )
    grades: Mapped[list[Grade]] = relationship(
        back_populates="class_",
        primaryjoin=(
            "and_(Class.id == foreign(Grade.class_id), Class.school_id == Grade.school_id)"
        ),
        passive_deletes="all",
    )
