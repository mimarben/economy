from sqlalchemy import Column, Integer, String, Numeric, ForeignKey, Enum as SQLEnum, UniqueConstraint
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin
from ..core.enums import MarketEnum


class InvestmentInstrument(TimestampMixin, Base):
    """An instrument within an investment (N:M relationship).

    Each row associates a catalogue product with an investment. ``units`` and
    ``    price_per_unit`` are retained as a legacy opening snapshot; new holdings
    are calculated from linked movement logs. % is derived from each leg's
    estimated value relative to the investment total.

    Movements (``investments_logs``) reference this row via
    ``investment_instrument_id`` so buys/sells update the correct leg.
    """

    __tablename__ = 'investment_instruments'
    __table_args__ = (
        UniqueConstraint(
            'investment_id', 'instrument_id',
            name='uq_investment_instruments_investment_instrument',
        ),
    )

    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)

    # --- FK: the position this leg belongs to ---
    investment_id = Column(
        Integer, ForeignKey('investments.id', ondelete='CASCADE'),
        nullable=False, index=True,
    )

    # --- FK: the catalog instrument (nullable — allows free-ISIN entries) ---
    instrument_id = Column(
        Integer, ForeignKey('instruments.id', ondelete='SET NULL'),
        nullable=True, index=True,
    )

    # --- Denormalised fields for display when no catalog instrument ---
    isin = Column(String(20), nullable=True)
    ticker = Column(String(32), nullable=True)
    market = Column(SQLEnum(MarketEnum), nullable=True)

    # --- Legacy opening snapshot (new values belong in investment logs) ---
    units = Column(Numeric(18, 8), nullable=False, default=0)
    price_per_unit = Column(Numeric(18, 8), nullable=True)

    # --- Relationships ---
    investment = relationship('Investment', back_populates='investment_instruments')
    instrument = relationship('Instrument', back_populates='investment_instruments')
    logs = relationship(
        'InvestmentLog', back_populates='investment_instrument',
        foreign_keys='InvestmentLog.investment_instrument_id',
    )

    @property
    def total(self) -> float | None:
        if self.units is None or self.price_per_unit is None:
            return None
        return float(self.units) * float(self.price_per_unit)