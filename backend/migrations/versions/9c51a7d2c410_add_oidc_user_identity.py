"""add OIDC user identity mapping

Revision ID: 9c51a7d2c410
Revises: 002db223a640
Create Date: 2026-11-25 23:34:45
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9c51a7d2c410"
down_revision: str | None = "002db223a640"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("oidc_issuer", sa.String(length=500), nullable=True))
    op.add_column("users", sa.Column("oidc_subject", sa.String(length=255), nullable=True))
    op.create_index(
        "uq_users_oidc_identity",
        "users",
        ["oidc_issuer", "oidc_subject"],
        unique=True,
        postgresql_where=sa.text("oidc_issuer IS NOT NULL AND oidc_subject IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_users_oidc_identity", table_name="users")
    op.drop_column("users", "oidc_subject")
    op.drop_column("users", "oidc_issuer")
