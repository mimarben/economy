import enum

from sqlalchemy import Column, Integer, String, Numeric, Date, ForeignKey, Enum as SQLEnum, Index, text
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin
from ..core.enums import ActionEnum


class LogOriginEnum(str, enum.Enum):
    MANUAL = "manual"
    PROVIDER = "provider"


class InvestmentLog(TimestampMixin, Base):
    """One movement or valuation of a position leg.

    Per action the user enters:
    - buy / sell: quantity, price_per_unit, optional fees
      → invested_amount = quantity × price_per_unit ± fees (auto-calculated)
      When the bank charges a different total, set invested_amount directly.
    - transfer: quantity (positive = in, negative = out), optional price_per_unit
    - deposit: invested_amount (contribution to a managed portfolio, no units)
    - dividend / interest / fee: invested_amount (no units)
    - hold: current_value (bank valuation snapshot), optional quantity and price_per_unit

    ``invested_amount`` is what the bank charged (buy) or paid (sell). When
    omitted, the service calculates it from quantity, price and fees.
    ``current_value`` is ONLY for the ``hold`` action (bank statement valuation).
    """

    __tablename__ = "investments_logs"
    __table_args__ = (
        Index(
            "uq_investment_logs_import_interest_ref",
            "external_ref",
            unique=True,
            postgresql_where=text(
                "external_ref LIKE 'import-interest:%' AND deleted_at IS NULL"
            ),
            sqlite_where=text(
                "external_ref LIKE 'import-interest:%' AND deleted_at IS NULL"
            ),
        ),
        Index(
            "uq_investment_logs_import_dividend_ref",
            "external_ref",
            unique=True,
            postgresql_where=text(
                "external_ref LIKE 'import-dividend:%' AND deleted_at IS NULL"
            ),
            sqlite_where=text(
                "external_ref LIKE 'import-dividend:%' AND deleted_at IS NULL"
            ),
        ),
    )
    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    date = Column(Date, nullable=False)
    action = Column(SQLEnum(ActionEnum), nullable=False)
    quantity = Column(Numeric(18, 8), nullable=True)
    price_per_unit = Column(Numeric(18, 8), nullable=True)
    fees = Column(Numeric(18, 10), nullable=True)  # commissions, fees
    # Money the bank charged (buy) or paid (sell); auto-calculated when omitted
    invested_amount = Column(Numeric(18, 8), nullable=True)
    # Bank valuation — ONLY for the 'hold' action
    current_value = Column(Numeric(18, 8), nullable=True)
    external_ref = Column(String(255), nullable=True)  # for reconciliation with bank statements
    note = Column(String, nullable=True)
    origin = Column(
        SQLEnum(
            LogOriginEnum,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
        server_default="manual",
    )
    currency = Column(String(8), nullable=True)  # currency of the logged amounts

    # Foreign Keys
    investment_id = Column(Integer, ForeignKey('investments.id'), nullable=False, index=True)
    source_account_id = Column(
        Integer, ForeignKey("accounts.id"), nullable=False, index=True
    )
    investment_instrument_id = Column(
        Integer, ForeignKey('investment_instruments.id', ondelete='SET NULL'),
        nullable=True, index=True,
    )

    # Relationships
    investment = relationship('Investment', back_populates='investment_logs')
    source_account = relationship("Account")
    investment_instrument = relationship(
        'InvestmentInstrument', back_populates='logs',
        foreign_keys=[investment_instrument_id],
    )