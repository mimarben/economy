from sqlalchemy import Column, Date, Integer, Numeric, DateTime, ForeignKey, String, Index
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin


class MarketQuoteHistory(TimestampMixin, Base):
    """Historical market quotes for instruments."""
    __tablename__ = 'market_quote_history'
    __table_args__ = (
        # The dedup unique index (instrument_id, quoted_at, source, price_type
        # with NULL-safe COALESCE) is created in the migration (nullable columns
        # cannot be part of a plain unique constraint).
        Index('ix_market_quote_history_instrument_quoted', 'instrument_id', 'quoted_at'),
    )

    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    instrument_id = Column(Integer, ForeignKey('instruments.id', ondelete='CASCADE'), nullable=False)
    # Snapshot captured when an investment log was created/updated. Null for
    # provider-sourced history (Yahoo/Eulerpool backfills).
    investment_log_id = Column(
        Integer,
        ForeignKey('investments_logs.id', ondelete='CASCADE'),
        nullable=True,
        index=True,
    )
    price = Column(Numeric(18, 10), nullable=False)
    currency = Column(String(8), nullable=True)
    quoted_at = Column(DateTime, nullable=False)  # When the quote was actually valid (EOD/NAV time)
    price_type = Column(String(16), nullable=True)  # 'EOD', 'DELAYED', 'REAL_TIME', 'NAV'
    source = Column(String(32), nullable=True)  # 'ecb', 'eulerpool', 'yahoo', 'log', etc.

    # Relationships
    instrument = relationship('Instrument', back_populates='market_quote_history')
    investment_log = relationship('InvestmentLog')


class MarketDailyClose(Base):
    """Verified Eulerpool close for one listing and UTC market day."""

    __tablename__ = "market_daily_closes"

    instrument_id = Column(Integer, ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True)
    listing = Column(String(64), primary_key=True)
    day = Column(Date, primary_key=True)
    quoted_at = Column(DateTime, nullable=False)
    price = Column(Numeric(18, 10), nullable=False)
    currency = Column(String(8), nullable=False)
