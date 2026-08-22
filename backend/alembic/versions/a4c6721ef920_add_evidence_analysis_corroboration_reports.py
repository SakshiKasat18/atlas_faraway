"""add evidence analysis, corroboration and canonical reports

Revision ID: a4c6721ef920
Revises: 7d912ea43c10
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a4c6721ef920"
down_revision: Union[str, Sequence[str], None] = "7d912ea43c10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("evidence_artifacts", sa.Column("source", sa.String(50), nullable=True))
    op.add_column("evidence_artifacts", sa.Column("location", sa.JSON(), nullable=True))
    op.add_column("evidence_artifacts", sa.Column("observation", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("evidence_artifacts", sa.Column("confidence", sa.Float(), nullable=True))
    op.add_column("evidence_artifacts", sa.Column("integrity_status", sa.String(50), nullable=False, server_default="NOT_ASSESSED"))
    op.add_column("evidence_artifacts", sa.Column("provenance", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("evidence_artifacts", sa.Column("analysis_status", sa.String(50), nullable=False, server_default="PENDING"))
    op.add_column("evidence_artifacts", sa.Column("analysis_error", sa.Text(), nullable=True))
    op.create_table(
        "corroboration_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(50), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cycle_id", sa.String(36), sa.ForeignKey("assurance_cycles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("verification_id", sa.String(36), sa.ForeignKey("verification_results.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("source_evidence_ids", sa.JSON(), nullable=False),
        sa.Column("source_types", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_corroboration_results_project_id", "corroboration_results", ["project_id"])
    op.create_index("ix_corroboration_results_cycle_id", "corroboration_results", ["cycle_id"])
    op.create_index("ix_corroboration_results_status", "corroboration_results", ["status"])
    op.create_table(
        "assurance_reports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(50), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cycle_id", sa.String(36), sa.ForeignKey("assurance_cycles.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("report_data", sa.JSON(), nullable=False),
        sa.Column("generated_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("generated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_assurance_reports_project_id", "assurance_reports", ["project_id"])
    op.create_index("ix_assurance_reports_cycle_id", "assurance_reports", ["cycle_id"])


def downgrade() -> None:
    op.drop_table("assurance_reports")
    op.drop_table("corroboration_results")
    for column in ("analysis_error", "analysis_status", "provenance", "integrity_status", "confidence", "observation", "location", "source"):
        op.drop_column("evidence_artifacts", column)
