from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from models.core.enums import AccountWealthTypeEnum, CurrencyEnum
from repositories.finance.account_repository import AccountRepository
from repositories.savings.saving_repository import SavingRepository
from schemas.summaries.summary_schema import (
    WealthAccount,
    WealthOwner,
    WealthSummaryResponse,
    WealthTotals,
)
from services.investments.position_service import PositionService


ZERO = Decimal("0")


class WealthSummaryService:
    def __init__(self, db: Session):
        self.db = db
        self.account_repository = AccountRepository(db)
        self.saving_repository = SavingRepository(db)
        self.position_service = PositionService(db)

    def get_summary(self, user_id: int | None = None) -> WealthSummaryResponse:
        accounts = self.account_repository.get_for_wealth(user_id)
        account_ids = {account.id for account in accounts}
        account_rows: list[WealthAccount] = []
        owners = defaultdict(lambda: {
            "account_count": 0,
            "cash": ZERO,
            "deposits": ZERO,
            "investments": ZERO,
            "known_capital": ZERO,
            "investment_items": 0,
            "unreconciled_accounts": 0,
            "unvalued_positions": 0,
        })

        deposits_by_account: dict[int, Decimal] = defaultdict(lambda: ZERO)
        for saving in self.saving_repository.active_term_deposits(account_ids):
            if saving.currency == CurrencyEnum.EUR:
                deposits_by_account[saving.account_id] += Decimal(str(saving.amount))

        investments_by_account: dict[int, Decimal] = defaultdict(lambda: ZERO)
        investment_items_by_account: dict[int, int] = defaultdict(int)
        unvalued_by_account: dict[int, int] = defaultdict(int)
        position_list = self.position_service.list_positions(user_id=user_id)
        for position in position_list.positions:
            if position.parent_investment_id is not None:
                continue
            if position.account_id not in account_ids:
                continue
            if position.position_status != "ACTIVE":
                continue
            investment_items_by_account[position.account_id] += 1
            if position.currency == CurrencyEnum.EUR and position.value is not None:
                investments_by_account[position.account_id] += Decimal(str(position.value))
            else:
                unvalued_by_account[position.account_id] += 1

        for account in accounts:
            account_users = sorted(account.users, key=lambda item: item.id)
            user_ids = [user.id for user in account_users]
            owner_names = [
                f"{user.name} {user.surname1}".strip()
                for user in account_users
            ]
            owner_key = ",".join(str(user_id) for user_id in user_ids) or "unassigned"
            owner_name = " + ".join(owner_names) or "Sin propietario"
            currency = (
                account.currency.value
                if hasattr(account.currency, "value")
                else str(account.currency)
            )
            wealth_type = (
                account.wealth_type.value
                if hasattr(account.wealth_type, "value")
                else str(account.wealth_type or "bank")
            )
            cash = (
                Decimal(str(account.balance))
                if account.balance_reconciled
                and account.balance is not None
                and currency == "EUR"
                and wealth_type != AccountWealthTypeEnum.INVESTMENT.value
                else None
            )
            deposits = deposits_by_account[account.id]
            investments = investments_by_account[account.id]
            known_capital = (
                (cash or ZERO)
                + deposits
                + investments
            )
            unvalued = unvalued_by_account[account.id]
            account_rows.append(WealthAccount(
                account_id=account.id,
                account_name=account.name,
                currency=currency,
                owners=owner_name,
                owner_ids=user_ids,
                owner_names=owner_names,
                wealth_type=wealth_type,
                cash=cash,
                cash_reconciled=bool(account.balance_reconciled),
                deposits=deposits,
                investments=investments,
                known_capital=known_capital,
                investment_items=investment_items_by_account[account.id],
                unvalued_positions=unvalued,
            ))

            bucket = owners[(owner_key, owner_name)]
            bucket["account_count"] += 1
            bucket["cash"] += cash or ZERO
            bucket["deposits"] += deposits
            bucket["investments"] += investments
            bucket["known_capital"] += known_capital
            bucket["investment_items"] += investment_items_by_account[account.id]
            bucket["unreconciled_accounts"] += int(not account.balance_reconciled)
            bucket["unvalued_positions"] += unvalued

        owner_rows = [
            WealthOwner(
                owner_key=key[0],
                owner_name=key[1],
                **values,
            )
            for key, values in owners.items()
        ]
        owner_rows.sort(key=lambda item: item.known_capital, reverse=True)
        totals = WealthTotals(
            cash=sum((row.cash or ZERO for row in account_rows), ZERO),
            deposits=sum((row.deposits for row in account_rows), ZERO),
            investments=sum((row.investments for row in account_rows), ZERO),
            known_capital=sum((row.known_capital for row in account_rows), ZERO),
            investment_items=sum(investment_items_by_account.values()),
            unreconciled_accounts=sum(
                int(not account.balance_reconciled)
                for account in accounts
            ),
            unvalued_positions=sum(unvalued_by_account.values()),
        )
        return WealthSummaryResponse(
            generated_at=datetime.now(UTC).replace(tzinfo=None),
            totals=totals,
            owners=owner_rows,
            accounts=account_rows,
        )
