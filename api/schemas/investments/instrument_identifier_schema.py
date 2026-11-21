"""Schemas for InstrumentIdentifier."""
from typing import Optional
from pydantic import BaseModel, Field, field_validator

from models.investments.instrument_identifier_model import IdentifierTypeEnum
from schemas.core.audit_schema import AuditFields


class InstrumentIdentifierBase(BaseModel):
    """Base schema for InstrumentIdentifier aligned with ORM model."""

    instrument_id: int = Field(..., gt=0, json_schema_extra={"ui_type": "select", "relation": "instrument"})
    identifier_type: str = Field(..., max_length=16)
    value: str = Field(..., min_length=1, max_length=64)
    exchange: Optional[str] = Field(None, max_length=16)
    provider: Optional[str] = Field(None, max_length=32)
    is_primary: Optional[bool] = False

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


class InstrumentIdentifierRead(InstrumentIdentifierBase, AuditFields):
    """Response schema for InstrumentIdentifier."""
    id: int

    class Config:
        from_attributes = True


class InstrumentIdentifierCreate(InstrumentIdentifierBase):
    """Schema for creating InstrumentIdentifier."""
    pass


class InstrumentIdentifierUpdate(BaseModel):
    """Schema for updating InstrumentIdentifier - all fields optional."""

    instrument_id: Optional[int] = Field(None, gt=0)
    identifier_type: Optional[str] = Field(None, max_length=16)
    value: Optional[str] = Field(None, min_length=1, max_length=64)
    exchange: Optional[str] = Field(None, max_length=16)
    provider: Optional[str] = Field(None, max_length=32)
    is_primary: Optional[bool] = None

    @field_validator("identifier_type", "value", mode="before")
    @classmethod
    def normalize_identifier(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("exchange", mode="before")
    @classmethod
    def normalize_updated_exchange(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) and value.strip() else value

    @field_validator("provider", mode="before")
    @classmethod
    def normalize_updated_provider(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) and value.strip() else value

    @field_validator("identifier_type")
    @classmethod
    def validate_identifier_type(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                IdentifierTypeEnum(value)
            except ValueError as error:
                raise ValueError("Invalid identifier type") from error
        return value
