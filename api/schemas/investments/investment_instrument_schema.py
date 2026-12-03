from typing import Optional
from decimal import Decimal
from datetime import datetime
from pydantic import BaseModel, Field
from schemas.core.audit_schema import AuditFields


class InvestmentInstrumentBase(BaseModel):
    """Read model including the legacy opening snapshot fields."""

    investment_id: int = Field(..., gt=0)
    instrument_id: Optional[int] = Field(None, gt=0)
    isin: Optional[str] = Field(None, max_length=20)
    ticker: Optional[str] = Field(None, max_length=32)
    market: Optional[str] = Field(None, max_length=8)
    units: Decimal = Field(default=Decimal("0"), ge=0)
    price_per_unit: Optional[Decimal] = Field(None, ge=0)


class InvestmentInstrumentCreate(BaseModel):
    """Associate a catalogue instrument without recording a holding."""

    investment_id: int = Field(..., gt=0)
    instrument_id: Optional[int] = Field(None, gt=0)
    isin: Optional[str] = Field(None, max_length=20)
    ticker: Optional[str] = Field(None, max_length=32)
    market: Optional[str] = Field(None, max_length=8)


class InvestmentInstrumentUpdate(BaseModel):
    instrument_id: Optional[int] = Field(None, gt=0)
    isin: Optional[str] = Field(None, max_length=20)
    ticker: Optional[str] = Field(None, max_length=32)
    market: Optional[str] = Field(None, max_length=8)


class InvestmentInstrumentRead(InvestmentInstrumentBase, AuditFields):
    id: int
    total: Optional[Decimal] = None

    class Config:
        from_attributes = True


class InvestmentInstrumentWithPct(InvestmentInstrumentRead):
    """Instrument with its movement-derived holdings and current percentage."""
    percentage: Optional[Decimal] = None
    market_price: Optional[Decimal] = None
    market_total: Optional[Decimal] = None
    market_percentage: Optional[Decimal] = None