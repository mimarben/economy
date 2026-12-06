from __future__ import annotations
from datetime import date as DateType
from typing import List, Optional
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator

from models.core.enums import AccountWealthTypeEnum, CurrencyEnum
from schemas.core.audit_schema import AuditFields
from schemas.cards.card_schema import CardRead
from schemas.users.user_schema import UserRead, UserCompact

class AccountBase(BaseModel):
    name: str
    description: Optional[str] = None
    iban: Optional[str] = None
    currency: CurrencyEnum = Field(...)
    balance: Optional[Decimal] = Field(
        default=None,
        max_digits=20,
        decimal_places=10
    )
    active: bool = Field(default=True)
    wealth_type: AccountWealthTypeEnum = Field(
        default=AccountWealthTypeEnum.BANK,
    )
    bank_id: int = Field(..., gt=0, json_schema_extra={"ui_type": "select", "relation": "bank"})
    import_origin_id: Optional[int] = Field(None, gt=0, json_schema_extra={"ui_type": "select", "relation": "import-origin"})
    import_profile_id: Optional[int] = Field(None, gt=0, json_schema_extra={"ui_type": "select", "relation": "import-profile"})
    
    @field_validator("balance")
    @classmethod
    def validate_balance(cls, v):
        return v  # no restrinjas (puede ser negativo en cuentas reales)

    @field_validator("iban")
    @classmethod
    def validate_iban(cls, v):
        if v and len(v.replace(" ", "")) < 15:
            raise ValueError("Invalid IBAN")
        return v

class AccountRead(AccountBase, AuditFields):
    id: int
    balance_reconciled: bool = False
    cards: List[CardRead] = Field(default_factory=list)
    users: List[UserCompact] = Field(default_factory=list)
    class Config:
        from_attributes = True


class AccountCreate(AccountBase):
    initial_balance: Decimal = Field(default=0, max_digits=20, decimal_places=10)
    balance_date: DateType = Field(default_factory=DateType.today)
    balance_note: Optional[str] = Field(None, max_length=500)
    user_ids: List[int] = Field(..., min_length=1, json_schema_extra={"ui_type": "multi-select", "relation": "user"})


class AccountUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    iban: Optional[str] = None
    currency: Optional[CurrencyEnum] = None
    balance: Optional[Decimal] = None
    active: Optional[bool] = None
    wealth_type: Optional[AccountWealthTypeEnum] = None
    bank_id: Optional[int] = Field(None, gt=0)
    import_origin_id: Optional[int] = Field(None, gt=0)
    import_profile_id: Optional[int] = Field(None, gt=0)
    user_ids: Optional[List[int]] = Field(None, json_schema_extra={"ui_type": "multi-select", "relation": "user"})
    balance_date: Optional[DateType] = None
    balance_note: Optional[str] = Field(None, max_length=500)


class AccountReconcile(BaseModel):
    balance: Decimal = Field(..., max_digits=20, decimal_places=10)
    balance_date: DateType = Field(default_factory=DateType.today)
    balance_note: Optional[str] = Field(None, max_length=500)


class AccountCompact(BaseModel):
    id: int
    name: str

    model_config = ConfigDict(from_attributes=True)
# Rebuild to resolve forward references
AccountRead.model_rebuild()
UserRead.model_rebuild(_types_namespace={'AccountCompact': AccountCompact})
