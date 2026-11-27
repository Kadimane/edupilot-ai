"""Platform user model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Index, String, column, func, text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from edupilot_api.models.base import Base, TimestampMixin, uuid_primary_key

if TYPE_CHECKING:
    from edupilot_api.models.membership import SchoolMembership


class User(TimestampMixin, Base):
    """Authenticated platform identity without password material."""

    __tablename__ = "users"
    __table_args__ = (
        Index("uq_users_email_lower", func.lower(column("email")), unique=True),
        Index(
            "uq_users_oidc_identity",
            "oidc_issuer",
            "oidc_subject",
            unique=True,
            postgresql_where=text("oidc_issuer IS NOT NULL AND oidc_subject IS NOT NULL"),
        ),
    )

    id = uuid_primary_key()
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    oidc_issuer: Mapped[str | None] = mapped_column(String(500))
    oidc_subject: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    memberships: Mapped[list[SchoolMembership]] = relationship(
        back_populates="user", passive_deletes="all"
    )
