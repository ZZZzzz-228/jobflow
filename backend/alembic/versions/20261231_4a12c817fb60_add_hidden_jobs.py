"""Store job visibility for each viewer.

Revision ID: 4a12c817fb60
Revises: c3f8a1d2e4b7
"""
import sqlalchemy as sa

from alembic import op

revision = "4a12c817fb60"
down_revision = "c3f8a1d2e4b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hidden_jobs",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("hidden_jobs")
