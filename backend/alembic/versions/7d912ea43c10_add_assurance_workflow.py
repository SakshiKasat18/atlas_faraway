"""add_assurance_workflow

Revision ID: 7d912ea43c10
Revises: 2f31c8b7a901
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7d912ea43c10"
down_revision: Union[str, Sequence[str], None] = "2f31c8b7a901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assurance_cycles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(50), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("baseline_id", sa.String(36), sa.ForeignKey("project_baselines.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("baseline_progress_pct", sa.Float(), nullable=False),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("created_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("closed_at", sa.DateTime()),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.UniqueConstraint("project_id", "sequence_number", name="uq_assurance_cycle_project_sequence"),
    )
    op.create_index("idx_assurance_cycle_project_status", "assurance_cycles", ["project_id", "status"])
    op.create_index("ix_assurance_cycles_baseline_id", "assurance_cycles", ["baseline_id"])
    op.create_index("ix_assurance_cycles_project_id", "assurance_cycles", ["project_id"])
    op.create_index("ix_assurance_cycles_status", "assurance_cycles", ["status"])

    op.create_table(
        "progress_claims",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(50), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cycle_id", sa.String(36), sa.ForeignKey("assurance_cycles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("milestone_id", sa.String(36), sa.ForeignKey("milestones.id", ondelete="SET NULL")),
        sa.Column("claimed_progress_pct", sa.Float(), nullable=False),
        sa.Column("completed_milestone_ids", sa.JSON(), nullable=False),
        sa.Column("issues", sa.Text()),
        sa.Column("delays", sa.Text()),
        sa.Column("supporting_information", sa.Text()),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("submitted_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("submitted_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("cycle_id", name="uq_progress_claim_cycle"),
    )
    op.create_index("ix_progress_claims_cycle_id", "progress_claims", ["cycle_id"])
    op.create_index("ix_progress_claims_project_id", "progress_claims", ["project_id"])

    op.create_table(
        "evidence_artifacts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(50), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cycle_id", sa.String(36), sa.ForeignKey("assurance_cycles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("claim_id", sa.String(36), sa.ForeignKey("progress_claims.id", ondelete="SET NULL")),
        sa.Column("evidence_type", sa.String(50), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("observed_progress_pct", sa.Float()),
        sa.Column("storage_key", sa.String(512)),
        sa.Column("file_name", sa.String(255)),
        sa.Column("media_type", sa.String(100)),
        sa.Column("sha256_hash", sa.String(64)),
        sa.Column("actor_type", sa.String(50), nullable=False),
        sa.Column("submitted_by_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("captured_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("idx_evidence_cycle_type", "evidence_artifacts", ["cycle_id", "evidence_type"])
    op.create_index("ix_evidence_artifacts_claim_id", "evidence_artifacts", ["claim_id"])
    op.create_index("ix_evidence_artifacts_cycle_id", "evidence_artifacts", ["cycle_id"])
    op.create_index("ix_evidence_artifacts_project_id", "evidence_artifacts", ["project_id"])

    op.create_table(
        "verification_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(50), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cycle_id", sa.String(36), sa.ForeignKey("assurance_cycles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("claim_id", sa.String(36), sa.ForeignKey("progress_claims.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("claimed_progress_pct", sa.Float(), nullable=False),
        sa.Column("observed_progress_pct", sa.Float()),
        sa.Column("variance_pct", sa.Float()),
        sa.Column("threshold_pct", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("method", sa.String(100), nullable=False),
        sa.Column("method_version", sa.String(50), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_verification_results_cycle_id", "verification_results", ["cycle_id"])
    op.create_index("ix_verification_results_project_id", "verification_results", ["project_id"])
    op.create_index("ix_verification_results_status", "verification_results", ["status"])

    op.create_table(
        "assurance_findings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(50), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cycle_id", sa.String(36), sa.ForeignKey("assurance_cycles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("verification_id", sa.String(36), sa.ForeignKey("verification_results.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("finding_type", sa.String(100), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(50), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_assurance_findings_cycle_id", "assurance_findings", ["cycle_id"])
    op.create_index("ix_assurance_findings_project_id", "assurance_findings", ["project_id"])
    op.create_index("ix_assurance_findings_status", "assurance_findings", ["status"])

    op.create_table(
        "governance_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(50), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cycle_id", sa.String(36), sa.ForeignKey("assurance_cycles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(36), sa.ForeignKey("assurance_findings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("decision", sa.String(50), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("previous_finding_status", sa.String(50), nullable=False),
        sa.Column("new_finding_status", sa.String(50), nullable=False),
        sa.Column("actor_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_governance_decisions_cycle_id", "governance_decisions", ["cycle_id"])
    op.create_index("ix_governance_decisions_finding_id", "governance_decisions", ["finding_id"])
    op.create_index("ix_governance_decisions_project_id", "governance_decisions", ["project_id"])


def downgrade() -> None:
    op.drop_table("governance_decisions")
    op.drop_table("assurance_findings")
    op.drop_table("verification_results")
    op.drop_table("evidence_artifacts")
    op.drop_table("progress_claims")
    op.drop_table("assurance_cycles")
