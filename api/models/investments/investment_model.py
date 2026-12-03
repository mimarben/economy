from sqlalchemy import Column, Integer, String, Numeric, Date, ForeignKey, Enum as SQLEnum, UniqueConstraint, Index
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin
from ..core.enums import CurrencyEnum


class Investment(TimestampMixin, Base):
    """A position the user holds: one or more instruments in one account.

    Money and units are NOT stored here: they live in the movements
    (``investments_logs``) and in the opening legs (``investment_instruments``).
    """

    __tablename__ = 'investments'
    __table_args__ = (
        UniqueConstraint('account_id', 'dedup_hash', name='uq_investments_account_dedup_hash'),
    )

    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    description = Column(String, nullable=False)
    date = Column(Date, nullable=False)  # opening date
    currency = Column(SQLEnum(CurrencyEnum), nullable=False)
    dedup_hash = Column(String(64), nullable=False, index=True)

    parent_investment_id = Column(Integer, ForeignKey('investments.id', name='fk_investments_parent'), index=True)
    source_id = Column(Integer, ForeignKey('sources.id'), nullable=True)  # for import reconciliation

    # Foreign Keys
    account_id = Column(Integer, ForeignKey('accounts.id'), nullable=False, index=True)
    category_id = Column(Integer, ForeignKey('investments_categories.id'), nullable=False, index=True)

    # Relationships
    account = relationship('Account', back_populates='investments')
    category = relationship('InvestmentsCategory', back_populates='investments')
    source = relationship('Source', back_populates='investments')
    investment_logs = relationship('InvestmentLog', back_populates='investment')
    investment_instruments = relationship(
        'InvestmentInstrument', back_populates='investment',
        cascade='all, delete-orphan',
    )

    @property
    def isin(self) -> str | None:
        if self.investment_instruments:
            return self.investment_instruments[0].isin
        return None