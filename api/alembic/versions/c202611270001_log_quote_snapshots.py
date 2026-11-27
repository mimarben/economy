"""Link market quote history points to the investment log that captured them.

Revision ID: c202611270001
Revises: c202611260001
Create Date: 2026-11-27

When a contribution/valuation log is created, the service snapshots the quote
of the parent instrument (if it has an ISIN) and of every composition child
into ``market_quote_history``. The nullable ``investment_log_id`` makes those
points traceable and lets the log lifecycle (update/delete) keep them in sync.
Provider backfills (Yahoo/Eulerpool) leave it NULL.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c202611270001'
down_revision: Union[str, Sequence[str], None] = 'c202611260001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column['name'] for column in inspector.get_columns('market_quote_history')}
    if 'investment_log_id' not in columns:
        op.add_column(
            'market_quote_history',
            sa.Column('investment_log_id', sa.Integer(), nullable=True),
        )
        op.create_foreign_key(
            'fk_market_quote_history_investment_log',
            'market_quote_history',
            'investments_logs',
            ['investment_log_id'],
            ['id'],
            ondelete='CASCADE',
        )
        op.create_index(
            'ix_market_quote_history_investment_log',
            'market_quote_history',
            ['investment_log_id'],
        )


def downgrade() -> None:
    op.drop_index(
        'ix_market_quote_history_investment_log',
        table_name='market_quote_history',
    )
    op.drop_constraint(
        'fk_market_quote_history_investment_log',
        'market_quote_history',
        type_='foreignkey',
    )
    op.drop_column('market_quote_history', 'investment_log_id')
