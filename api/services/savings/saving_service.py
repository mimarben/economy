"""Service for Saving implementing CRUD operations."""
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from db.database import atomic
from models import Account, Saving
from repositories.finance.account_repository import AccountRepository
from repositories.savings.saving_repository import SavingRepository
from schemas.savings.saving_schema import SavingCreate, SavingRead, SavingUpdate
from services.core.base_service import BaseService
from services.finance.account_balance_service import AccountBalanceService
from services.savings.saving_calculator import add_months, calculate_deposit


class SavingService(BaseService[Saving, SavingRead, SavingCreate, SavingUpdate]):
    """Service for Saving domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=Saving,
            repository=SavingRepository(db),
            read_schema=SavingRead
        )
        self.account_repository = AccountRepository(db)
        self.balance_service = AccountBalanceService(db)

    def create(self, data: SavingCreate) -> SavingRead:
        with atomic(self.db):
            account = self._get_account_for_update(data.account_id)
            values = data.model_dump()
            saving = None
            if data.is_term_deposit:
                self._validate_account_transfer(account, data.currency, data.amount)
                values.update(
                    self._deposit_values(
                        data.date,
                        data.maturity_date,
                        data.amount,
                        data.annual_interest_rate,
                        data.tax_rate,
                    )
                )
                saving = self.repository.create(Saving(**values))
                balance_before = Decimal(str(account.balance))
                self._move_from_account(account, data.amount)
                self.balance_service.record(
                    account,
                    balance_before,
                    data.date,
                    "term_deposit_open",
                    f"Apertura de {data.description}",
                    saving.id,
                )
            else:
                values.update(
                    term_months=None,
                    maturity_date=None,
                    annual_interest_rate=Decimal("0"),
                    tax_rate=Decimal("19"),
                    gross_interest=None,
                    tax_amount=None,
                    net_interest=None,
                    maturity_amount=None,
                )

            if saving is None:
                saving = self.repository.create(Saving(**values))
            self.db.refresh(saving)
            return self.read_schema.model_validate(saving)

    def update(self, id: int, data: SavingUpdate) -> SavingRead | None:
        with atomic(self.db):
            saving = self.repository.get_by_id(id)
            if saving is None:
                return None

            changes = data.model_dump(exclude_unset=True)
            changed_immutable = {
                key
                for key in {"amount", "account_id", "currency", "is_term_deposit"}
                if key in changes and changes[key] != getattr(saving, key)
            }
            if saving.is_term_deposit and changed_immutable:
                raise ValueError("TERM_DEPOSIT_FINANCIAL_FIELDS_CANNOT_CHANGE")
            if (
                not saving.is_term_deposit
                and changes.get("is_term_deposit") is True
            ):
                raise ValueError("TERM_DEPOSIT_STATUS_CANNOT_CHANGE")
            if saving.status == "matured":
                financial_changes = {
                    "date",
                    "term_months",
                    "maturity_date",
                    "annual_interest_rate",
                    "tax_rate",
                }
                if any(
                    key in changes and changes[key] != getattr(saving, key)
                    for key in financial_changes
                ):
                    raise ValueError("MATURED_DEPOSIT_CANNOT_CHANGE")

            for key, value in changes.items():
                setattr(saving, key, value)

            if saving.is_term_deposit:
                if saving.term_months is not None and changes.get("maturity_date") is None:
                    saving.maturity_date = add_months(saving.date, saving.term_months)
                if saving.maturity_date is None or saving.maturity_date <= saving.date:
                    raise ValueError("MATURITY_DATE_MUST_BE_AFTER_OPENING_DATE")
                values = self._deposit_values(
                    saving.date,
                    saving.maturity_date,
                    Decimal(str(saving.amount)),
                    Decimal(str(saving.annual_interest_rate)),
                    Decimal(str(saving.tax_rate)),
                )
                for key, value in values.items():
                    setattr(saving, key, value)
            else:
                saving.term_months = None
                saving.maturity_date = None
                saving.annual_interest_rate = Decimal("0")
                saving.tax_rate = Decimal("19")
                saving.gross_interest = None
                saving.tax_amount = None
                saving.net_interest = None
                saving.maturity_amount = None

            self.db.flush()
            self.db.refresh(saving)
            return self.read_schema.model_validate(saving)

    def delete(self, id: int) -> bool:
        with atomic(self.db):
            saving = self.repository.lock_by_ids({id}).get(id)
            if saving is None:
                return False
            if saving.is_term_deposit and saving.status == "active":
                account = self._get_account_for_update(saving.account_id)
                balance_before = Decimal(str(account.balance))
                self._move_to_account(account, Decimal(str(saving.amount)))
                self.balance_service.record(
                    account,
                    balance_before,
                    date.today(),
                    "term_deposit_cancel",
                    f"Cancelación de {saving.description}",
                    saving.id,
                )
            return self.repository.delete(id)

    def get_all(self, page: int = 1, per_page: int = 50) -> list[SavingRead]:
        self.process_matured()
        return super().get_all(page, per_page)

    def get_by_id(self, id: int) -> SavingRead | None:
        self.process_matured()
        return super().get_by_id(id)

    def process_matured(self, today: date | None = None) -> list[int]:
        cutoff = today or datetime.now(ZoneInfo("Europe/Madrid")).date()
        with atomic(self.db):
            matured = self.repository.matured_for_update(cutoff)
            if not matured:
                return []

            accounts = self.account_repository.lock_by_ids(
                {saving.account_id for saving in matured}
            )
            settled_ids: list[int] = []
            for saving in matured:
                account = accounts.get(saving.account_id)
                if account is None:
                    raise ValueError("ACCOUNT_NOT_FOUND")
                values = self._deposit_values(
                    saving.date,
                    saving.maturity_date,
                    Decimal(str(saving.amount)),
                    Decimal(str(saving.annual_interest_rate)),
                    Decimal(str(saving.tax_rate)),
                )
                for key, value in values.items():
                    setattr(saving, key, value)
                balance_before = Decimal(str(account.balance))
                self._move_to_account(account, values["maturity_amount"])
                self.balance_service.record(
                    account,
                    balance_before,
                    saving.maturity_date,
                    "term_deposit_maturity",
                    f"Vencimiento de {saving.description}",
                    saving.id,
                )
                saving.status = "matured"
                saving.settled_at = datetime.now(UTC).replace(tzinfo=None)
                settled_ids.append(saving.id)
            self.db.flush()
            return settled_ids

    def _get_account_for_update(self, account_id: int) -> Account:
        account = self.account_repository.lock_by_ids({account_id}).get(account_id)
        if account is None:
            raise ValueError("ACCOUNT_NOT_FOUND")
        return account

    @staticmethod
    def _validate_account_transfer(account: Account, currency, amount: Decimal) -> None:
        if account.currency != currency:
            raise ValueError("ACCOUNT_CURRENCY_DOES_NOT_MATCH_SAVING")
        if account.balance is None:
            raise ValueError("ACCOUNT_BALANCE_REQUIRED")
        if Decimal(str(account.balance)) < Decimal(str(amount)):
            raise ValueError("INSUFFICIENT_ACCOUNT_BALANCE")

    @staticmethod
    def _move_from_account(account: Account, amount: Decimal) -> None:
        account.balance = Decimal(str(account.balance)) - Decimal(str(amount))

    @staticmethod
    def _move_to_account(account: Account, amount: Decimal) -> None:
        if account.balance is None:
            raise ValueError("ACCOUNT_BALANCE_REQUIRED")
        account.balance = Decimal(str(account.balance)) + Decimal(str(amount))

    @staticmethod
    def _deposit_values(
        opening_date: date,
        maturity_date: date | None,
        principal: Decimal,
        annual_interest_rate: Decimal,
        tax_rate: Decimal,
    ) -> dict[str, Decimal]:
        if maturity_date is None:
            raise ValueError("MATURITY_DATE_REQUIRED")
        return calculate_deposit(
            principal=Decimal(str(principal)),
            opening_date=opening_date,
            maturity_date=maturity_date,
            annual_interest_rate=Decimal(str(annual_interest_rate)),
            tax_rate=Decimal(str(tax_rate)),
        )
