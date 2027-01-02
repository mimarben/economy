"""Schemas for market quotes (fund/ETF/stock prices) and the investments dashboard."""
from datetime import date as DateType, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field

from schemas.core.audit_schema import AuditFields


class MarketQuoteBase(BaseModel):
    """Base schema for MarketQuote aligned with ORM model."""

    isin: Optional[str] = Field(None, min_length=12, max_length=12)
    symbol: Optional[str] = Field(None, max_length=32)
    name: Optional[str] = Field(None, max_length=255)
    instrument_type: Optional[str] = Field(None, max_length=32)
    currency: Optional[str] = Field(None, max_length=8)
    last_price: Optional[Decimal] = None
    previous_close: Optional[Decimal] = None
    source: Optional[str] = Field(None, max_length=20)
    fetched_at: datetime = Field(...)


class MarketQuoteRead(MarketQuoteBase, AuditFields):
    """Response schema for MarketQuote."""

    id: int

    class Config:
        from_attributes = True


class MarketQuoteOut(BaseModel):
    """Quote as served to clients: cached data plus computed day change."""

    instrument_id: Optional[int] = None
    isin: Optional[str] = None
    symbol: Optional[str] = None
    name: Optional[str] = None
    instrument_type: Optional[str] = None
    currency: Optional[str] = None
    last_price: Optional[Decimal] = None
    previous_close: Optional[Decimal] = None
    change_abs: Optional[Decimal] = None
    change_pct: Optional[Decimal] = None
    source: Optional[str] = None
    fetched_at: Optional[datetime] = None
    # When the quote was actually valid (EOD/NAV time), not when we retrieved it
    quoted_at: Optional[datetime] = Field(
        None, description="When the market quote was actually valid"
    )
    price_type: Optional[str] = Field(
        None, description="EOD | DELAYED | REAL_TIME | NAV"
    )
    status: str = Field("ok", description="ok | stale | unavailable")


class CompositionItem(BaseModel):
    """One component instrument of a position's instrument.

    Analytical exposure only: a composition NEVER sums to the parent value.
    Components without an ISIN are kept (pending identification).
    """

    instrument_id: int
    name: str
    isin: Optional[str] = None
    asset_class: Optional[str] = None
    currency: Optional[str] = None
    weight: float = Field(..., description="Weight as percentage (current version)")
    note: Optional[str] = None
    # Market state of the component (best effort, from the quote cache)
    last_price: Optional[Decimal] = None
    quote_status: str = "unavailable"


class DashboardEntry(BaseModel):
    """One position of the portfolio: its movements added up, valued and
    joined with its market quote."""

    investment_id: int
    name: str = Field(..., description="Position description")
    category_name: Optional[str] = None
    category_id: Optional[int] = None
    currency: Optional[str] = None
    # Money in and out (from the movements)
    total_invested: Decimal = Field(default=Decimal("0"), description="Net money contributed")
    total_contributed: Optional[Decimal] = Field(
        None, description="Backward-compatible alias for total_invested"
    )
    contributions: int = 0
    last_contribution_date: Optional[DateType] = None
    cash_in: Decimal = Field(default=Decimal("0"), description="Buys: what the bank charged")
    cash_out: Decimal = Field(default=Decimal("0"), description="Sale and withdrawal amounts")
    # Units and cost
    units: Optional[Decimal] = Field(None, description="Units held, None when never recorded")
    avg_price: Optional[Decimal] = Field(None, description="Mean purchase price")
    incomplete_count: int = Field(0, description="Movements that could not be fully accounted")
    reported_value: Optional[Decimal] = Field(None, description="Latest bank valuation snapshot")
    last_log_date: Optional[DateType] = None
    # Valuation: market when a usable quote exists, else the bank's snapshot
    current_value: Optional[Decimal] = None
    market_value: Optional[Decimal] = None
    value: Optional[Decimal] = None
    valuation_source: Optional[str] = Field(None, description="market | bank | none")
    unrealized_pl: Optional[Decimal] = None
    unrealized_pl_pct: Optional[Decimal] = None
    realized_pl: Decimal = Decimal("0")
    total_pl: Optional[Decimal] = Field(
        None, description="realized + unrealized + dividends + interest - buy and standalone fees"
    )
    total_pl_pct: Optional[Decimal] = None
    dividends: Decimal = Decimal("0")
    interest: Decimal = Decimal("0")
    fees: Decimal = Decimal("0")
    # Market data (best effort)
    instrument_id: Optional[int] = None
    isin: Optional[str] = None
    ticker: Optional[str] = None
    exchange: Optional[str] = None
    asset_class: Optional[str] = Field(
        None, description="ETF|FUND|STOCK|CRYPTO|BOND|MANAGED_PORTFOLIO|OTHER"
    )
    last_price: Optional[Decimal] = None
    previous_close: Optional[Decimal] = None
    change_abs: Optional[Decimal] = None
    change_pct: Optional[Decimal] = None
    quote_source: Optional[str] = None
    fetched_at: Optional[datetime] = None
    # Real quote timestamp (when the price was valid, not when we fetched it)
    quoted_at: Optional[datetime] = Field(
        None, description="When the market quote was actually valid (EOD/NAV time)"
    )
    price_type: Optional[str] = Field(
        None, description="EOD | DELAYED | REAL_TIME | NAV"
    )
    quote_status: str = "unavailable"
    quote_currency: Optional[str] = None
    # Composition
    has_composition: bool = False
    composition: List[CompositionItem] = Field(
        default=[], description="Current composition version, weight-ordered"
    )
    position_status: Optional[str] = Field(None, description="ACTIVE | CLOSED (units <= 0)")


class DashboardResponse(BaseModel):
    """Portfolio view: one entry per position."""
    entries: List[DashboardEntry] = Field(default_factory=list)
    unquoted_entries: List[DashboardEntry] = Field(
        default_factory=list, description="Positions without a catalog instrument"
    )
    total_invested: Decimal = Field(default=Decimal("0"))
    total_contributed: Decimal = Field(
        default=Decimal("0"), description="Backward-compatible alias for total_invested"
    )
    total_market_value: Optional[Decimal] = Field(
        None, description="Sum of current_value of entries that have one"
    )
    total_unrealized_pl: Optional[Decimal] = Field(
        None, description="Total P/L (realized + unrealized + dividends + interest - fees)"
    )
    total_reported_value: Optional[Decimal] = None
    total_reported_pl: Optional[Decimal] = None
    generated_at: datetime
    totals_by_currency: dict[str, dict[str, Decimal]] = Field(default_factory=dict)
    # Positions without a catalog instrument (they cannot have market data)
    without_isin_count: int = 0
    without_isin_amount: Decimal = Decimal("0")


class InstrumentSearchResult(BaseModel):
    """Instrument search result from provider search endpoint."""

    isin: str
    symbol: Optional[str] = None
    name: Optional[str] = None
    instrument_type: Optional[str] = None
    currency: Optional[str] = None
    exchange: Optional[str] = None
    country: Optional[str] = None
    provider: str


class InstrumentSearchResponse(BaseModel):
    results: List[InstrumentSearchResult]
    total: int


class MarketHistoryPointOut(BaseModel):
    """One historical price point returned to clients."""

    instrument_id: int
    price: Decimal
    currency: Optional[str] = None
    quoted_at: datetime
    price_type: Optional[str] = None
    source: Optional[str] = None
    investment_log_id: Optional[int] = None


class InvestmentHistoryPoint(BaseModel):
    """One point of a position's value or contribution series.

    ``value`` is the position valuation at that date (the bank's snapshot or
    the units held times the latest price known). ``contributed`` is the
    cumulative net money contributed up to that date.
    """

    date: DateType
    value: Optional[Decimal] = None
    contributed: Decimal = Field(default=Decimal("0"))
    contributed_value: Optional[Decimal] = Field(
        None,
        description="Estimated value from cumulative contributions (DCA basis)",
    )
    source: str = Field("log", description="bank | market | log")  # noqa: A003


class InvestmentChildHistory(BaseModel):
    """History for one child instrument of a position's instrument."""

    instrument_id: int
    name: str
    isin: Optional[str] = None
    asset_class: Optional[str] = None
    weight: float = 0.0
    points: List[MarketHistoryPointOut] = Field(default_factory=list)


class InvestmentHistoryResponse(BaseModel):
    """Full position history: value/contribution series + component prices."""

    investment_id: int
    name: str
    currency: Optional[str] = None
    parent_points: List[InvestmentHistoryPoint] = Field(default_factory=list)
    children: List[InvestmentChildHistory] = Field(default_factory=list)
