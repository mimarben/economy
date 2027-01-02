"""Schemas for positions: an investment with everything its movements add up to."""
from datetime import date as DateType, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field
from schemas.investments.managed_portfolio_schema import ManagedPortfolioOut


class MovementOut(BaseModel):
    """One movement of the ledger with the position state right after it."""

    id: int
    date: DateType
    action: str = Field(
        ..., description="buy | sell | deposit | transfer | dividend | interest | fee | hold"
    )
    quantity: Optional[Decimal] = None
    price_per_unit: Optional[Decimal] = None
    fees: Optional[Decimal] = None
    currency: Optional[str] = None
    amount: Optional[Decimal] = Field(None, description="Charged (buy/sell) or moved amount")
    current_value: Optional[Decimal] = Field(None, description="Bank valuation (hold only)")
    note: Optional[str] = None
    origin: Optional[str] = None
    investment_instrument_id: Optional[int] = None
    units_after: Optional[Decimal] = None
    avg_price_after: Optional[Decimal] = None


class CompositionPart(BaseModel):
    """One component of the position's instrument (carteras / fund-of-funds)."""

    instrument_id: int
    name: str
    isin: Optional[str] = None
    asset_class: Optional[str] = None
    currency: Optional[str] = None
    weight: Decimal
    note: Optional[str] = None
    units: Optional[Decimal] = None
    avg_price: Optional[Decimal] = None
    estimated_value: Optional[Decimal] = Field(None, description="Units times average acquisition price, in the position's currency")
    estimated_market_value: Optional[Decimal] = None
    gain_abs: Optional[Decimal] = None
    gain_pct: Optional[Decimal] = None
    last_price: Optional[Decimal] = None
    quote_currency: Optional[str] = None
    quoted_at: Optional[datetime] = None
    quote_status: str = "unavailable"


class PositionOut(BaseModel):
    """A position held in one account, valued and summed up from movements."""

    investment_id: int
    name: str = Field(..., description="Position description")
    open_date: DateType
    account_id: int
    account_name: Optional[str] = None
    category_id: int
    category_name: Optional[str] = None
    currency: Optional[str] = None
    position_status: str = Field("ACTIVE", description="ACTIVE | CLOSED (no units left)")
    parent_investment_id: int | None = None
    has_members: bool = False

    # The product held
    instrument_id: Optional[int] = None
    instrument_name: Optional[str] = None
    isin: Optional[str] = None
    ticker: Optional[str] = None
    exchange: Optional[str] = None
    asset_class: Optional[str] = None

    # Units and cost (from movements)
    units: Optional[Decimal] = None
    avg_price: Optional[Decimal] = None
    cash_in: Decimal = Decimal("0")
    cash_out: Decimal = Decimal("0")
    net_contributed: Decimal = Decimal("0")
    dividends: Decimal = Decimal("0")
    interest: Decimal = Decimal("0")
    fees: Decimal = Decimal("0")
    realized_pl: Decimal = Decimal("0")
    movement_count: int = 0
    buy_count: int = 0
    contribution_count: int = 0
    first_movement_date: Optional[DateType] = None
    last_movement_date: Optional[DateType] = None
    last_buy_date: Optional[DateType] = None
    last_contribution_date: Optional[DateType] = None
    incomplete_count: int = 0

    # Valuation: market when a usable quote exists, else the bank's snapshot
    value: Optional[Decimal] = None
    valuation_source: str = Field("none", description="market | bank | cost | none")
    market_value: Optional[Decimal] = Field(
        None, description="Part of the value backed by a market quote"
    )
    cost_value: Optional[Decimal] = Field(
        None, description="Part of the value that is only the acquisition cost"
    )
    unrealized_pl: Optional[Decimal] = None
    total_pl: Optional[Decimal] = None
    pl_pct: Optional[Decimal] = None

    # Latest bank valuation snapshot (action 'hold')
    bank_value: Optional[Decimal] = None
    bank_units: Optional[Decimal] = None
    bank_price: Optional[Decimal] = None
    bank_date: Optional[DateType] = None
    estimated_market_value: Optional[Decimal] = None
    estimated_market_date: Optional[DateType] = None

    # Market quote (best effort)
    last_price: Optional[Decimal] = None
    quote_currency: Optional[str] = None
    quote_symbol: Optional[str] = None
    previous_close: Optional[Decimal] = None
    change_abs: Optional[Decimal] = None
    change_pct: Optional[Decimal] = None
    quote_source: Optional[str] = None
    fetched_at: Optional[datetime] = None
    quoted_at: Optional[datetime] = None
    price_type: Optional[str] = None
    quote_status: str = "unavailable"

    # Composition of the instrument
    has_composition: bool = False
    composition: List[CompositionPart] = Field(default_factory=list)
    managed_portfolio: Optional[ManagedPortfolioOut] = None


class PositionTotals(BaseModel):
    """Totals of the listed positions in one currency."""

    currency: str
    positions: int = 0
    unvalued: int = Field(0, description="Positions with units but no valuation")
    cash_in: Decimal = Decimal("0")
    cash_out: Decimal = Decimal("0")
    net_contributed: Decimal = Decimal("0")
    value: Optional[Decimal] = None
    market_value: Optional[Decimal] = None
    bank_value: Optional[Decimal] = None
    cost_value: Optional[Decimal] = None
    dividends: Decimal = Decimal("0")
    interest: Decimal = Decimal("0")
    fees: Decimal = Decimal("0")
    realized_pl: Decimal = Decimal("0")
    unrealized_pl: Optional[Decimal] = None
    total_pl: Optional[Decimal] = None
    pl_pct: Optional[Decimal] = None


class PositionListOut(BaseModel):
    positions: List[PositionOut] = Field(default_factory=list)
    totals: List[PositionTotals] = Field(default_factory=list)
    generated_at: datetime


class PositionDetailOut(PositionOut):
    movements: List[MovementOut] = Field(default_factory=list)
