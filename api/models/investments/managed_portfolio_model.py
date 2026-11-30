from sqlalchemy import CheckConstraint, Column, Date, ForeignKey, Index, Integer, Numeric, String, text

from ..core.base import Base, TimestampMixin


class ManagedPortfolioOpening(TimestampMixin, Base):
    __tablename__ = "managed_portfolio_openings"

    investment_id = Column(Integer, ForeignKey("investments.id"), primary_key=True)
    date = Column(Date, nullable=False)
    nav_date = Column(Date, nullable=False)
    cash = Column(Numeric(18, 2), nullable=True)

    __table_args__ = (
        CheckConstraint("nav_date <= date AND (cash IS NULL OR cash >= 0)", name="ck_managed_opening_values"),
    )


class ManagedPortfolioFundEntry(TimestampMixin, Base):
    __tablename__ = "managed_portfolio_fund_entries"

    id = Column(Integer, primary_key=True)
    investment_id = Column(Integer, ForeignKey("managed_portfolio_openings.investment_id"), nullable=False)
    instrument_id = Column(Integer, ForeignKey("instruments.id"), nullable=False)
    date = Column(Date, nullable=False)
    action = Column(String(7), nullable=False)
    quantity = Column(Numeric(18, 8), nullable=False)
    price_per_unit = Column(Numeric(18, 8), nullable=False)
    fees = Column(Numeric(18, 10), nullable=True)
    amount = Column(Numeric(18, 2), nullable=True)
    reported_cost = Column(Numeric(18, 2), nullable=True)

    __table_args__ = (
        CheckConstraint("quantity > 0 AND price_per_unit > 0 AND (fees IS NULL OR fees >= 0)",
                        name="ck_managed_fund_entry_values"),
        CheckConstraint(
            "(action = 'opening' AND fees IS NULL AND amount IS NULL AND (reported_cost IS NULL OR reported_cost >= 0))"
            " OR (action IN ('buy', 'sell') AND amount IS NOT NULL AND amount > 0 AND reported_cost IS NULL)",
            name="ck_managed_fund_entry_action",
        ),
        Index("ix_managed_fund_entries_investment_date", "investment_id", "date", "id"),
        Index(
            "uq_managed_fund_opening", "investment_id", "instrument_id", unique=True,
            postgresql_where=text("action = 'opening'"), sqlite_where=text("action = 'opening'"),
        ),
    )
