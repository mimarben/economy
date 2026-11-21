"""Schemas for Instrument."""
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator

from models.core.enums import CurrencyEnum
from models.investments.instrument_model import AssetClassEnum
from models.investments.instrument_identifier_model import IdentifierTypeEnum
from schemas.core.audit_schema import AuditFields


class InstrumentIdentifierIn(BaseModel):
    """Identifier attached to an instrument (inline in create payloads)."""

    identifier_type: str = Field(..., max_length=16)
    value: str = Field(..., min_length=1, max_length=64)
    exchange: Optional[str] = Field(None, max_length=16)
    provider: Optional[str] = Field(None, max_length=32)
    is_primary: bool = False

    @field_validator("identifier_type", "value", mode="before")
    @classmethod
    def normalize_identifier(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("exchange", mode="before")
    @classmethod
    def normalize_exchange(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) and value.strip() else None

    @field_validator("provider", mode="before")
    @classmethod
    def normalize_provider(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) and value.strip() else None

    @field_validator("identifier_type")
    @classmethod
    def validate_identifier_type(cls, value: str) -> str:
        try:
            IdentifierTypeEnum(value)
        except ValueError as error:
            raise ValueError("Invalid identifier type") from error
        return value


class InstrumentIdentifierOut(InstrumentIdentifierIn):
    id: int
    instrument_id: int

    class Config:
        from_attributes = True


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
    is_active: Optional[bool] = True


class InstrumentRead(InstrumentBase, AuditFields):
    """Response schema for Instrument."""
    id: int
    identifiers: List[InstrumentIdentifierOut] = Field(default=[])

    class Config:
        from_attributes = True


class InstrumentCreate(InstrumentBase):
    """Schema for creating Instrument (identifiers optional, same transaction)."""
    identifiers: List[InstrumentIdentifierIn] = Field(
        default=[], description="ISIN/TICKER/... identifiers to attach on creation"
    )


class InstrumentUpdate(BaseModel):
    """Schema for updating Instrument - all fields optional."""

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=1000)
    issuer: Optional[str] = Field(None, max_length=255)
    asset_class: Optional[AssetClassEnum] = None
    category_id: Optional[int] = Field(None, gt=0, description="Reference to investments_categories")
    instrument_type: Optional[str] = Field(None, max_length=32)
    currency: Optional[CurrencyEnum] = None
    is_active: Optional[bool] = None
