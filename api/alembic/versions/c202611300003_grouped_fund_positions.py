"""Use ordinary investment positions for complete managed opening snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "c202611300003"
down_revision = "c202611300002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "investments", sa.Column("parent_investment_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_investments_parent", "investments", "investments", ["parent_investment_id"], ["id"],
    )
    op.create_index("ix_investments_parent_investment_id", "investments", ["parent_investment_id"])

    # Keep books with cash, other movements, or incomplete cost data in the legacy format.
    op.execute(sa.text("""
        WITH source_entries AS (
            SELECT e.*, o.nav_date, p.account_id, p.category_id, p.currency, f.name
            FROM managed_portfolio_openings o
            JOIN investments p ON p.id = o.investment_id AND p.deleted_at IS NULL
            JOIN managed_portfolio_fund_entries e ON e.investment_id = o.investment_id
            JOIN instruments f ON f.id = e.instrument_id
            WHERE o.deleted_at IS NULL AND o.cash IS NULL
              AND e.deleted_at IS NULL AND e.action = 'opening'
              AND NOT EXISTS (
                  SELECT 1 FROM investments_logs l
                  WHERE l.investment_id = p.id AND l.deleted_at IS NULL
              )
              AND NOT EXISTS (
                  SELECT 1 FROM managed_portfolio_fund_entries other
                  JOIN instruments fund ON fund.id = other.instrument_id
                  WHERE other.investment_id = o.investment_id AND other.deleted_at IS NULL
                    AND (other.action <> 'opening' OR other.reported_cost IS NULL
                         OR other.reported_cost <= 0 OR other.reported_cost >= 10000000000
                         OR round(other.quantity * other.price_per_unit, 2) >= 10000000000
                         OR fund.deleted_at IS NOT NULL OR fund.isin IS NULL
                         OR round(other.reported_cost / other.quantity, 2) <= 0
                         OR round(other.reported_cost / other.quantity, 2) >= 10000000000)
              )
        ), children AS (
            INSERT INTO investments (description, date, currency, dedup_hash, account_id, category_id,
                                     instrument_id, parent_investment_id)
            SELECT name, date, currency, encode(sha256(convert_to('portfolio-opening:' || id, 'UTF8')), 'hex'),
                   account_id, category_id, instrument_id, investment_id
            FROM source_entries
            ORDER BY id
            RETURNING id, parent_investment_id, instrument_id
        )
        INSERT INTO investments_logs (date, action, quantity, price_per_unit, invested_amount, current_value,
                                     note, origin, currency, investment_id)
        SELECT e.date, 'BUY'::actionenum, e.quantity, round(e.reported_cost / e.quantity, 2), e.reported_cost, NULL,
               'Saldo inicial consolidado', 'manual'::logoriginenum, e.currency::text, child.id
        FROM children child JOIN source_entries e
          ON e.investment_id = child.parent_investment_id AND e.instrument_id = child.instrument_id
        UNION ALL
        SELECT e.nav_date, 'HOLD'::actionenum, e.quantity, e.price_per_unit, NULL, round(e.quantity * e.price_per_unit, 2),
               'Valor liquidativo de apertura', 'manual'::logoriginenum, e.currency::text, child.id
        FROM children child JOIN source_entries e
          ON e.investment_id = child.parent_investment_id AND e.instrument_id = child.instrument_id
    """))


def downgrade() -> None:
    if op.get_bind().execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM investments WHERE parent_investment_id IS NOT NULL)"
    )).scalar():
        raise RuntimeError("Cannot remove portfolio groups while they contain investment positions")
    op.drop_index("ix_investments_parent_investment_id", table_name="investments")
    op.drop_constraint("fk_investments_parent", "investments", type_="foreignkey")
    op.drop_column("investments", "parent_investment_id")
