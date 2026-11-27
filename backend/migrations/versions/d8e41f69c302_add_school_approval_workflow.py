"""add school approval workflow

Revision ID: d8e41f69c302
Revises: 9c51a7d2c410
Create Date: 2026-11-27 00:28:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d8e41f69c302"
down_revision: str | None = "9c51a7d2c410"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "approval_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_membership_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('membership_role_grant', 'membership_role_change', "
            "'membership_deactivation', "
            "'student_deactivation', 'enrollment_status_change')",
            name=op.f("ck_approval_requests_valid_action"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'executed', 'rejected', 'expired')",
            name=op.f("ck_approval_requests_valid_status"),
        ),
        sa.ForeignKeyConstraint(
            ["decided_by_user_id"],
            ["users.id"],
            name=op.f("fk_approval_requests_decided_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_user_id"],
            ["users.id"],
            name=op.f("fk_approval_requests_requested_by_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name=op.f("fk_approval_requests_school_id_schools"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "requested_by_membership_id"],
            ["school_memberships.school_id", "school_memberships.id"],
            name="fk_approval_requests_requester_membership",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_requests")),
        sa.UniqueConstraint(
            "school_id",
            "id",
            name="uq_approval_requests_school_id",
        ),
    )
    op.create_index(
        "ix_approval_requests_school_status_expiry",
        "approval_requests",
        ["school_id", "status", "expires_at"],
        unique=False,
    )

    op.create_table(
        "approval_audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("school_id", sa.Uuid(), nullable=False),
        sa.Column("approval_request_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_membership_id", sa.Uuid(), nullable=True),
        sa.Column("actor_type", sa.String(length=10), nullable=False),
        sa.Column("event", sa.String(length=20), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("outcome", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "event IN ('request_created', 'approved', 'executed', 'rejected', 'expired')",
            name=op.f("ck_approval_audit_events_valid_event"),
        ),
        sa.CheckConstraint(
            "actor_type IN ('user', 'system')",
            name=op.f("ck_approval_audit_events_valid_actor_type"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_approval_audit_events_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "actor_membership_id"],
            ["school_memberships.school_id", "school_memberships.id"],
            name="fk_approval_audit_events_actor_membership",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["school_id", "approval_request_id"],
            ["approval_requests.school_id", "approval_requests.id"],
            name="fk_approval_audit_events_request",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_audit_events")),
        sa.UniqueConstraint(
            "approval_request_id",
            "event",
            name="uq_approval_audit_events_request_event",
        ),
    )
    op.create_index(
        "ix_approval_audit_events_school_request",
        "approval_audit_events",
        ["school_id", "approval_request_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_approval_audit_events_school_request", table_name="approval_audit_events")
    op.drop_table("approval_audit_events")
    op.drop_index("ix_approval_requests_school_status_expiry", table_name="approval_requests")
    op.drop_table("approval_requests")
