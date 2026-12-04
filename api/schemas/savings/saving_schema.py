from typing import Optional
from datetime import date as DateType, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from models.core.enums import CurrencyEnum, SavingStatusEnum
from schemas.core.audit_schema import AuditFields
from services.savings.saving_calculator import add_months


class SavingBase(BaseModel):
    """Base schema for Saving aligned with ORM model."""

    description: str = Field(..., min_length=1, max_length=500)
    amount: Decimal = Field(..., gt=0)
    date: DateType = Field(...)
    currency: CurrencyEnum
    account_id: int = Field(..., gt=0, json_schema_extra={"ui_type": "select", "relation": "account"})
    is_term_deposit: bool = Field(default=False)
    term_months: Optional[int] = Field(None, ge=1, le=120)
    maturity_date: Optional[DateType] = None
    annual_interest_rate: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    tax_rate: Decimal = Field(default=Decimal("19"), ge=0, le=100)

    @model_validator(mode="after")
    def validate_term_deposit(self):
        if not self.is_term_deposit:
            return self
        if self.maturity_date is None and self.term_months is None:
            raise ValueError("term_months or maturity_date is required")
        if self.maturity_date is None:
            assert self.term_months is not None
            self.maturity_date = add_months(self.date, self.term_months)
        if self.maturity_date <= self.date:
            raise ValueError("maturity_date must be after date")
        return self


class SavingRead(SavingBase, AuditFields):
    """Response schema for Saving."""
    id: int
    gross_interest: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    net_interest: Optional[Decimal] = None
    maturity_amount: Optional[Decimal] = None
    status: SavingStatusEnum = SavingStatusEnum.ACTIVE
    settled_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class SavingCreate(SavingBase):
    """Schema for creating Saving."""


class SavingUpdate(BaseModel):
    """Schema for updating Saving - all fields optional."""

    description: Optional[str] = Field(None, min_length=1, max_length=500)
    amount: Optional[Decimal] = Field(None, gt=0)
    date: Optional[DateType] = Field(None)
    currency: Optional[CurrencyEnum] = None
    account_id: Optional[int] = Field(None, gt=0)
    is_term_deposit: Optional[bool] = None
    term_months: Optional[int] = Field(None, ge=1, le=120)
    maturity_date: Optional[DateType] = None
    annual_interest_rate: Optional[Decimal] = Field(None, ge=0, le=100)
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=100)


class SavingDelete(BaseModel):
    pass
