"""initial_atlas_assurance_schema

Creates the core Atlas Assurance schema: users, contractors, projects, DPR
documents, baselines, milestones, compliance findings and the audit log.

This revision previously only ALTERed those tables, on the assumption that
Base.metadata.create_all() had already produced them. That made the chain
unrunnable from empty — `alembic upgrade head` failed on the first statement
with "no such table: audit_logs" — so the schema was reproducible only by
importing the application. It now creates the tables it owns, which is what
the later revisions build on.

Revision ID: 8c8190b31d5b
Revises:
Create Date: 2026-08-21 23:56:39.479407

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '8c8190b31d5b'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the core schema."""
    op.create_table('contractors',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('company_name', sa.String(length=255), nullable=False),
    sa.Column('gstin', sa.String(length=15), nullable=True),
    sa.Column('pan', sa.String(length=10), nullable=True),
    sa.Column('ncri_score', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=50), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_contractors_company_name'), 'contractors', ['company_name'], unique=True)
    op.create_index(op.f('ix_contractors_gstin'), 'contractors', ['gstin'], unique=True)
    op.create_index(op.f('ix_contractors_pan'), 'contractors', ['pan'], unique=False)
    op.create_table('users',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('hashed_password', sa.String(length=255), nullable=False),
    sa.Column('full_name', sa.String(length=255), nullable=False),
    sa.Column('role', sa.String(length=50), nullable=False),
    sa.Column('organization', sa.String(length=255), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)
    op.create_table('audit_logs',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('actor_user_id', sa.String(length=36), nullable=True),
    sa.Column('actor_email', sa.String(length=255), nullable=True),
    sa.Column('actor_role', sa.String(length=50), nullable=True),
    sa.Column('action', sa.String(length=100), nullable=False),
    sa.Column('timestamp', sa.DateTime(), nullable=False),
    sa.Column('object_type', sa.String(length=100), nullable=False),
    sa.Column('object_id', sa.String(length=100), nullable=False),
    sa.Column('previous_state', sa.JSON(), nullable=True),
    sa.Column('new_state', sa.JSON(), nullable=True),
    sa.Column('metadata_json', sa.JSON(), nullable=True),
    sa.Column('ip_address', sa.String(length=50), nullable=True),
    sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_audit_logs_action'), 'audit_logs', ['action'], unique=False)
    op.create_index(op.f('ix_audit_logs_object_id'), 'audit_logs', ['object_id'], unique=False)
    op.create_index(op.f('ix_audit_logs_object_type'), 'audit_logs', ['object_type'], unique=False)
    op.create_index(op.f('ix_audit_logs_timestamp'), 'audit_logs', ['timestamp'], unique=False)
    op.create_table('projects',
    sa.Column('id', sa.String(length=50), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('client_authority', sa.String(length=255), nullable=False),
    sa.Column('contractor_id', sa.String(length=36), nullable=True),
    sa.Column('project_type', sa.String(length=50), nullable=False),
    sa.Column('location_name', sa.String(length=255), nullable=True),
    sa.Column('latitude', sa.Float(), nullable=True),
    sa.Column('longitude', sa.Float(), nullable=True),
    sa.Column('bbox', sa.JSON(), nullable=True),
    sa.Column('sanctioned_budget_cr', sa.Float(), nullable=True),
    sa.Column('planned_start_date', sa.Date(), nullable=True),
    sa.Column('planned_end_date', sa.Date(), nullable=True),
    sa.Column('created_by_user_id', sa.String(length=36), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['contractor_id'], ['contractors.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_projects_created_at', 'projects', ['created_at'], unique=False)
    op.create_index('idx_projects_type', 'projects', ['project_type'], unique=False)
    op.create_index(op.f('ix_projects_name'), 'projects', ['name'], unique=False)
    op.create_table('dpr_documents',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=50), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('file_path', sa.String(length=512), nullable=False),
    sa.Column('file_size_bytes', sa.Integer(), nullable=False),
    sa.Column('sha256_hash', sa.String(length=64), nullable=False),
    sa.Column('document_type', sa.String(length=50), nullable=False),
    sa.Column('validation_status', sa.String(length=50), nullable=False),
    sa.Column('validation_errors', sa.JSON(), nullable=False),
    sa.Column('validation_details', sa.JSON(), nullable=False),
    sa.Column('page_count', sa.Integer(), nullable=False),
    sa.Column('uploaded_by_user_id', sa.String(length=36), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_dpr_project_status', 'dpr_documents', ['project_id', 'validation_status'], unique=False)
    op.create_index('idx_dpr_sha256', 'dpr_documents', ['sha256_hash'], unique=False)
    op.create_index(op.f('ix_dpr_documents_project_id'), 'dpr_documents', ['project_id'], unique=False)
    op.create_index(op.f('ix_dpr_documents_sha256_hash'), 'dpr_documents', ['sha256_hash'], unique=False)
    op.create_table('compliance_findings',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=50), nullable=False),
    sa.Column('dpr_document_id', sa.String(length=36), nullable=False),
    sa.Column('rule_id', sa.String(length=100), nullable=False),
    sa.Column('category', sa.String(length=100), nullable=False),
    sa.Column('severity', sa.String(length=50), nullable=False),
    sa.Column('status', sa.String(length=50), nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('evidence_text', sa.Text(), nullable=True),
    sa.Column('page_number', sa.Integer(), nullable=True),
    sa.Column('confidence', sa.Float(), nullable=False),
    sa.Column('source_document', sa.String(length=255), nullable=True),
    sa.Column('clause_ref', sa.String(length=255), nullable=True),
    sa.Column('remedy_hint', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['dpr_document_id'], ['dpr_documents.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_compliance_dpr_rule', 'compliance_findings', ['dpr_document_id', 'rule_id'], unique=False)
    op.create_index('idx_compliance_status', 'compliance_findings', ['status'], unique=False)
    op.create_index(op.f('ix_compliance_findings_dpr_document_id'), 'compliance_findings', ['dpr_document_id'], unique=False)
    op.create_index(op.f('ix_compliance_findings_project_id'), 'compliance_findings', ['project_id'], unique=False)
    op.create_index(op.f('ix_compliance_findings_rule_id'), 'compliance_findings', ['rule_id'], unique=False)
    op.create_table('project_baselines',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=50), nullable=False),
    sa.Column('dpr_document_id', sa.String(length=36), nullable=False),
    sa.Column('version_number', sa.Integer(), nullable=False),
    sa.Column('is_approved', sa.Boolean(), nullable=False),
    sa.Column('approved_by_user_id', sa.String(length=36), nullable=True),
    sa.Column('approved_at', sa.DateTime(), nullable=True),
    sa.Column('approval_notes', sa.Text(), nullable=True),
    sa.Column('project_name', sa.String(length=255), nullable=True),
    sa.Column('authority', sa.String(length=255), nullable=True),
    sa.Column('contractor_name', sa.String(length=255), nullable=True),
    sa.Column('sanctioned_budget_cr', sa.Float(), nullable=True),
    sa.Column('duration_months', sa.Float(), nullable=True),
    sa.Column('start_date', sa.Date(), nullable=True),
    sa.Column('end_date', sa.Date(), nullable=True),
    sa.Column('scope_summary', sa.Text(), nullable=True),
    sa.Column('technical_specifications', sa.JSON(), nullable=False),
    sa.Column('boq_items', sa.JSON(), nullable=False),
    sa.Column('boq_completeness', sa.String(length=50), nullable=True),
    sa.Column('extracted_facts', sa.JSON(), nullable=False),
    sa.Column('provenance', sa.JSON(), nullable=False),
    sa.Column('deterministic_checks', sa.JSON(), nullable=False),
    sa.Column('compliance_accounting', sa.JSON(), nullable=False),
    sa.Column('document_classification', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['approved_by_user_id'], ['users.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['dpr_document_id'], ['dpr_documents.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('project_id', 'version_number', name='uq_project_baseline_version')
    )
    op.create_index('idx_baseline_project_approved', 'project_baselines', ['project_id', 'is_approved'], unique=False)
    op.create_index(op.f('ix_project_baselines_dpr_document_id'), 'project_baselines', ['dpr_document_id'], unique=False)
    op.create_index(op.f('ix_project_baselines_project_id'), 'project_baselines', ['project_id'], unique=False)
    op.create_table('milestones',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('project_id', sa.String(length=50), nullable=False),
    sa.Column('baseline_id', sa.String(length=36), nullable=False),
    sa.Column('sequence_order', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('target_date', sa.Date(), nullable=True),
    sa.Column('physical_weightage_pct', sa.Float(), nullable=True),
    sa.Column('financial_value_cr', sa.Float(), nullable=True),
    sa.Column('source_page', sa.Integer(), nullable=True),
    sa.Column('evidence_snippet', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=50), nullable=False),
    sa.ForeignKeyConstraint(['baseline_id'], ['project_baselines.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_milestone_baseline_seq', 'milestones', ['baseline_id', 'sequence_order'], unique=False)
    op.create_index(op.f('ix_milestones_baseline_id'), 'milestones', ['baseline_id'], unique=False)
    op.create_index(op.f('ix_milestones_project_id'), 'milestones', ['project_id'], unique=False)
    # ### end Alembic commands ###


def downgrade() -> None:
    """Drop the core schema, children first."""
    op.drop_table('milestones')
    op.drop_table('project_baselines')
    op.drop_table('compliance_findings')
    op.drop_table('dpr_documents')
    op.drop_table('projects')
    op.drop_table('audit_logs')
    op.drop_table('users')
    op.drop_table('contractors')
