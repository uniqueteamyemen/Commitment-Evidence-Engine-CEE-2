"""Add server-bound commitment approval records.

Revision ID: 0008_commitment_approvals
Revises: 0007_identity_activity
Create Date: 2026-12-22
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "0008_commitment_approvals"
down_revision = "0007_identity_activity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "commitment_approvals",
        sa.Column("approval_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("case_id", sa.String(64), nullable=False),
        sa.Column("commitment_id", sa.String(128), nullable=False),
        sa.Column("version_id", sa.String(128), nullable=False),
        sa.Column("reviewer_id", sa.String(128), nullable=False),
        sa.Column("approved_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("commitment_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "case_id"], ["cases.tenant_id", "cases.case_id"],
            name="fk_commitment_approvals_tenant_case", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "tenant_id", "case_id", "commitment_id", "version_id",
            name="uq_commitment_approvals_commitment_version",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_commitment_approvals_case_created",
        "commitment_approvals",
        ["tenant_id", "case_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_commitment_approvals_case_created", table_name="commitment_approvals"
    )
    op.drop_table("commitment_approvals")
