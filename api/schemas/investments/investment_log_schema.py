from typing import Optional
from datetime import date as DateType, datetime

from decimal import Decimal
from pydantic import BaseModel, Field, field_validator
from models.core.enums import ActionEnum
from models.investments.investment_log_model import LogOriginEnum
from schemas.core.audit_schema import AuditFields


class InvestmentLogBase(BaseModel):
    """One movement or valuation of a position.

    Per action the user enters:
    - buy / sell: quantity, price_per_unit, optional fees
      → invested_amount = quantity × price_per_unit + fees (auto-calculated)
      When the bank charges a different total, set invested_amount directly.
    - transfer: quantity (positive = in, negative = out), optional price_per_unit
    - deposit: invested_amount (contribution to a managed portfolio, no units)
    - dividend / fee: invested_amount (no units)
    - hold: current_value (bank valuation), optional quantity and price_per_unit

    ``invested_amount`` is the entered total or the calculated trade total.
    The calculated sale total is not necessarily the net proceeds.
    ``current_value`` is ONLY for the ``hold`` action (bank statement valuation).
    """

    date: DateType = Field(default_factory=DateType.today)
    action: ActionEnum = Field(...)
    investment_id: int = Field(..., gt=0, json_schema_extra={"ui_type": "select", "relation": "investment"})
    source_account_id: Optional[int] = Field(
        None, gt=0, json_schema_extra={"ui_type": "select", "relation": "account"}
    )
    investment_instrument_id: Optional[int] = Field(
        None, gt=0,
        json_schema_extra={"ui_type": "select", "relation": "investment-instrument"},
    )
    quantity: Optional[Decimal] = Field(None, description="Units of this movement (signed for transfer)")
    price_per_unit: Optional[Decimal] = Field(None, gt=0, description="Price per unit")
    fees: Optional[Decimal] = Field(None, ge=0, description="Commission charged by the bank")
    invested_amount: Optional[Decimal] = Field(
        None, gt=0, description="Trade total; auto-calculated with fees added when omitted"
    )
    current_value: Optional[Decimal] = Field(
        None, gt=0, description="Bank valuation — ONLY for the 'hold' action"
    )
    note: Optional[str] = Field(None)
    origin: LogOriginEnum = Field(
        LogOriginEnum.MANUAL, description="manual | provider"
    )
    currency: Optional[str] = Field(None, min_length=3, max_length=8)
    external_ref: Optional[str] = Field(None, max_length=255)


class InvestmentLogRead(InvestmentLogBase, AuditFields):
    """Response schema for InvestmentLog."""

    id: int
    source_account_id: int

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


class InvestmentTransferCreate(BaseModel):
    date: DateType
    source_leg_id: int = Field(..., gt=0)
    target_leg_id: int = Field(..., gt=0)
    source_quantity: Decimal = Field(..., gt=0, lt=10000000000, decimal_places=8)
    target_quantity: Decimal = Field(..., gt=0, lt=10000000000, decimal_places=8)
    note: Optional[str] = None


class InvestmentLogUpdate(BaseModel):
    """Schema for updating InvestmentLog - all fields optional."""

    date: Optional[DateType] = Field(None)
    action: Optional[ActionEnum] = Field(None)
    quantity: Optional[Decimal] = Field(None)
    price_per_unit: Optional[Decimal] = Field(None, gt=0)
    fees: Optional[Decimal] = Field(None, ge=0)
    invested_amount: Optional[Decimal] = Field(None, gt=0)
    current_value: Optional[Decimal] = Field(None, gt=0)
    note: Optional[str] = Field(None)
    origin: Optional[LogOriginEnum] = Field(None)
    currency: Optional[str] = Field(None, min_length=3, max_length=8)
    investment_id: Optional[int] = Field(None, gt=0)
    source_account_id: Optional[int] = Field(None, gt=0)
    investment_instrument_id: Optional[int] = Field(None, gt=0)


class InvestmentLogDelete(BaseModel):
    pass
