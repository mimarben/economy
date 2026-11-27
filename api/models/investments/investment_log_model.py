import enum

from sqlalchemy import Column, Integer, String, Numeric, Date, ForeignKey, Enum as SQLEnum
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin
from ..core.enums import ActionEnum


class LogOriginEnum(str, enum.Enum):
    MANUAL = "manual"
    PROVIDER = "provider"


class InvestmentLog(TimestampMixin, Base):
    __tablename__ = "investments_logs"
    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    date = Column(Date, nullable=False)
    current_value = Column(Numeric(12, 2), nullable=True)
    price_per_unit = Column(Numeric(18, 8))
    quantity = Column(Numeric(18, 8))
    action = Column(SQLEnum(ActionEnum), nullable=False)
    note = Column(String)

    # New columns for better tracking
    fees = Column(Numeric(18, 10), nullable=True)  # commissions, fees
    external_ref = Column(String(255), nullable=True)  # for reconciliation with bank statements
    invested_amount = Column(Numeric(12, 2), nullable=True)  # money contributed (buy/deposit actions)
    origin = Column(
        SQLEnum(
            LogOriginEnum,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
        server_default="manual",
    )
    currency = Column(String(8), nullable=True)  # currency of the logged amounts

    # Timestamps (heredados de TimestampMixin)
    # created_at, updated_at, deleted_at

    # Foreign Keys
    investment_id = Column(Integer, ForeignKey('investments.id'), nullable=False, index=True)

    # Relationships
    investment = relationship('Investment', back_populates='investment_logs')
