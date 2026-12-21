"""Add server-bound evidence coverage contracts.

Revision ID: 0009_coverage_contracts
Revises: 0008_commitment_approvals
Create Date: 2026-12-22
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "0009_coverage_contracts"
down_revision = "0008_commitment_approvals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "coverage_contracts",
        sa.Column("coverage_contract_id", sa.String(64), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("case_id", sa.String(64), nullable=False),
        sa.Column("commitment_version_id", sa.String(128), nullable=False),
        sa.Column("scope_id", sa.String(128), nullable=False),
        sa.Column("interval_start", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("interval_end", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("source_ids", sa.JSON(), nullable=False),
        sa.Column("expected_record_classes", sa.JSON(), nullable=False),
        sa.Column("complete", sa.Boolean(), nullable=False),
        sa.Column("completeness_assertion", sa.Text(), nullable=False),
        sa.Column("source_owner_attestation_id", sa.String(128), nullable=True),
        sa.Column("reviewer_approval_id", sa.String(128), nullable=False),
        sa.Column("data_watermark", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("recorded_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("review_state", sa.String(24), nullable=False),
        sa.Column("known_gaps", sa.JSON(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "case_id"], ["cases.tenant_id", "cases.case_id"],
            name="fk_coverage_contracts_tenant_case", ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "tenant_id", "case_id", "coverage_contract_id",
            name="uq_coverage_contracts_case_id",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
    )
    op.create_index(
        "ix_coverage_contracts_commitment_version",
        "coverage_contracts",
        ["tenant_id", "case_id", "commitment_version_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_coverage_contracts_commitment_version", table_name="coverage_contracts"
    )
    op.drop_table("coverage_contracts")
