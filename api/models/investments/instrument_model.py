import enum

from sqlalchemy import Column, Integer, String, Numeric, Enum as SQLEnum, Boolean, ForeignKey
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin
from ..core.enums import CurrencyEnum


class AssetClassEnum(str, enum.Enum):
    ETF = "ETF"
    FUND = "FUND"
    STOCK = "STOCK"
    CRYPTO = "CRYPTO"
    BOND = "BOND"
    MANAGED_PORTFOLIO = "MANAGED_PORTFOLIO"
    OTHER = "OTHER"


class Instrument(TimestampMixin, Base):
    __tablename__ = 'instruments'

    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    name = Column(String(255), nullable=False)
    description = Column(String, nullable=True)
    issuer = Column(String(255), nullable=True)
    asset_class = Column(SQLEnum(AssetClassEnum), nullable=False)
    # Optional link to the user's own category; instrument typing is asset_class.
    category_id = Column(Integer, ForeignKey('investments_categories.id'), nullable=True)
    instrument_type = Column(String(32), nullable=True)
    currency = Column(SQLEnum(CurrencyEnum), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    # Relationships
    category = relationship('InvestmentsCategory', back_populates='instruments')
    identifiers = relationship(
        'InstrumentIdentifier',
        back_populates='instrument',
        cascade='all, delete-orphan',
        lazy='selectin',
    )
    component_of = relationship('InvestmentComposition', back_populates='component_instrument', cascade='all, delete-orphan')
    investments = relationship('Investment', back_populates='instrument')
    market_quotes = relationship('MarketQuote', back_populates='instrument')
    market_quote_history = relationship('MarketQuoteHistory', back_populates='instrument')
