"""Positions and movements: clean ledger, compositions on the instrument.

Revision ID: c202611280002
Revises: c202611280001
Create Date: 2026-11-28

Highlights
----------
1. ``instruments`` gains ``ticker``, ``exchange`` (MIC code) and
   ``quote_currency``: the listing the user's broker shows. The ISIN alone
   does not tell the provider which listing (and currency) to quote.
2. ``investment_compositions`` is anchored to the instrument:
   ``parent_investment_id`` becomes ``instrument_id``. It STOPS if a parent
   position has no instrument.
3. ``investments.amount`` and ``investments.isin`` are dropped: a position
   holds no money by itself, everything comes from its movements.

DESTRUCTIVE AND OPT-IN
----------------------
Every position and movement is deleted (the catalog is kept: instruments,
categories and compositions). The positions registered so far mixed two
models (an opening amount plus logs) and cannot be recomputed reliably.

    ECONOMY_RESET_POSITIONS=1 alembic upgrade head

Without that environment variable the migration stops before changing
anything. Backup the database first (pg_dump).
"""
import os
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c202611280002'
down_revision: Union[str, Sequence[str], None] = 'c202611280001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RESET_FLAG = 'ECONOMY_RESET_POSITIONS'


def _columns(table: str) -> set:
    return {column['name'] for column in sa.inspect(op.get_bind()).get_columns(table)}


def _drop_fk(table: str, column: str) -> None:
    """Drop every FK that involves ``column``."""
    inspector = sa.inspect(op.get_bind())
    for constraint in inspector.get_foreign_keys(table):
        name = constraint.get('name')
        if name and column in constraint['constrained_columns']:
            op.drop_constraint(name, table, type_='foreignkey')


def _drop_unique(table: str, column: str) -> None:
    """Drop every unique constraint that involves ``column``."""
    inspector = sa.inspect(op.get_bind())
    for constraint in inspector.get_indexes(table):
        name = constraint.get('name')
        if name and constraint.get('unique') and column in constraint['column_names']:
            op.drop_constraint(name, table, type_='unique')


def upgrade() -> None:
    if os.environ.get(RESET_FLAG) != '1':
        raise RuntimeError(
            'This migration deletes every position and movement. '
            f'Backup the database and run it with {RESET_FLAG}=1.'
        )

    # ---------- 1. instruments: the listing used to quote ----------
    instrument_columns = _columns('instruments')
    for name, length in (('ticker', 32), ('exchange', 8), ('quote_currency', 8)):
        if name not in instrument_columns:
            op.add_column('instruments', sa.Column(name, sa.String(length), nullable=True))

    # ---------- 2. compositions belong to the instrument ----------
    if 'instrument_id' not in _columns('investment_compositions'):
        orphans = op.get_bind().execute(sa.text("""
            SELECT COUNT(DISTINCT c.parent_investment_id)
            FROM investment_compositions c
            JOIN investments i ON i.id = c.parent_investment_id
            WHERE i.instrument_id IS NULL
        """)).scalar_one()
        if orphans:
            raise RuntimeError(
                f'{orphans} position(s) with a composition have no instrument; '
                'link them to an instrument before upgrading'
            )

        op.add_column(
            'investment_compositions',
            sa.Column('instrument_id', sa.Integer(), nullable=True),
        )
        op.execute("""
            UPDATE investment_compositions c
            SET instrument_id = i.instrument_id
            FROM investments i
            WHERE i.id = c.parent_investment_id
        """)
        clashes = op.get_bind().execute(sa.text("""
            SELECT COUNT(*) FROM (
                SELECT instrument_id, component_instrument_id, valid_from
                FROM investment_compositions
                GROUP BY 1, 2, 3
                HAVING COUNT(*) > 1
            ) duplicated
        """)).scalar_one()
        if clashes:
            raise RuntimeError(
                'Two positions of the same instrument define the same component '
                'with the same start date; resolve before upgrading'
            )

        _drop_fk('investment_compositions', 'parent_investment_id')
        _drop_unique('investment_compositions', 'parent_investment_id')
        op.execute('DROP INDEX IF EXISTS ix_investment_compositions_parent_current')
        op.drop_column('investment_compositions', 'parent_investment_id')

        op.create_foreign_key(
            'fk_investment_compositions_instrument', 'investment_compositions',
            'instruments', ['instrument_id'], ['id'], ondelete='CASCADE',
        )
        op.create_unique_constraint(
            'uq_investment_composition_version', 'investment_compositions',
            ['instrument_id', 'component_instrument_id', 'valid_from'],
        )
        op.alter_column('investment_compositions', 'instrument_id', nullable=False)

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_investment_compositions_instrument_current
        ON investment_compositions (instrument_id, valid_from, valid_to)
    """)

    # ---------- 3. positions and movements start over ----------
    bind = op.get_bind()
    for table in ('market_quote_history', 'investments_logs', 'investments'):
        deleted = bind.execute(sa.text(f'DELETE FROM {table}')).rowcount
        print(f'  {table}: {deleted} row(s) deleted')

    # ---------- 4. a position holds no money by itself ----------
    investment_columns = _columns('investments')
    for column in ('amount', 'isin'):
        if column in investment_columns:
            op.drop_column('investments', column)


def downgrade() -> None:
    # The deleted positions and movements are not restored.
    op.add_column(
        'investments',
        sa.Column('amount', sa.Numeric(18, 8), nullable=False, server_default='0'),
    )
    op.add_column('investments', sa.Column('isin', sa.String(length=12), nullable=True))
    op.execute('CREATE INDEX IF NOT EXISTS ix_investments_isin ON investments (isin)')

    op.execute('DROP INDEX IF EXISTS ix_investment_compositions_instrument_current')
    _drop_fk('investment_compositions', 'instrument_id')
    _drop_unique('investment_compositions', 'instrument_id')
    op.drop_column('investment_compositions', 'instrument_id')
    op.add_column(
        'investment_compositions',
        sa.Column('parent_investment_id', sa.Integer(), nullable=True),
    )
    op.alter_column('investment_compositions', 'parent_investment_id', nullable=False)

    for column in ('quote_currency', 'exchange', 'ticker'):
        op.drop_column('instruments', column)
