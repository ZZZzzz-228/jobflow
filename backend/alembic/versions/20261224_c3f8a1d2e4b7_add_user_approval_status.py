"""add user approval status

Revision ID: c3f8a1d2e4b7
Revises: 7b3f9c2a41d6
Create Date: 2026-12-24 00:10:00.000000

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = 'c3f8a1d2e4b7'
down_revision: str | None = '7b3f9c2a41d6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('approval_status', sa.String(length=20), nullable=False, server_default='approved')
        )


def downgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('approval_status')
