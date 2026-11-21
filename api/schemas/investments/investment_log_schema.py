from typing import Optional
from datetime import date as DateType, datetime

from decimal import Decimal
from pydantic import BaseModel, Field, field_validator
from models.core.enums import ActionEnum
from models.investments.investment_log_model import LogOriginEnum
from schemas.core.audit_schema import AuditFields


class InvestmentLogBase(BaseModel):
    """Base schema for InvestmentLog aligned with ORM model."""

    date: DateType = Field(...)
    current_value: Optional[Decimal] = Field(None, gt=0)
    price_per_unit: Optional[Decimal] = Field(None, gt=0)
    quantity: Optional[Decimal] = Field(None)
    action: ActionEnum = Field(...)
    note: Optional[str] = Field(None)
    invested_amount: Optional[Decimal] = Field(
        None, gt=0, description="Money contributed (buy/deposit actions)"
    )
    origin: LogOriginEnum = Field(
        LogOriginEnum.MANUAL, description="manual | provider"
    )
    currency: Optional[str] = Field(None, min_length=3, max_length=8)
    investment_id: int = Field(..., gt=0, json_schema_extra={"ui_type": "select", "relation": "investment"})


class InvestmentLogRead(InvestmentLogBase, AuditFields):
    """Response schema for InvestmentLog."""
    id: int

    class Config:
        from_attributes = True


class InvestmentLogCreate(InvestmentLogBase):
    """Schema for creating InvestmentLog."""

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


class InvestmentLogUpdate(BaseModel):
    """Schema for updating InvestmentLog - all fields optional."""

    date: Optional[DateType] = Field(None)
    current_value: Optional[Decimal] = Field(None, gt=0)
    price_per_unit: Optional[Decimal] = Field(None, gt=0)
    quantity: Optional[Decimal] = Field(None)
    action: Optional[ActionEnum] = Field(None)
    note: Optional[str] = Field(None)
    invested_amount: Optional[Decimal] = Field(None, gt=0)
    origin: Optional[LogOriginEnum] = Field(None)
    currency: Optional[str] = Field(None, min_length=3, max_length=8)
    investment_id: Optional[int] = Field(None, gt=0)


class InvestmentLogDelete(BaseModel):
    pass
