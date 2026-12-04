from sqlalchemy import Column, Date, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin


class AccountBalanceLog(TimestampMixin, Base):
    """One trusted statement or adjustment checkpoint, not a cash movement log."""

    __tablename__ = "account_balance_logs"

    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    date = Column(Date, nullable=False)
    balance_before = Column(Numeric(20, 10), nullable=True)
    amount = Column(Numeric(20, 10), nullable=False)
    balance_after = Column(Numeric(20, 10), nullable=False)
    source = Column(String(32), nullable=False)
    reference_id = Column(Integer, nullable=True)
    note = Column(String, nullable=True)

    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False, index=True)
    account = relationship("Account", back_populates="balance_logs")
