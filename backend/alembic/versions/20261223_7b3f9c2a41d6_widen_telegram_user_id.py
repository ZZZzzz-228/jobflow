"""widen telegram_user_id

Revision ID: 7b3f9c2a41d6
Revises: 221c0f721c98
Create Date: 2026-12-23 22:10:00.000000

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '7b3f9c2a41d6'
down_revision: str | None = '221c0f721c98'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('telegram_credentials', schema=None) as batch_op:
        batch_op.alter_column(
            'telegram_user_id',
            existing_type=sa.Integer(),
            type_=sa.BigInteger(),
            existing_nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table('telegram_credentials', schema=None) as batch_op:
        batch_op.alter_column(
            'telegram_user_id',
            existing_type=sa.BigInteger(),
            type_=sa.Integer(),
            existing_nullable=True,
        )

