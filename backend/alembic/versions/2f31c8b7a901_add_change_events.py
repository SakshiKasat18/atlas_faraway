"""add_change_events

Revision ID: 2f31c8b7a901
Revises: 8c8190b31d5b
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "2f31c8b7a901"
down_revision: Union[str, Sequence[str], None] = "8c8190b31d5b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "change_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=50), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("entity_type", sa.String(length=100), nullable=True),
        sa.Column("entity_id", sa.String(length=100), nullable=True),
        sa.Column("reference_type", sa.String(length=100), nullable=True),
        sa.Column("reference_id", sa.String(length=255), nullable=True),
        sa.Column("previous_state", sa.JSON(), nullable=True),
        sa.Column("new_state", sa.JSON(), nullable=True),
        sa.Column("actor_user_id", sa.String(length=36), nullable=True),
        sa.Column("actor_name", sa.String(length=255), nullable=False),
        sa.Column("actor_role", sa.String(length=50), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_change_events_project_id", "change_events", ["project_id"], unique=False)
    op.create_index("ix_change_events_event_type", "change_events", ["event_type"], unique=False)
    op.create_index("ix_change_events_timestamp", "change_events", ["timestamp"], unique=False)
    op.create_index("idx_change_event_project_time", "change_events", ["project_id", "timestamp"], unique=False)
    op.create_index("idx_change_event_entity", "change_events", ["entity_type", "entity_id"], unique=False)


def downgrade() -> None:
    op.drop_index("idx_change_event_entity", table_name="change_events")
    op.drop_index("idx_change_event_project_time", table_name="change_events")
    op.drop_index("ix_change_events_timestamp", table_name="change_events")
    op.drop_index("ix_change_events_event_type", table_name="change_events")
    op.drop_index("ix_change_events_project_id", table_name="change_events")
    op.drop_table("change_events")
