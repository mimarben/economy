"""Widen numeric precision for crypto positions and quotes.

Revision ID: c202611280001
Revises: c202611270001
Create Date: 2026-11-28

Crypto quantities and prices (0.3032906 BTC at €94 500, or SHIB at
0.000016) need up to 8 decimal places.  Columns widened:

- ``investments.amount``              Numeric(12,2)  →  Numeric(18,8)
- ``investments_logs.quantity``        Numeric(12,6)  →  Numeric(18,8)
- ``investments_logs.price_per_unit``  Numeric(12,2)  →  Numeric(18,8)
- ``market_quotes.last_price``         Numeric(18,6)  →  Numeric(18,8)
- ``market_quotes.previous_close``     Numeric(18,6)  →  Numeric(18,8)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c202611280001'
down_revision: Union[str, Sequence[str], None] = 'c202611270001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _needs_widen(table: str, column: str, new_scale: int) -> bool:
    """Return True when *column* has fewer decimal places than *new_scale*."""
    bind = op.get_bind()
    col_info = next(
        (c for c in sa.inspect(bind).get_columns(table) if c['name'] == column),
        None,
    )
    if col_info is None:
        return False
    type_obj = col_info['type']
    # Numeric types expose scale via getattr; fall back to 0.
    current_scale = getattr(type_obj, 'scale', None)
    return current_scale is not None and current_scale < new_scale


def upgrade() -> None:
    if _needs_widen('investments', 'amount', 8):
        with op.batch_alter_table('investments') as batch_op:
            batch_op.alter_column(
                'amount',
                type_=sa.Numeric(18, 8),
                existing_type=sa.Numeric(12, 2),
                nullable=False,
            )
    if _needs_widen('investments_logs', 'quantity', 8):
        with op.batch_alter_table('investments_logs') as batch_op:
            batch_op.alter_column(
                'quantity',
                type_=sa.Numeric(18, 8),
                existing_type=sa.Numeric(12, 6),
                nullable=True,
            )
    if _needs_widen('investments_logs', 'price_per_unit', 8):
        with op.batch_alter_table('investments_logs') as batch_op:
            batch_op.alter_column(
                'price_per_unit',
                type_=sa.Numeric(18, 8),
                existing_type=sa.Numeric(12, 2),
                nullable=True,
            )
    if _needs_widen('market_quotes', 'last_price', 8):
        with op.batch_alter_table('market_quotes') as batch_op:
            batch_op.alter_column(
                'last_price',
                type_=sa.Numeric(18, 8),
                existing_type=sa.Numeric(18, 6),
                nullable=True,
            )
    if _needs_widen('market_quotes', 'previous_close', 8):
        with op.batch_alter_table('market_quotes') as batch_op:
            batch_op.alter_column(
                'previous_close',
                type_=sa.Numeric(18, 8),
                existing_type=sa.Numeric(18, 6),
                nullable=True,
            )


def downgrade() -> None:
    # Revert to the original precision (lossy for data with > 6 decimal digits).
    with op.batch_alter_table('investments') as batch_op:
        batch_op.alter_column(
            'amount',
            type_=sa.Numeric(12, 2),
            existing_type=sa.Numeric(18, 8),
            nullable=False,
        )
    with op.batch_alter_table('investments_logs') as batch_op:
        batch_op.alter_column(
            'quantity',
            type_=sa.Numeric(12, 6),
            existing_type=sa.Numeric(18, 8),
            nullable=True,
        )
        batch_op.alter_column(
            'price_per_unit',
            type_=sa.Numeric(12, 2),
            existing_type=sa.Numeric(18, 8),
            nullable=True,
        )
    with op.batch_alter_table('market_quotes') as batch_op:
        batch_op.alter_column(
            'last_price',
            type_=sa.Numeric(18, 6),
            existing_type=sa.Numeric(18, 8),
            nullable=True,
        )
        batch_op.alter_column(
            'previous_close',
            type_=sa.Numeric(18, 6),
            existing_type=sa.Numeric(18, 8),
            nullable=True,
        )