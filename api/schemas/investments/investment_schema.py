from typing import Optional
from datetime import date as DateType, datetime
from decimal import Decimal
from pydantic import BaseModel, Field, field_validator
from models.core.enums import CurrencyEnum
from schemas.core.audit_schema import AuditFields

ISIN_PATTERN = r'^[A-Z]{2}[A-Z0-9]{9}[0-9]$'


class InvestmentBase(BaseModel):
    description: str = Field(..., min_length=1, max_length=500)
    date: DateType = Field(default_factory=DateType.today, description="Opening date")
    currency: CurrencyEnum = Field(...)
    dedup_hash: str = Field(..., min_length=64, max_length=64)
    account_id: int = Field(..., gt=0, json_schema_extra={"ui_type": "select", "relation": "account"})
    category_id: int = Field(..., gt=0, json_schema_extra={"ui_type": "select", "relation": "investment-category"})


class InvestmentRead(InvestmentBase, AuditFields):
    id: int
    parent_investment_id: int | None = None

    class Config:
        from_attributes = True


class InvestmentCreate(InvestmentBase):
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
    description: Optional[str] = Field(None, min_length=1, max_length=500)
    date: Optional[DateType] = Field(None)
    currency: Optional[CurrencyEnum] = Field(None)
    dedup_hash: Optional[str] = Field(None, min_length=64, max_length=64)
    account_id: Optional[int] = Field(None, gt=0)
    category_id: Optional[int] = Field(None, gt=0)


class InvestmentDelete(BaseModel):
    pass