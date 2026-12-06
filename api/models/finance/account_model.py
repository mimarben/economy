from sqlalchemy import Column, Integer, String, Numeric, Boolean, ForeignKey, Enum as SQLEnum, UniqueConstraint
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin
from ..core.enums import AccountWealthTypeEnum, CurrencyEnum

class Account(TimestampMixin, Base):
    __tablename__ = 'accounts'
    __table_args__ = (
        UniqueConstraint('iban', name='uq_accounts_iban'),
    )
    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    name = Column(String, nullable=False)
    description = Column(String)
    iban = Column(String, nullable=False, unique=True)
    currency = Column(SQLEnum(CurrencyEnum), nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    balance = Column(Numeric(20, 10), nullable=True)
    balance_reconciled = Column(Boolean, default=False, nullable=False)
    wealth_type = Column(
        SQLEnum(AccountWealthTypeEnum),
        nullable=False,
        default=AccountWealthTypeEnum.BANK,
    )
    
    # Foreign Keys
    bank_id = Column(Integer, ForeignKey('banks.id'), nullable=False, index=True)
    import_origin_id = Column(Integer, ForeignKey("import_origins.id"))
    import_profile_id = Column(Integer,ForeignKey("import_profiles.id"),nullable=True)
    
    # Relationships
    users = relationship('User', back_populates='accounts', secondary='account_users', overlaps='account_users')
    account_users = relationship('AccountUser', back_populates='account', cascade='all, delete-orphan', overlaps='users')
    bank = relationship('Bank', back_populates='accounts')    
    savings = relationship('Saving', back_populates='account')
    investments = relationship('Investment', back_populates='account')
    expenses = relationship('Expense', back_populates='account')
    incomes = relationship('Income', back_populates='account')
    cards = relationship('Card', back_populates='account')
    import_origin = relationship("ImportOrigin", back_populates="accounts")
    import_profile = relationship("ImportProfile")
    balance_logs = relationship(
        "AccountBalanceLog",
        back_populates="account",
        cascade="all, delete-orphan",
    )
    transfers_from = relationship(
        "Transfer", back_populates="from_account",
        foreign_keys="Transfer.from_account_id",
        cascade="all, delete-orphan",
    )
    transfers_to = relationship(
        "Transfer", back_populates="to_account",
        foreign_keys="Transfer.to_account_id",
        cascade="all, delete-orphan",
    )