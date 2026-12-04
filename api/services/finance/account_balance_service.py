from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from models import Account, AccountBalanceLog
from repositories.finance.account_balance_log_repository import (
    AccountBalanceLogRepository,
)
from schemas.finance.account_balance_log_schema import AccountBalanceLogRead


class AccountBalanceService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = AccountBalanceLogRepository(db)

    def record(
        self,
        account: Account,
        balance_before: Decimal | None,
        effective_date: date,
        source: str,
        note: str | None = None,
        reference_id: int | None = None,
    ) -> AccountBalanceLogRead:
        balance_after = Decimal(str(account.balance))
        before = (
            Decimal(str(balance_before))
            if balance_before is not None
            else None
        )
        amount = balance_after - (before or Decimal("0"))
        log = self.repository.create(AccountBalanceLog(
            date=effective_date,
            balance_before=before,
            amount=amount,
            balance_after=balance_after,
            source=source,
            note=note,
            reference_id=reference_id,
            account_id=account.id,
        ))
        return AccountBalanceLogRead.model_validate(log)

    def history(self, account_id: int) -> list[AccountBalanceLogRead]:
        return [
            AccountBalanceLogRead.model_validate(log)
            for log in self.repository.by_account(account_id)
        ]
