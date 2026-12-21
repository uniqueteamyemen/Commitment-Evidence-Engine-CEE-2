"""Add session identity tables and the unified activity log.

Revision ID: 0007_identity_activity
Revises: 0006_deterministic_matching
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "0007_identity_activity"
down_revision = "0006_deterministic_matching"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("user_id", sa.String(64), primary_key=True),
        sa.Column("username", sa.String(128), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("password_hash", sa.String(512), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.UniqueConstraint("username", name="uq_users_username"),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )

    op.create_table(
        "memberships",
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("role", sa.String(24), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "tenant_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.tenant_id"],
            name="fk_memberships_tenant", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.user_id"],
            name="fk_memberships_user", ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'member', 'viewer')",
            name="ck_memberships_role",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index("ix_memberships_user", "memberships", ["user_id"])

    op.create_table(
        "auth_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("expires_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("revoked_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.tenant_id"],
            name="fk_auth_sessions_tenant", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.user_id"],
            name="fk_auth_sessions_user", ondelete="RESTRICT",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_auth_sessions_tenant_user", "auth_sessions", ["tenant_id", "user_id"]
    )

    op.create_table(
        "activity_events",
        sa.Column("activity_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("case_id", sa.String(64), nullable=True),
        sa.Column("actor_id", sa.String(128), nullable=False),
        sa.Column("occurred_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("operation", sa.String(255), nullable=False),
        sa.Column("target_type", sa.String(64), nullable=False),
        sa.Column("target_id", sa.String(160), nullable=False),
        sa.Column("reference", sa.String(160), nullable=False),
        sa.Column("method", sa.String(12), nullable=True),
        sa.Column("route", sa.String(512), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=True),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_activity_events_tenant_occurred",
        "activity_events",
        ["tenant_id", "occurred_at"],
    )
    op.create_index(
        "ix_activity_events_tenant_case_occurred",
        "activity_events",
        ["tenant_id", "case_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_activity_events_tenant_case_occurred", table_name="activity_events"
    )
    op.drop_index(
        "ix_activity_events_tenant_occurred", table_name="activity_events"
    )
    op.drop_table("activity_events")
    op.drop_index("ix_auth_sessions_tenant_user", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index("ix_memberships_user", table_name="memberships")
    op.drop_table("memberships")
    op.drop_table("users")
