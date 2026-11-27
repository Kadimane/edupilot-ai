"""Approval requests and append-only decision/execution audit events."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from edupilot_api.models.base import Base, TimestampMixin, uuid_primary_key


class ApprovalRequest(TimestampMixin, Base):
    """A pending proposal for one school-scoped sensitive operation."""

    __tablename__ = "approval_requests"
    __table_args__ = (
        UniqueConstraint("school_id", "id", name="uq_approval_requests_school_id"),
        CheckConstraint(
            "action IN ('membership_role_grant', 'membership_role_change', "
            "'membership_deactivation', 'student_deactivation', "
            "'enrollment_status_change')",
            name="valid_action",
        ),
        CheckConstraint(
            "status IN ('pending', 'executed', 'rejected', 'expired')",
            name="valid_status",
        ),
        ForeignKeyConstraint(
            ["school_id", "requested_by_membership_id"],
            ["school_memberships.school_id", "school_memberships.id"],
            name="fk_approval_requests_requester_membership",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_approval_requests_school_status_expiry",
            "school_id",
            "status",
            "expires_at",
        ),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(ForeignKey("schools.id"), nullable=False)
    requested_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    requested_by_membership_id: Mapped[UUID] = mapped_column(nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[UUID] = mapped_column(nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    decided_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    decided_at: Mapped[datetime | None] = mapped_column()
    outcome: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class ApprovalAuditEvent(Base):
    """Append-only record of request, decision, expiration, and execution events."""

    __tablename__ = "approval_audit_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "approval_request_id"],
            ["approval_requests.school_id", "approval_requests.id"],
            name="fk_approval_audit_events_request",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["school_id", "actor_membership_id"],
            ["school_memberships.school_id", "school_memberships.id"],
            name="fk_approval_audit_events_actor_membership",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "event IN ('request_created', 'approved', 'executed', 'rejected', 'expired')",
            name="valid_event",
        ),
        CheckConstraint("actor_type IN ('user', 'system')", name="valid_actor_type"),
        UniqueConstraint(
            "approval_request_id",
            "event",
            name="uq_approval_audit_events_request_event",
        ),
        Index("ix_approval_audit_events_school_request", "school_id", "approval_request_id"),
    )

    id = uuid_primary_key()
    school_id: Mapped[UUID] = mapped_column(nullable=False)
    approval_request_id: Mapped[UUID] = mapped_column(nullable=False)
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    actor_membership_id: Mapped[UUID | None] = mapped_column()
    actor_type: Mapped[str] = mapped_column(String(10), nullable=False)
    event: Mapped[str] = mapped_column(String(20), nullable=False)
    decision: Mapped[str | None] = mapped_column(String(20))
    occurred_at: Mapped[datetime] = mapped_column(
        nullable=False,
        server_default=func.now(),
    )
    outcome: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
