from datetime import date
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel

from schemas.core.audit_schema import AuditFields


class AccountBalanceLogRead(AuditFields):
    id: int
    date: date
    balance_before: Optional[Decimal] = None
    amount: Decimal
    balance_after: Decimal
    source: str
    reference_id: Optional[int] = None
    note: Optional[str] = None
    account_id: int

    class Config:
        from_attributes = True
