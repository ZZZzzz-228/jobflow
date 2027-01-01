"""Email confirmation and OpenID Connect identities."""

import sqlalchemy as sa

from alembic import op

revision = "5c41bcaa8302"
down_revision = "b83f70e3d216"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.alter_column("email", existing_type=sa.String(320), nullable=True)
        batch.alter_column("password_hash", existing_type=sa.String(255), nullable=True)
        batch.add_column(sa.Column("provider", sa.String(16)))
        batch.add_column(sa.Column("provider_subject", sa.String(255)))
        batch.create_index("uq_users_provider_subject", ["provider", "provider_subject"], unique=True)
    op.create_table(
        "email_registrations",
        sa.Column("email", sa.String(320), primary_key=True),
        sa.Column("challenge_id", sa.String(64), unique=True, nullable=False),
        sa.Column("username", sa.String(80), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("code_digest", sa.String(64), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM users WHERE provider IS NOT NULL")):
        raise RuntimeError("Migrate external accounts before removing provider identities")
    op.drop_table("email_registrations")
    with op.batch_alter_table("users") as batch:
        batch.drop_index("uq_users_provider_subject")
        batch.drop_column("provider_subject")
        batch.drop_column("provider")
        batch.alter_column("email", existing_type=sa.String(320), nullable=False)
        batch.alter_column("password_hash", existing_type=sa.String(255), nullable=False)
