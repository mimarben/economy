"""Schemas for Instrument."""
from typing import Optional
from pydantic import BaseModel, Field, field_validator

from models.core.enums import CurrencyEnum
from models.investments.instrument_model import AssetClassEnum
from schemas.core.audit_schema import AuditFields
from schemas.investments.investment_schema import ISIN_PATTERN


def _normalize_isin(value: object) -> object:
    """Trim, strip inner spaces and uppercase so 'ie00b83yjg36 ' is stored as IE00B83YJG36."""
    if isinstance(value, str):
        normalized = "".join(value.split()).upper()
        return normalized if normalized else None
    return value


class InstrumentBase(BaseModel):
    """Base schema for Instrument aligned with ORM model."""

    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=1000)
    issuer: Optional[str] = Field(None, max_length=255)
    asset_class: AssetClassEnum
    category_id: Optional[int] = Field(
        None, gt=0, description="Optional reference to investments_categories",
        json_schema_extra={"ui_type": "select", "relation": "investment-category"},
    )
    instrument_type: Optional[str] = Field(None, max_length=32)
    currency: CurrencyEnum
    isin: Optional[str] = Field(
        None,
        min_length=12,
        max_length=12,
        pattern=ISIN_PATTERN,
        description="ISIN of the fund/ETF (unique among active instruments)",
    )
    is_active: Optional[bool] = True

    @field_validator("isin", mode="before")
    @classmethod
    def normalize_isin(cls, value: object) -> object:
        return _normalize_isin(value)


class InstrumentRead(InstrumentBase, AuditFields):
    """Response schema for Instrument."""

    id: int

    class Config:
        from_attributes = True


class InstrumentCreate(InstrumentBase):
    """Schema for creating Instrument."""


class InstrumentUpdate(BaseModel):
    """Schema for updating Instrument - all fields optional."""

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=1000)
    issuer: Optional[str] = Field(None, max_length=255)
    asset_class: Optional[AssetClassEnum] = None
    category_id: Optional[int] = Field(None, gt=0, description="Reference to investments_categories")
    instrument_type: Optional[str] = Field(None, max_length=32)
    currency: Optional[CurrencyEnum] = None
    isin: Optional[str] = Field(
        None,
        min_length=12,
        max_length=12,
        pattern=ISIN_PATTERN,
        description="ISIN of the fund/ETF (unique among active instruments)",
    )
    is_active: Optional[bool] = None

    @field_validator("isin", mode="before")
    @classmethod
    def normalize_isin(cls, value: object) -> object:
        return _normalize_isin(value)
