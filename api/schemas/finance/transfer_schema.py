"""Schemas for Transfer."""
from typing import Optional
from datetime import date as DateType
from decimal import Decimal

from pydantic import BaseModel, Field

from schemas.core.audit_schema import AuditFields


class TransferBase(BaseModel):
    """Base schema for Transfer."""

    date: DateType
    amount: Decimal = Field(..., gt=0, decimal_places=2)
    description: Optional[str] = Field(None, max_length=500)
    from_account_id: int = Field(
        ..., gt=0,
        json_schema_extra={"ui_type": "select", "relation": "account"},
    )
    to_account_id: int = Field(
        ..., gt=0,
        json_schema_extra={"ui_type": "select", "relation": "account"},
    )


class TransferCreate(TransferBase):
    """Schema for creating a Transfer."""


class TransferRead(TransferBase, AuditFields):
    """Response schema for Transfer."""

    id: int

    class Config:
        from_attributes = True


class TransferUpdate(BaseModel):
    """Schema for updating a Transfer - all fields optional."""

    date: Optional[DateType] = None
    amount: Optional[Decimal] = Field(None, gt=0)
    description: Optional[str] = Field(None, max_length=500)
    from_account_id: Optional[int] = Field(None, gt=0)
    to_account_id: Optional[int] = Field(None, gt=0)