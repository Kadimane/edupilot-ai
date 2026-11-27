"""Assessment and grade-attempt models."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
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


class Assessment(TimestampMixin, Base):
    """An academic assessment with a stable maximum score."""

    __tablename__ = "assessments"
    __table_args__ = (
        UniqueConstraint("school_id", "id", "class_id", name="uq_assessments_school_id_class"),
        ForeignKeyConstraint(
            ["school_id", "class_id"],
            ["classes.school_id", "classes.id"],
            name="fk_assessments_class",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "maximum_score > 0 AND maximum_score < 'Infinity'::numeric",
            name="finite_positive_maximum_score",
        ),
        Index("ix_assessments_school_class", "school_id", "class_id"),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    class_id: Mapped[UUID] = mapped_column(nullable=False)
    assessment_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    maximum_score: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    assessment_date: Mapped[date | None] = mapped_column(Date)

    school: Mapped[School] = relationship(foreign_keys=[school_id], viewonly=True)
    class_: Mapped[Class] = relationship(
        back_populates="assessments",
        primaryjoin=(
            "and_(Class.id == foreign(Assessment.class_id), "
            "Class.school_id == Assessment.school_id)"
        ),
    )
    grades: Mapped[list[Grade]] = relationship(
        back_populates="assessment",
        primaryjoin=(
            "and_(Assessment.id == foreign(Grade.assessment_id), "
            "Assessment.school_id == Grade.school_id, "
            "Assessment.class_id == Grade.class_id)"
        ),
        passive_deletes="all",
    )


class Grade(TimestampMixin, Base):
    """A preserved attempt at an assessment for one class enrollment.

    Set school_id, class_id, assessment_id, and enrollment_id explicitly.
    Relationship assignment synchronizes only its target ID, not tenant scope.
    """

    __tablename__ = "grades"
    __table_args__ = (
        UniqueConstraint(
            "school_id",
            "assessment_id",
            "enrollment_id",
            "attempt_number",
            name="uq_grades_assessment_enrollment_attempt",
        ),
        ForeignKeyConstraint(
            ["school_id", "assessment_id", "class_id"],
            ["assessments.school_id", "assessments.id", "assessments.class_id"],
            name="fk_grades_assessment",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["school_id", "enrollment_id", "class_id"],
            ["enrollments.school_id", "enrollments.id", "enrollments.class_id"],
            name="fk_grades_enrollment",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["school_id", "class_id"],
            ["classes.school_id", "classes.id"],
            name="fk_grades_class",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "score >= 0 AND score < 'Infinity'::numeric",
            name="finite_nonnegative_score",
        ),
        CheckConstraint("attempt_number > 0", name="positive_attempt_number"),
        Index("ix_grades_school_assessment", "school_id", "assessment_id"),
        Index("ix_grades_school_enrollment", "school_id", "enrollment_id"),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    assessment_id: Mapped[UUID] = mapped_column(nullable=False)
    enrollment_id: Mapped[UUID] = mapped_column(nullable=False)
    class_id: Mapped[UUID] = mapped_column(nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    attempt_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    teacher_feedback: Mapped[str | None] = mapped_column(Text)

    school: Mapped[School] = relationship(foreign_keys=[school_id], viewonly=True)
    assessment: Mapped[Assessment] = relationship(
        back_populates="grades",
        primaryjoin=(
            "and_(Assessment.id == foreign(Grade.assessment_id), "
            "Assessment.school_id == Grade.school_id, "
            "Assessment.class_id == Grade.class_id)"
        ),
    )
    enrollment: Mapped[Enrollment] = relationship(
        back_populates="grades",
        primaryjoin=(
            "and_(Enrollment.id == foreign(Grade.enrollment_id), "
            "Enrollment.school_id == Grade.school_id, "
            "Enrollment.class_id == Grade.class_id)"
        ),
    )
    class_: Mapped[Class] = relationship(
        back_populates="grades",
        primaryjoin=(
            "and_(Class.id == foreign(Grade.class_id), Class.school_id == Grade.school_id)"
        ),
    )
