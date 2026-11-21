"""Investments domain refactor: composition anchored to investments, products
and contribution logs, market data keyed by instrument.

Revision ID: c202611210001
Revises: ('c202411200001', 'make_accounts_user_id_nullable')
Create Date: 2026-11-21

Highlights
----------
1. New ``investment_compositions`` table (parent investment -> component
   instrument with weighted, time-versioned rows).
2. ``instruments.category_id`` becomes nullable (instrument typing is
   ``asset_class``; user categories stay independent).
3. ``investments_logs`` gains ``invested_amount`` / ``origin`` / ``currency``
   so contributions and provider-originated valuations can be tracked.
4. ``market_quotes`` cache keyed by instrument; ``market_quote_history`` gets
   a NULL-safe dedup unique index.
5. DATA MIGRATION: contributions (aportaciones) sharing the same product
   identity (same account + ISIN, or same account + description when no
   ISIN) are merged into a single product row; the remaining rows become
   contribution logs (action=buy) and are soft-deleted, never destroyed.
6. ``instrument_compositions`` is kept as ``instrument_compositions_legacy``
   (no data loss); the new anchor table replaces it.

Backup the database before upgrading (pg_dump).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'c202611210001'
down_revision: Union[str, Sequence[str], None] = ('c202411200001', 'make_accounts_user_id_nullable')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ---------- 1. investment_compositions ----------
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table('investment_compositions'):
        columns = {column['name'] for column in inspector.get_columns('investment_compositions')}
        constraints = {
            constraint['name']
            for constraint in (
                inspector.get_unique_constraints('investment_compositions')
                + inspector.get_check_constraints('investment_compositions')
            )
        }
        indexes = {index['name'] for index in inspector.get_indexes('investment_compositions')}
        required_columns = {
            'id', 'parent_investment_id', 'component_instrument_id', 'weight',
            'valid_from', 'valid_to', 'note', 'source', 'created_at',
            'updated_at', 'deleted_at',
        }
        required_constraints = {
            'uq_investment_composition_version',
            'ck_investment_composition_weight',
            'ck_investment_composition_validity',
        }
        if not required_columns <= columns or not required_constraints <= constraints or (
            'ix_investment_compositions_parent_current' not in indexes
        ):
            raise RuntimeError('Existing investment_compositions table has an incompatible schema')
    else:
        op.create_table(
            'investment_compositions',
            sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
            sa.Column('parent_investment_id', sa.Integer(), nullable=False),
            sa.Column('component_instrument_id', sa.Integer(), nullable=False),
            sa.Column('weight', sa.Numeric(7, 4), nullable=False),
            sa.Column('valid_from', sa.Date(), nullable=False),
            sa.Column('valid_to', sa.Date(), nullable=True),
            sa.Column('note', sa.String(length=255), nullable=True),
            sa.Column('source', sa.String(length=64), nullable=True),
            sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
            sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
            sa.Column('deleted_at', sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(['parent_investment_id'], ['investments.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['component_instrument_id'], ['instruments.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
            sa.UniqueConstraint(
                'parent_investment_id', 'component_instrument_id', 'valid_from',
                name='uq_investment_composition_version',
            ),
            sa.CheckConstraint(
                'weight > 0 AND weight <= 100',
                name='ck_investment_composition_weight',
            ),
            sa.CheckConstraint(
                'valid_to IS NULL OR valid_to >= valid_from',
                name='ck_investment_composition_validity',
            ),
        )
        op.create_index(
            'ix_investment_compositions_parent_current',
            'investment_compositions', ['parent_investment_id', 'valid_from', 'valid_to'],
        )

    # ---------- 2. instruments: category optional ----------
    op.execute('ALTER TABLE instruments ALTER COLUMN category_id DROP NOT NULL')
    op.add_column('instruments', sa.Column('issuer', sa.String(length=255), nullable=True))

    # ---------- 3. investments_logs: contributions & origin ----------
    with op.batch_alter_table('investments_logs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('invested_amount', sa.Numeric(12, 2), nullable=True))
        batch_op.add_column(sa.Column('origin', sa.String(length=16), nullable=False, server_default='manual'))
        batch_op.add_column(sa.Column('currency', sa.String(length=8), nullable=True))

    # ---------- 4. market data ----------
    op.drop_constraint('uq_market_quotes_isin', 'market_quotes', type_='unique')
    op.drop_index('ix_market_quotes_isin', table_name='market_quotes')
    op.execute('ALTER TABLE market_quotes ALTER COLUMN isin DROP NOT NULL')
    op.add_column(
        'market_quote_history',
        sa.Column('currency', sa.String(length=8), nullable=True),
    )

    # Normalize identifiers and make uniqueness case-insensitive while keeping
    # soft-deleted historical rows. Ambiguous duplicates are retained inactive
    # instead of deleting information.
    op.execute('DROP INDEX IF EXISTS uq_instrument_identifier_namespace')
    identifier_type = next(
        column['type'] for column in inspector.get_columns('instrument_identifiers')
        if column['name'] == 'identifier_type'
    )
    if isinstance(identifier_type, postgresql.ENUM):
        for value in ('WKN', 'CUSIP', 'SEDOL', 'EULERPOOL_ID'):
            op.execute(f"ALTER TYPE identifiertypeenum ADD VALUE IF NOT EXISTS '{value}'")
    else:
        op.execute("""
            UPDATE instrument_identifiers
            SET identifier_type = UPPER(BTRIM(identifier_type))
        """)
    op.execute("""
        UPDATE instrument_identifiers
        SET value = UPPER(REGEXP_REPLACE(value, '\\s+', '', 'g')),
            exchange = NULLIF(UPPER(BTRIM(exchange)), ''),
            provider = NULLIF(LOWER(BTRIM(provider)), '')
    """)
    op.execute("""
        WITH ranked AS (
            SELECT
                id,
                ROW_NUMBER() OVER (
                    PARTITION BY
                        identifier_type,
                        value,
                        COALESCE(exchange, ''),
                        COALESCE(provider, '')
                    ORDER BY is_primary DESC, id ASC
                ) AS rn
            FROM instrument_identifiers
            WHERE deleted_at IS NULL
        )
        UPDATE instrument_identifiers i
        SET deleted_at = now(), updated_at = now()
        FROM ranked r
        WHERE i.id = r.id AND r.rn > 1
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_instrument_identifier_namespace
        ON instrument_identifiers (
            identifier_type,
            value,
            COALESCE(exchange, ''),
            COALESCE(provider, '')
        )
        WHERE deleted_at IS NULL
    """)

    # Reconcile existing ISIN-keyed cache rows with their instrument.
    op.execute("""
        UPDATE market_quotes mq
        SET instrument_id = ids.instrument_id
        FROM instrument_identifiers ids
        WHERE mq.instrument_id IS NULL
          AND mq.isin IS NOT NULL
          AND ids.identifier_type::text = 'ISIN'
          AND ids.value = mq.isin
          AND ids.deleted_at IS NULL
    """)
    op.execute("""
        WITH ranked AS (
            SELECT
                id,
                ROW_NUMBER() OVER (
                    PARTITION BY instrument_id
                    ORDER BY fetched_at DESC, id DESC
                ) AS rn
            FROM market_quotes
            WHERE instrument_id IS NOT NULL
        )
        UPDATE market_quotes mq
        SET instrument_id = NULL
        FROM ranked r
        WHERE mq.id = r.id AND r.rn > 1
    """)
    op.execute(
        'CREATE UNIQUE INDEX uq_market_quotes_instrument '
        'ON market_quotes (instrument_id) WHERE instrument_id IS NOT NULL'
    )
    op.create_index(
        'ix_market_quotes_isin',
        'market_quotes',
        ['isin'],
        unique=True,
        postgresql_where=sa.text('instrument_id IS NULL AND isin IS NOT NULL'),
    )
    # Drop exact duplicates (keeping the oldest) before adding the dedup index.
    op.execute("""
        DELETE FROM market_quote_history h
        USING market_quote_history keep
        WHERE h.id > keep.id
          AND h.instrument_id = keep.instrument_id
          AND h.quoted_at = keep.quoted_at
          AND COALESCE(NULLIF(h.source, ''), '') = COALESCE(NULLIF(keep.source, ''), '')
          AND COALESCE(NULLIF(h.price_type, ''), '') = COALESCE(NULLIF(keep.price_type, ''), '')
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_market_quote_history_point
        ON market_quote_history (
            instrument_id, quoted_at,
            COALESCE(NULLIF(source, ''), ''),
            COALESCE(NULLIF(price_type, ''), ''),
            COALESCE(NULLIF(currency, ''), '')
        )
    """)

    # ---------- 5. aportaciones -> productos + logs ----------
    # Product identity: same account + same ISIN, or same account + same
    # description when the investment has no ISIN. The oldest row of each
    # group stays as the product (amount = its own contribution, the first
    # one); every other row becomes a contribution log (action=buy) and is
    # soft-deleted, never destroyed. total_invested of a product is then
    # amount + SUM(investments_logs.invested_amount) — one single source
    # of truth for contributions from here on.
    op.execute("""
        WITH grouped AS (
            SELECT
                i.id,
                i.account_id,
                COALESCE(i.isin, 'D:' || i.description) AS product_key,
                ROW_NUMBER() OVER (
                    PARTITION BY i.account_id, COALESCE(i.isin, 'D:' || i.description)
                    ORDER BY i.date ASC, i.id ASC
                ) AS rn,
                FIRST_VALUE(i.id) OVER (
                    PARTITION BY i.account_id, COALESCE(i.isin, 'D:' || i.description)
                    ORDER BY i.date ASC, i.id ASC
                ) AS product_id
            FROM investments i
            WHERE i.deleted_at IS NULL
        )
        INSERT INTO investments_logs (
            date, current_value, price_per_unit, quantity, action, note,
            invested_amount, origin, currency, investment_id,
            created_at, updated_at
        )
        SELECT
            src.date, NULL, NULL, NULL, 'BUY', 'migrated contribution',
            src.amount, 'manual', src.currency::text, g.product_id,
            now(), now()
        FROM investments src
        JOIN grouped g ON g.id = src.id
        WHERE g.rn > 1
    """)
    op.execute("""
        UPDATE investments i
        SET instrument_id = idf.instrument_id,
            updated_at = now()
        FROM instrument_identifiers idf
        WHERE i.instrument_id IS NULL
          AND i.isin = idf.value
          AND idf.identifier_type = 'ISIN'
          AND idf.deleted_at IS NULL
          AND i.deleted_at IS NULL
    """)
    op.execute("""
        WITH grouped AS (
            SELECT
                i.id,
                FIRST_VALUE(i.id) OVER (
                    PARTITION BY i.account_id, COALESCE(i.isin, 'D:' || i.description)
                    ORDER BY i.date ASC, i.id ASC
                ) AS product_id,
                ROW_NUMBER() OVER (
                    PARTITION BY i.account_id, COALESCE(i.isin, 'D:' || i.description)
                    ORDER BY i.date ASC, i.id ASC
                ) AS rn
            FROM investments i
            WHERE i.deleted_at IS NULL
        )
        UPDATE investments_logs l
        SET investment_id = g.product_id, updated_at = now()
        FROM grouped g
        WHERE l.investment_id = g.id
          AND g.rn > 1
          AND l.deleted_at IS NULL
    """)
    op.execute("""
        WITH grouped AS (
            SELECT
                i.id,
                ROW_NUMBER() OVER (
                    PARTITION BY i.account_id, COALESCE(i.isin, 'D:' || i.description)
                    ORDER BY i.date ASC, i.id ASC
                ) AS rn
            FROM investments i
            WHERE i.deleted_at IS NULL
        )
        UPDATE investments src
        SET deleted_at = now(), updated_at = now()
        FROM grouped g
        WHERE src.id = g.id AND g.rn > 1 AND src.deleted_at IS NULL
    """)

    # ---------- 6. copy linked compositions and retain the legacy table ----------
    invalid_weights = op.get_bind().execute(sa.text("""
        SELECT COUNT(*)
        FROM instrument_compositions c
        JOIN investments i ON i.instrument_id = c.parent_instrument_id
        WHERE c.deleted_at IS NULL AND i.deleted_at IS NULL
          AND (c.weight IS NULL OR c.weight <= 0 OR c.weight > 100
               OR c.weight != ROUND(c.weight, 4))
    """)).scalar_one()
    if invalid_weights:
        raise RuntimeError('Legacy composition weights cannot be represented without data loss')

    op.execute("""
        INSERT INTO investment_compositions (
            parent_investment_id, component_instrument_id, weight, valid_from,
            source, created_at, updated_at
        )
        SELECT i.id, c.child_instrument_id, c.weight, c.created_at::date,
               c.source, c.created_at, c.updated_at
        FROM instrument_compositions c
        JOIN investments i ON i.instrument_id = c.parent_instrument_id
        WHERE c.deleted_at IS NULL AND i.deleted_at IS NULL
    """)
    op.execute('ALTER TABLE instrument_compositions RENAME TO instrument_compositions_legacy')


def downgrade() -> None:
    # Structural changes are reverted; merged contributions are NOT restored
    # (they live on as investment_logs rows with note 'migrated contribution').
    op.execute('ALTER TABLE instrument_compositions_legacy RENAME TO instrument_compositions')

    op.execute("""
        UPDATE investments p
        SET amount = COALESCE((
            SELECT SUM(l.invested_amount)
            FROM investments_logs l
            WHERE l.investment_id = p.id
              AND l.note = 'migrated contribution'
              AND l.deleted_at IS NULL
        ), p.amount)
    """)

    op.execute('DROP INDEX IF EXISTS uq_market_quote_history_point')
    op.execute('DROP INDEX IF EXISTS uq_market_quotes_instrument')
    op.drop_index('ix_market_quotes_isin', table_name='market_quotes')
    op.drop_column('market_quote_history', 'currency')
    op.create_unique_constraint(
        'uq_market_quotes_isin', 'market_quotes', ['isin']
    )
    op.create_index('ix_market_quotes_isin', 'market_quotes', ['isin'])

    with op.batch_alter_table('investments_logs', schema=None) as batch_op:
        batch_op.drop_column('currency')
        batch_op.drop_column('origin')
        batch_op.drop_column('invested_amount')

    op.drop_column('instruments', 'issuer')

    op.drop_index('ix_investment_compositions_parent_current', table_name='investment_compositions')
    op.drop_table('investment_compositions')
