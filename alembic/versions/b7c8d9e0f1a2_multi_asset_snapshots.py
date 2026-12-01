"""multi-asset: asset class / quote currency / settlement snapshots

Revision ID: b7c8d9e0f1a2
Revises: a1b2c3d4e5f6
Create Date: 2026-12-01 12:00:00.000000

Change `multi-asset-trading`. The facts are snapshotted on the row, not joined
live: a later reference reclassification must not rewrite what an old order,
fill or lot meant. Columns stay nullable because rows that predate this change
have no honest value to report — the backfill below records the pre-existing
SIM universe (US-equity-shaped, USD, T+1), which is what those rows actually
were traded as.

`accounts.asset_classes` is left NULL for existing accounts: NULL means "all
supported classes", so a migration cannot lock an existing user out.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'b7c8d9e0f1a2'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.add_column(sa.Column("asset_classes", sa.JSON(), nullable=True))

    for table in ("orders", "fills", "positions"):
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(sa.Column("asset_class", sa.String(20), nullable=True))
            batch_op.add_column(sa.Column("quote_currency", sa.String(8), nullable=True))
            batch_op.add_column(sa.Column("settlement_rule", sa.String(8), nullable=True))

    with op.batch_alter_table("position_lots") as batch_op:
        batch_op.add_column(sa.Column("settlement_rule", sa.String(8), nullable=True))

    # Pre-existing rows were the SIM universe: US-equity-shaped, USD, T+1.
    for table in ("orders", "fills", "positions"):
        op.execute(
            sa.text(
                f"UPDATE {table} SET asset_class='us_equity', "
                "quote_currency='USD', settlement_rule='T+1' "
                "WHERE asset_class IS NULL"
            )
        )
    op.execute(
        sa.text(
            "UPDATE position_lots SET settlement_rule='T+1' "
            "WHERE settlement_rule IS NULL"
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("position_lots") as batch_op:
        batch_op.drop_column("settlement_rule")
    for table in ("orders", "fills", "positions"):
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_column("settlement_rule")
            batch_op.drop_column("quote_currency")
            batch_op.drop_column("asset_class")
    with op.batch_alter_table("accounts") as batch_op:
        batch_op.drop_column("asset_classes")
