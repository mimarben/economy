"""Composition of an investment: the instruments that make up a product
held in the portfolio.

The composition is anchored to the INVESTMENT (parent_investment_id), not to
an instrument: having a fund inside a composition never means the user bought
that fund directly. Rows are versioned by validity period so historical
compositions are preserved when weights change (see InvestmentCompositionService).
"""
from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from ..core.base import Base, TimestampMixin


class InvestmentComposition(TimestampMixin, Base):
    __tablename__ = 'investment_compositions'
    __table_args__ = (
        # One row per (investment, component, validity start): changing weights
        # closes the previous version (valid_to) and inserts a new one.
        UniqueConstraint(
            'parent_investment_id', 'component_instrument_id', 'valid_from',
            name='uq_investment_composition_version',
        ),
        CheckConstraint('weight > 0 AND weight <= 100', name='ck_investment_composition_weight'),
        CheckConstraint(
            'valid_to IS NULL OR valid_to >= valid_from',
            name='ck_investment_composition_validity',
        ),
        Index('ix_investment_compositions_parent_current', 'parent_investment_id', 'valid_from', 'valid_to'),
    )

    id = Column(Integer, primary_key=True, nullable=False, autoincrement=True)
    parent_investment_id = Column(Integer, ForeignKey('investments.id', ondelete='CASCADE'), nullable=False)
    component_instrument_id = Column(Integer, ForeignKey('instruments.id', ondelete='CASCADE'), nullable=False)
    # Percentage weight, 0 < weight <= 100 (validated in the service layer)
    weight = Column(Numeric(7, 4), nullable=False)
    valid_from = Column(Date, nullable=False)
    valid_to = Column(Date, nullable=True)  # NULL = current version
    note = Column(String(255), nullable=True)  # descriptive info about the component
    source = Column(String(64), nullable=True)  # e.g. 'manual', 'eulerpool:etf/holdings'

    # Relationships
    parent_investment = relationship('Investment', back_populates='compositions')
    component_instrument = relationship('Instrument', back_populates='component_of')

    @property
    def is_current(self) -> bool:
        return self.valid_to is None
