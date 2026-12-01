"""orders.execution_mode + fills.provenance

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
Create Date: 2026-12-01 15:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'd9e0f1a2b3c4'
down_revision: Union[str, Sequence[str], None] = 'c8d9e0f1a2b3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as b:
        b.add_column(sa.Column("execution_mode", sa.String(20), nullable=True))
    with op.batch_alter_table("fills") as b:
        b.add_column(sa.Column("provenance", sa.String(32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("fills") as b:
        b.drop_column("provenance")
    with op.batch_alter_table("orders") as b:
        b.drop_column("execution_mode")
