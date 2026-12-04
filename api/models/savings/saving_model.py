from sqlalchemy import Boolean, Column, DateTime, Integer, String, Numeric, Date, ForeignKey, Enum as SQLEnum
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin
from ..core.enums import CurrencyEnum


class Saving(TimestampMixin, Base):
    __tablename__ = 'savings'
    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    description = Column(String, nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    date = Column(Date, nullable=False)
    currency = Column(SQLEnum(CurrencyEnum), nullable=False)
    is_term_deposit = Column(Boolean, default=False, nullable=False)
    term_months = Column(Integer, nullable=True)
    maturity_date = Column(Date, nullable=True)
    annual_interest_rate = Column(Numeric(6, 4), default=0, nullable=False)
    tax_rate = Column(Numeric(6, 4), default=19, nullable=False)
    gross_interest = Column(Numeric(12, 2), nullable=True)
    tax_amount = Column(Numeric(12, 2), nullable=True)
    net_interest = Column(Numeric(12, 2), nullable=True)
    maturity_amount = Column(Numeric(12, 2), nullable=True)
    status = Column(String(16), default="active", nullable=False)
    settled_at = Column(DateTime, nullable=True)

    # Foreign Keys
    account_id = Column(Integer, ForeignKey('accounts.id'), nullable=False, index=True)

    # Relationships
    account = relationship('Account', back_populates='savings')
    savings_logs = relationship("SavingLog", back_populates="saving")
