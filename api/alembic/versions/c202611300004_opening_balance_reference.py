"""Distinguish imported opening balances from individual trade executions."""

import sqlalchemy as sa
from alembic import op

revision = "c202611300004"
down_revision = "c202611300003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("""
        UPDATE investments_logs l
        SET external_ref = 'portfolio-opening:' || e.id
        FROM investments p
        JOIN managed_portfolio_fund_entries e
          ON e.investment_id = p.parent_investment_id AND e.instrument_id = p.instrument_id
        WHERE l.investment_id = p.id AND e.action = 'opening' AND l.action = 'BUY'
          AND l.date = e.date AND l.note = 'Saldo inicial consolidado' AND l.external_ref IS NULL
          AND p.dedup_hash = encode(sha256(convert_to('portfolio-opening:' || e.id, 'UTF8')), 'hex')
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        UPDATE investments_logs
        SET external_ref = NULL
        WHERE external_ref LIKE 'portfolio-opening:%' AND note = 'Saldo inicial consolidado'
    """))
