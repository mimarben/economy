"""Investment instruments (N:M between investments and instruments).

Replaces the single instrument_id on investments with a proper N:M table,
allowing an investment to hold several instruments (each with ISIN, ticker,
market, opening units and price). Drops the now-unused InvestmentComposition.

Revision ID: c202612030001
Revises: c202611300004
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'c202612030001'
down_revision: Union[str, Sequence[str], None] = 'c202611300004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns(table: str) -> set:
    return {column['name'] for column in sa.inspect(op.get_bind()).get_columns(table)}


def _drop_fk(table: str, column: str) -> None:
    inspector = sa.inspect(op.get_bind())
    for constraint in inspector.get_foreign_keys(table):
        name = constraint.get('name')
        if name and column in constraint['constrained_columns']:
            try:
                op.drop_constraint(name, table, type_='foreignkey')
            except Exception:
                pass


def _drop_index(table: str, column: str) -> None:
    inspector = sa.inspect(op.get_bind())
    for index in inspector.get_indexes(table):
        name = index.get('name')
        if name and column in index.get('column_names', []):
            try:
                op.drop_index(name, table_name=table)
            except Exception:
                pass


def upgrade() -> None:
    bind = op.get_bind()

    # ---------- 1. CREATE InvestmentInstrument (idempotent) ----------
    if not sa.inspect(bind).has_table('investment_instruments'):
        op.create_table(
            'investment_instruments',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('investment_id', sa.Integer(), nullable=False),
            sa.Column('instrument_id', sa.Integer(), nullable=True),
            sa.Column('isin', sa.String(20), nullable=True),
            sa.Column('ticker', sa.String(32), nullable=True),
            sa.Column('market', sa.String(8), nullable=True),
            sa.Column('units', sa.Numeric(18, 8), nullable=False, server_default='0'),
            sa.Column('price_per_unit', sa.Numeric(18, 8), nullable=True),
            sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
            sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
            sa.Column('deleted_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['investment_id'], ['investments.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], ondelete='SET NULL'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_investment_instruments_investment', 'investment_instruments', ['investment_id'])
        op.create_index('ix_investment_instruments_instrument', 'investment_instruments', ['instrument_id'])
        op.create_unique_constraint(
            'uq_investment_instruments_investment_instrument',
            'investment_instruments',
            ['investment_id', 'instrument_id'],
        )

    # ---------- 2. Migrate existing instrument_id from investments ----------
    cols = _columns('investments')
    if 'instrument_id' in cols:
        # Migrate rows that have an instrument_id to investment_instruments
        bind.execute(sa.text("""
            INSERT INTO investment_instruments
                (investment_id, instrument_id, isin, ticker, units, price_per_unit, created_at, updated_at)
            SELECT
                i.id, i.instrument_id, instr.isin, instr.ticker,
                0, NULL, now(), now()
            FROM investments i
            LEFT JOIN instruments instr ON instr.id = i.instrument_id
            WHERE i.instrument_id IS NOT NULL
              AND i.deleted_at IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM investment_instruments ii
                  WHERE ii.investment_id = i.id AND ii.instrument_id = i.instrument_id
              )
        """))

        # Drop old FK + index + column
        try:
            _drop_fk('investments', 'instrument_id')
            op.execute('DROP INDEX IF EXISTS ix_investments_instrument_id')
            op.drop_column('investments', 'instrument_id')
        except Exception:
            pass

    # ---------- 3. Add investment_instrument_id to investments_logs ----------
    log_cols = _columns('investments_logs')
    if 'investment_instrument_id' not in log_cols:
        op.add_column(
            'investments_logs',
            sa.Column('investment_instrument_id', sa.Integer(), nullable=True),
        )
        try:
            op.create_foreign_key(
                'fk_investments_logs_investment_instrument',
                'investments_logs', 'investment_instruments',
                ['investment_instrument_id'], ['id'],
                ondelete='SET NULL',
            )
        except Exception:
            pass
        try:
            op.create_index(
                'ix_investments_logs_investment_instrument',
                'investments_logs', ['investment_instrument_id'],
            )
        except Exception:
            pass

    # ---------- 4. Drop InvestmentComposition table ----------
    if sa.inspect(bind).has_table('investment_compositions'):
        try:
            _drop_fk('investment_compositions', 'instrument_id')
        except Exception:
            pass
        try:
            _drop_fk('investment_compositions', 'component_instrument_id')
        except Exception:
            pass
        try:
            op.execute("DROP INDEX IF EXISTS ix_investment_compositions_instrument_current")
        except Exception:
            pass
        try:
            op.drop_table('investment_compositions')
        except Exception:
            pass

    # ---------- 5. Drop legacy table if it still exists ----------
    if sa.inspect(bind).has_table('instrument_compositions_legacy'):
        try:
            op.drop_table('instrument_compositions_legacy')
        except Exception:
            pass


def downgrade() -> None:
    """Structural revert (best-effort, data migration is not reversed)."""
    bind = op.get_bind()

    # Restore investments.instrument_id
    cols = _columns('investments')
    if 'instrument_id' not in cols:
        try:
            op.add_column('investments', sa.Column('instrument_id', sa.Integer(), nullable=True))
            op.create_foreign_key(
                'fk_investments_instrument', 'investments', 'instruments',
                ['instrument_id'], ['id'],
            )
            op.create_index('ix_investments_instrument_id', 'investments', ['instrument_id'])

            bind.execute(sa.text("""
                UPDATE investments i
                SET instrument_id = ii.instrument_id
                FROM investment_instruments ii
                WHERE ii.investment_id = i.id
                  AND ii.deleted_at IS NULL
                  AND ii.instrument_id IS NOT NULL
            """))
        except Exception:
            pass

    # Drop new column on logs
    log_cols = _columns('investments_logs')
    if 'investment_instrument_id' in log_cols:
        try:
            _drop_fk('investments_logs', 'investment_instrument_id')
            op.execute("DROP INDEX IF EXISTS ix_investments_logs_investment_instrument")
            op.drop_column('investments_logs', 'investment_instrument_id')
        except Exception:
            pass

    # Drop investment_instruments
    if sa.inspect(bind).has_table('investment_instruments'):
        try:
            op.drop_table('investment_instruments')
        except Exception:
            pass