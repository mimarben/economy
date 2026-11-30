"""Store managed portfolio openings and actual internal fund transactions."""

import sqlalchemy as sa
from alembic import op

revision = "c202611300002"
down_revision = "c202611300001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "managed_portfolio_openings",
        sa.Column("investment_id", sa.Integer(), sa.ForeignKey("investments.id"), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("nav_date", sa.Date(), nullable=False),
        sa.Column("cash", sa.Numeric(18, 2)),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime()),
        sa.CheckConstraint("nav_date <= date AND (cash IS NULL OR cash >= 0)", name="ck_managed_opening_values"),
    )
    op.create_table(
        "managed_portfolio_fund_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("investment_id", sa.Integer(), sa.ForeignKey("managed_portfolio_openings.investment_id"), nullable=False),
        sa.Column("instrument_id", sa.Integer(), sa.ForeignKey("instruments.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("action", sa.String(7), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 8), nullable=False),
        sa.Column("price_per_unit", sa.Numeric(18, 8), nullable=False),
        sa.Column("fees", sa.Numeric(18, 10)),
        sa.Column("amount", sa.Numeric(18, 2)),
        sa.Column("reported_cost", sa.Numeric(18, 2)),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("deleted_at", sa.DateTime()),
        sa.CheckConstraint("quantity > 0 AND price_per_unit > 0 AND (fees IS NULL OR fees >= 0)",
                           name="ck_managed_fund_entry_values"),
        sa.CheckConstraint(
            "(action = 'opening' AND fees IS NULL AND amount IS NULL AND (reported_cost IS NULL OR reported_cost >= 0))"
            " OR (action IN ('buy', 'sell') AND amount IS NOT NULL AND amount > 0 AND reported_cost IS NULL)",
            name="ck_managed_fund_entry_action",
        ),
    )
    op.create_index("ix_managed_fund_entries_investment_date", "managed_portfolio_fund_entries", ["investment_id", "date", "id"])
    op.create_index(
        "uq_managed_fund_opening", "managed_portfolio_fund_entries", ["investment_id", "instrument_id"],
        unique=True, postgresql_where=sa.text("action = 'opening'"), sqlite_where=sa.text("action = 'opening'"),
    )


def downgrade() -> None:
    op.drop_table("managed_portfolio_fund_entries")
    op.drop_table("managed_portfolio_openings")
