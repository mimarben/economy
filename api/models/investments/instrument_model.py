import enum

from sqlalchemy import Column, Integer, String, Numeric, Enum as SQLEnum, Boolean, ForeignKey, Index, text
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
    __table_args__ = (
        # One active instrument per ISIN (the same asset must not be listed twice).
        # Partial so soft-deleted rows and instruments without ISIN never collide.
        Index(
            'uq_instruments_isin_active',
            'isin',
            unique=True,
            postgresql_where=text('deleted_at IS NULL AND isin IS NOT NULL'),
            sqlite_where=text('deleted_at IS NULL AND isin IS NOT NULL'),
        ),
    )

    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    name = Column(String(255), nullable=False)
    description = Column(String, nullable=True)
    issuer = Column(String(255), nullable=True)
    asset_class = Column(SQLEnum(AssetClassEnum), nullable=False)
    # Optional link to the user's own category; instrument typing is asset_class.
    category_id = Column(Integer, ForeignKey('investments_categories.id'), nullable=True)
    instrument_type = Column(String(32), nullable=True)
    currency = Column(SQLEnum(CurrencyEnum), nullable=False)
    # ISIN of the product (funds are identified by ISIN). Nullable: managed
    # portfolios and pending components may have no ISIN yet.
    isin = Column(String(20), nullable=True)
    # Listing used to quote the product (e.g. ticker '8PSG' on 'XETR'). Many
    # products have several listings in different currencies; the ISIN alone
    # does not tell the provider which one matches the user's broker.
    ticker = Column(String(32), nullable=True)
    exchange = Column(String(8), nullable=True)  # MIC code: XETR, XNAS, XLON...
    quote_currency = Column(String(8), nullable=True)  # currency of that listing
    is_active = Column(Boolean, default=True, nullable=False)

    # Relationships
    category = relationship('InvestmentsCategory', back_populates='instruments')
    # What this product is made of (only carteras / fund-of-funds have rows)
    composition = relationship(
        'InvestmentComposition',
        back_populates='instrument',
        foreign_keys='InvestmentComposition.instrument_id',
        cascade='all, delete-orphan',
    )
    component_of = relationship(
        'InvestmentComposition',
        back_populates='component_instrument',
        foreign_keys='InvestmentComposition.component_instrument_id',
        cascade='all, delete-orphan',
    )
    investments = relationship('Investment', back_populates='instrument')
    market_quotes = relationship('MarketQuote', back_populates='instrument')
    market_quote_history = relationship('MarketQuoteHistory', back_populates='instrument')
