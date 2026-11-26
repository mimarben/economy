"""ISIN moves onto instruments; instrument_identifiers is removed.

Revision ID: c202611260001
Revises: c202611210001
Create Date: 2026-11-26

Highlights
----------
1. ``instruments`` gains ``isin`` (VARCHAR(12), nullable): the ISIN is a
   property of the product, not a separate entity.
2. DATA MIGRATION: the ISIN of each instrument is copied from
   ``instrument_identifiers`` (primary identifier first, then any).
3. ``instrument_identifiers`` is dropped. Tickers / provider identifiers are
   not carried over; the migration STOPS if any active non-ISIN identifier
   exists or if two active instruments share an ISIN.
4. A partial unique index keeps one active instrument per ISIN.

Backup the database before upgrading (pg_dump).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c202611260001'
down_revision: Union[str, Sequence[str], None] = 'c202611210001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # ---------- 1. instruments.isin ----------
    instrument_columns = {column['name'] for column in inspector.get_columns('instruments')}
    if 'isin' not in instrument_columns:
        op.add_column('instruments', sa.Column('isin', sa.String(length=12), nullable=True))

    if inspector.has_table('instrument_identifiers'):
        # ---------- 2. copy the ISIN of each instrument ----------
        op.execute("""
            UPDATE instruments i
            SET isin = src.isin,
                updated_at = now()
            FROM (
                SELECT DISTINCT ON (instrument_id)
                       instrument_id,
                       value AS isin
                FROM instrument_identifiers
                WHERE identifier_type::text = 'ISIN'
                  AND deleted_at IS NULL
                  AND NULLIF(BTRIM(value), '') IS NOT NULL
                ORDER BY instrument_id, is_primary DESC, id ASC
            ) src
            WHERE src.instrument_id = i.id
              AND i.isin IS NULL
        """)

        # ---------- 3. stop before dropping anything the model cannot hold ----------
        other_identifiers = bind.execute(sa.text("""
            SELECT COUNT(*)
            FROM instrument_identifiers
            WHERE deleted_at IS NULL
              AND identifier_type::text <> 'ISIN'
        """)).scalar_one()
        if other_identifiers:
            raise RuntimeError(
                f'{other_identifiers} active non-ISIN identifier(s) exist; '
                'deactivate or migrate them before dropping instrument_identifiers'
            )
        ambiguous_isins = bind.execute(sa.text("""
            SELECT COUNT(*)
            FROM instruments
            WHERE deleted_at IS NULL AND isin IS NOT NULL
            GROUP BY isin
            HAVING COUNT(*) > 1
        """)).scalars().all()
        if ambiguous_isins:
            raise RuntimeError('Two active instruments share an ISIN; resolve before upgrading')

        op.execute('DROP TABLE instrument_identifiers')

    # ---------- 4. one active instrument per ISIN ----------
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_instruments_isin_active
        ON instruments (isin)
        WHERE deleted_at IS NULL AND isin IS NOT NULL
    """)


def downgrade() -> None:
    # Recreates the identifiers table and moves each ISIN back. Identifiers
    # that were not ISIN are not restored (the upgrade refuses to run while
    # any exists).
    op.execute('DROP INDEX IF EXISTS uq_instruments_isin_active')

    # DROP TABLE keeps the enum type around: reuse it instead of failing on
    # a second CREATE TYPE.
    bind = op.get_bind()
    type_exists = bind.execute(sa.text(
        "SELECT 1 FROM pg_type WHERE typname = 'identifiertypeenum'"
    )).scalars().first() is not None
    identifier_type = sa.Enum(
        'ISIN', 'TICKER', 'SYMBOL', 'WKN', 'CUSIP', 'SEDOL',
        'EULERPOOL_ID', 'PROVIDER', 'INTERNAL',
        name='identifiertypeenum',
        create_type=not type_exists,
    )
    op.create_table(
        'instrument_identifiers',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('instrument_id', sa.Integer(), nullable=False),
        sa.Column('identifier_type', identifier_type, nullable=False),
        sa.Column('value', sa.String(length=64), nullable=False),
        sa.Column('exchange', sa.String(length=16), nullable=True),
        sa.Column('provider', sa.String(length=32), nullable=True),
        sa.Column('is_primary', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.execute("""
        INSERT INTO instrument_identifiers (
            instrument_id, identifier_type, value, is_primary, created_at, updated_at
        )
        SELECT id, 'ISIN', isin, true, now(), now()
        FROM instruments
        WHERE isin IS NOT NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_instrument_identifier_namespace
        ON instrument_identifiers (
            identifier_type, value, COALESCE(exchange, ''), COALESCE(provider, '')
        )
        WHERE deleted_at IS NULL
    """)

    op.drop_column('instruments', 'isin')
