"""School-scoped guardian and student-guardian association models."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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
    from edupilot_api.models.school import School
    from edupilot_api.models.student import Student


class Guardian(TimestampMixin, Base):
    """Minimal guardian details scoped to a single school."""

    __tablename__ = "guardians"
    __table_args__ = (UniqueConstraint("school_id", "id", name="uq_guardians_school_id"),)

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(320))
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    school: Mapped[School] = relationship(foreign_keys=[school_id], viewonly=True)
    student_links: Mapped[list[StudentGuardian]] = relationship(
        back_populates="guardian",
        primaryjoin=(
            "and_(Guardian.id == foreign(StudentGuardian.guardian_id), "
            "Guardian.school_id == StudentGuardian.school_id)"
        ),
        passive_deletes="all",
    )


class StudentGuardian(TimestampMixin, Base):
    """School-scoped association between a student and a guardian."""

    __tablename__ = "student_guardians"
    __table_args__ = (
        UniqueConstraint(
            "school_id", "student_id", "guardian_id", name="uq_student_guardians_pair"
        ),
        ForeignKeyConstraint(
            ["school_id", "student_id"],
            ["students.school_id", "students.id"],
            name="fk_student_guardians_student",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["school_id", "guardian_id"],
            ["guardians.school_id", "guardians.id"],
            name="fk_student_guardians_guardian",
            ondelete="RESTRICT",
        ),
        Index("ix_student_guardians_school_guardian", "school_id", "guardian_id"),
        CheckConstraint(
            "relationship_type IN "
            "('parent', 'grandparent', 'sibling', 'foster_parent', 'legal_guardian', 'other')",
            name="valid_relationship_type",
        ),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[UUID] = mapped_column(nullable=False)
    guardian_id: Mapped[UUID] = mapped_column(nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(30), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    school: Mapped[School] = relationship(foreign_keys=[school_id], viewonly=True)
    student: Mapped[Student] = relationship(
        back_populates="guardian_links",
        primaryjoin=(
            "and_(Student.id == foreign(StudentGuardian.student_id), "
            "Student.school_id == StudentGuardian.school_id)"
        ),
    )
    guardian: Mapped[Guardian] = relationship(
        back_populates="student_links",
        primaryjoin=(
            "and_(Guardian.id == foreign(StudentGuardian.guardian_id), "
            "Guardian.school_id == StudentGuardian.school_id)"
        ),
    )
