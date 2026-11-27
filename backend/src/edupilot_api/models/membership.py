"""School membership and school-specific user roles."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from edupilot_api.models.base import Base, TimestampMixin, uuid_primary_key

if TYPE_CHECKING:
    from edupilot_api.models.classroom import Class
    from edupilot_api.models.school import School
    from edupilot_api.models.user import User


class SchoolMembership(TimestampMixin, Base):
    """A user's role and status within one school."""

    __tablename__ = "school_memberships"
    __table_args__ = (
        UniqueConstraint("school_id", "user_id", name="uq_school_memberships_school_user"),
        UniqueConstraint("school_id", "id", name="uq_school_memberships_school_id"),
        Index("ix_school_memberships_user_id", "user_id"),
        CheckConstraint(
            "role IN ('school_admin', 'teacher', 'staff')",
            name="valid_role",
        ),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("schools.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(30), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    school: Mapped[School] = relationship(foreign_keys=[school_id], viewonly=True)
    user: Mapped[User] = relationship(back_populates="memberships")
    classes_taught: Mapped[list[Class]] = relationship(
        back_populates="teacher_membership",
        primaryjoin=(
            "and_(SchoolMembership.id == foreign(Class.teacher_membership_id), "
            "SchoolMembership.school_id == Class.school_id)"
        ),
        passive_deletes="all",
    )
