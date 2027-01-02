from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from models import Account, AccountBalanceLog
from repositories.finance.account_balance_log_repository import (
    AccountBalanceLogRepository,
)
from schemas.finance.account_balance_log_schema import AccountBalanceLogRead
from repositories.finance.account_repository import AccountRepository
from repositories.expenses.expense_repository import ExpenseRepository
from repositories.incomes.income_repository import IncomeRepository
from repositories.finance.transfer_repository import TransferRepository
from repositories.investments.investment_log_repository import InvestmentLogRepository
from repositories.savings.saving_repository import SavingRepository


# Only these sources define a balance baseline. Individual transactions and
# deposit operations remain in their domain tables.
CHECKPOINT_SOURCES = {
    "opening_balance",
    "manual_adjustment",
    "statement_balance",
}


class AccountBalanceService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = AccountBalanceLogRepository(db)
        self.account_repository = AccountRepository(db)
        self.expense_repository = ExpenseRepository(db)
        self.income_repository = IncomeRepository(db)
        self.saving_repository = SavingRepository(db)
        self.investment_log_repository = InvestmentLogRepository(db)
        self.transfer_repository = TransferRepository(db)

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

    def recalculate_many(
        self,
        account_ids: set[int] | list[int],
        forced_expense_ids: set[int] | None = None,
        forced_income_ids: set[int] | None = None,
    ) -> dict[int, Decimal | None]:
        accounts = self.account_repository.lock_by_ids(set(account_ids))
        forced_expense_ids = forced_expense_ids or set()
        forced_income_ids = forced_income_ids or set()
        result: dict[int, Decimal | None] = {}
        for account_id in sorted(accounts):
            account = accounts[account_id]
            if not account.balance_reconciled:
                result[account_id] = account.balance
                continue

            checkpoint = self.repository.latest_checkpoint(
                account_id,
                CHECKPOINT_SOURCES,
            )
            if checkpoint is None:
                raise ValueError(f"ACCOUNT_BALANCE_CHECKPOINT_REQUIRED:{account_id}")

            incomes = self.income_repository.total_after_checkpoint(
                account_id,
                checkpoint.date,
                checkpoint.created_at,
                forced_income_ids,
            )
            incomes += self.income_repository.total_forced_after_checkpoint(
                account_id,
                checkpoint.date,
                forced_income_ids,
            )
            expenses = self.expense_repository.total_after_checkpoint(
                account_id,
                checkpoint.date,
                checkpoint.created_at,
                forced_expense_ids,
            )
            expenses += self.expense_repository.total_forced_after_checkpoint(
                account_id,
                checkpoint.date,
                forced_expense_ids,
            )
            savings = self.saving_repository.by_account_including_deleted(
                account_id,
            )
            savings_cash_effects = self._term_deposit_effects_after(
                savings,
                checkpoint.date,
                checkpoint.created_at,
            )
            # Investment cash effects: buys/deposits/fees → cash out,
            # sells/dividends/interest/withdrawals → cash in.
            investment_effects = (
                self.investment_log_repository.cash_effects_after_checkpoint(
                    account_id,
                    checkpoint.date,
                    checkpoint.created_at,
                )
            )
            # Transfers: amounts sent OUT (from_account_id) reduce the balance,
            # amounts received (to_account_id) increase it.
            transfers_out = self.transfer_repository.total_sent_after_checkpoint(
                account_id, checkpoint.date, checkpoint.created_at,
            )
            transfers_in = self.transfer_repository.total_received_after_checkpoint(
                account_id, checkpoint.date, checkpoint.created_at,
            )
            account.balance = (
                Decimal(str(checkpoint.balance_after))
                + incomes
                - expenses
                + savings_cash_effects
                + investment_effects
                - transfers_out
                + transfers_in
            )
            result[account_id] = account.balance

        self.db.flush()
        return result

    def recalculate(self, account_id: int) -> Decimal | None:
        return self.recalculate_many({account_id}).get(account_id)

    def validate_checkpoint_date(self, account_id: int, effective_date: date) -> None:
        latest = self.repository.latest_checkpoint(
            account_id,
            CHECKPOINT_SOURCES,
        )
        if latest is not None and effective_date < latest.date:
            raise ValueError("BALANCE_DATE_BEFORE_LATEST_CHECKPOINT")

    @staticmethod
    def _term_deposit_effects_after(
        savings,
        checkpoint_date: date,
        checkpoint_created_at,
    ) -> Decimal:
        effect = Decimal("0")
        for saving in savings:
            if not saving.is_term_deposit:
                continue

            principal = Decimal(str(saving.amount))
            opening_after_checkpoint = (
                saving.date > checkpoint_date
                or (
                    saving.date == checkpoint_date
                    and saving.created_at >= checkpoint_created_at
                )
            )
            if opening_after_checkpoint:
                effect -= principal

            if (
                saving.status == "matured"
                and saving.maturity_date is not None
            ):
                maturity_after_checkpoint = (
                    saving.maturity_date > checkpoint_date
                    or (
                        saving.maturity_date == checkpoint_date
                        and saving.settled_at is not None
                        and saving.settled_at >= checkpoint_created_at
                    )
                )
                if maturity_after_checkpoint:
                    effect += Decimal(str(saving.maturity_amount or principal))

            if (
                saving.status == "active"
                and saving.deleted_at is not None
                and (
                    saving.deleted_at.date() > checkpoint_date
                    or saving.deleted_at >= checkpoint_created_at
                )
            ):
                effect += principal
        return effect
