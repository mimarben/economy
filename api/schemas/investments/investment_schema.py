from typing import Optional
from datetime import date as DateType, datetime
from decimal import Decimal
from pydantic import BaseModel, Field, field_validator
from models.core.enums import CurrencyEnum
from schemas.core.audit_schema import AuditFields

# ISIN: 2 letters (country) + 9 alphanumeric (NSIN) + 1 check digit.
# An investment no longer carries an ISIN (it points to its instrument) but
# the market router validates identifiers with this pattern.
ISIN_PATTERN = r'^[A-Z]{2}[A-Z0-9]{9}[0-9]$'


class InvestmentBase(BaseModel):
    """Base schema for Investment (a position held in one account).

    Money and units are not part of the position: they come from its
    movements (``investment_logs``).
    """

    description: str = Field(..., min_length=1, max_length=500)
    date: DateType = Field(default_factory=DateType.today, description="Opening date")
    currency: CurrencyEnum = Field(...)
    dedup_hash: str = Field(..., min_length=64, max_length=64)
    account_id: int = Field(..., gt=0, json_schema_extra={"ui_type": "select", "relation": "account"})
    category_id: int = Field(..., gt=0, json_schema_extra={"ui_type": "select", "relation": "investment-category"})
    instrument_id: Optional[int] = Field(
        None,
        gt=0,
        json_schema_extra={"ui_type": "select", "relation": "instrument"},
    )


class InvestmentRead(InvestmentBase, AuditFields):
    """Response schema for Investment."""

    id: int
    parent_investment_id: int | None = None
    isin: str | None = None

    class Config:
        from_attributes = True


class InvestmentCreate(InvestmentBase):
    """Schema for creating Investment - dedup_hash is generated server-side."""

    dedup_hash: Optional[str] = Field(None, min_length=64, max_length=64)

    @field_validator('date', mode='before')
    @classmethod
    def parse_date_formats(cls, v: object) -> object:
        if not isinstance(v, str):
            return v
        for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%Y-%m-%d'):
            try:
                return datetime.strptime(v, fmt).date()
            except ValueError:
                continue
        return v


class InvestmentUpdate(BaseModel):
    """Schema for updating Investment - all fields optional."""

    description: Optional[str] = Field(None, min_length=1, max_length=500)
    date: Optional[DateType] = Field(None)
    currency: Optional[CurrencyEnum] = Field(None)
    dedup_hash: Optional[str] = Field(None, min_length=64, max_length=64)
    account_id: Optional[int] = Field(None, gt=0)
    category_id: Optional[int] = Field(None, gt=0)
    instrument_id: Optional[int] = Field(None, gt=0)


class InvestmentDelete(BaseModel):
    pass
