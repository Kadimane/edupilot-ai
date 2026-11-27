"""School tenant model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from edupilot_api.models.base import Base, TimestampMixin, uuid_primary_key

if TYPE_CHECKING:
    from edupilot_api.models.assessment import Assessment, Grade
    from edupilot_api.models.attendance import AttendanceRecord
    from edupilot_api.models.classroom import Class
    from edupilot_api.models.enrollment import Enrollment
    from edupilot_api.models.guardian import Guardian, StudentGuardian
    from edupilot_api.models.membership import SchoolMembership
    from edupilot_api.models.student import Student


class School(TimestampMixin, Base):
    """An educational institution and tenant boundary."""

    __tablename__ = "schools"
    __table_args__ = (UniqueConstraint("slug", name="uq_schools_slug"),)

    id = uuid_primary_key()
    slug: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    memberships: Mapped[list[SchoolMembership]] = relationship(viewonly=True)
    students: Mapped[list[Student]] = relationship(viewonly=True)
    guardians: Mapped[list[Guardian]] = relationship(viewonly=True)
    student_guardians: Mapped[list[StudentGuardian]] = relationship(viewonly=True)
    classes: Mapped[list[Class]] = relationship(viewonly=True)
    enrollments: Mapped[list[Enrollment]] = relationship(viewonly=True)
    attendance_records: Mapped[list[AttendanceRecord]] = relationship(viewonly=True)
    assessments: Mapped[list[Assessment]] = relationship(viewonly=True)
    grades: Mapped[list[Grade]] = relationship(viewonly=True)
