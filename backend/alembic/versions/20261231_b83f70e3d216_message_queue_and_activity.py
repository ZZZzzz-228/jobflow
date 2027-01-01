"""Persist parser retries, Telegram scan progress and personal job activity."""

import sqlalchemy as sa

from alembic import op

revision = "b83f70e3d216"
down_revision = "4a12c817fb60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("messages", sa.Column("retry_at", sa.DateTime(timezone=True)))
    op.create_index("ix_messages_pending", "messages", ["is_processed", "attempts", "retry_at"])
    # Older versions flagged failures as processed. Give them another chance.
    op.execute("UPDATE messages SET is_processed = false, processed_at = NULL "
               "WHERE error IS NOT NULL AND is_processed = true AND is_matched = false")
    op.add_column("sources", sa.Column("last_scanned_id", sa.BigInteger()))
    op.execute("UPDATE sources SET last_scanned_id = last_message_id WHERE history_loaded = true")
    op.create_table(
        "job_activity",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("opened_at", sa.DateTime(timezone=True)),
        sa.Column("applied_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("job_activity")
    op.drop_column("sources", "last_scanned_id")
    op.drop_index("ix_messages_pending", table_name="messages")
    op.drop_column("messages", "retry_at")
    op.drop_column("messages", "attempts")
