"""Service for Account implementing CRUD operations."""
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from db.database import atomic
from repositories.finance.account_repository import AccountRepository
from schemas.finance.account_schema import AccountCreate, AccountRead, AccountReconcile, AccountUpdate
from models import Account, AccountUser, User
from services.core.base_service import BaseService
from services.finance.account_balance_service import AccountBalanceService


class AccountService(BaseService[Account, AccountRead, AccountCreate, AccountUpdate]):
    """Service for Account domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=Account,
            repository=AccountRepository(db),
            read_schema=AccountRead
        )
        self.balance_service = AccountBalanceService(db)

    @staticmethod
    def _normalize_iban(iban: str | None) -> str | None:
        if iban is None:
            return None
        return iban.replace(' ', '').upper()

    def create(self, data: AccountCreate) -> AccountRead:
        iban = self._normalize_iban(data.iban)
        data.iban = iban

        if iban and self.repository.find_by_iban(iban):
            raise ValueError('Account with this IBAN already exists')

        # Extract user_ids and initial_balance before passing to parent create
        user_ids = data.user_ids
        initial_balance = data.initial_balance

        balance_date = data.balance_date
        balance_note = data.balance_note
        account_data = data.model_dump(
            exclude={'user_ids', 'initial_balance', 'balance_date', 'balance_note'}
        )
        if account_data.get('balance') is None and initial_balance is not None:
            account_data['balance'] = initial_balance

        with atomic(self.db):
            created_account = self.repository.create(Account(**account_data))
            created_account.balance_reconciled = created_account.balance is not None
            if user_ids:
                self._set_account_users(created_account.id, user_ids)
                self.db.expire(created_account, ["users"])
            if created_account.balance is not None:
                self.balance_service.record(
                    created_account,
                    None,
                    balance_date,
                    "opening_balance",
                    balance_note or "Saldo inicial de la cuenta",
                )
            self.db.refresh(created_account)
            return self.read_schema.model_validate(created_account)

    def update(self, id: int, data: AccountUpdate) -> AccountRead:
        with atomic(self.db):
            accounts = self.repository.lock_by_ids({id})
            existing = accounts.get(id)
            if not existing:
                return None

            if data.iban is not None:
                normalized = self._normalize_iban(data.iban)
                conflict = self.repository.find_by_iban(normalized)
                if conflict and conflict.id != id:
                    raise ValueError('Another account with this IBAN already exists')

            user_ids = data.user_ids
            balance_before = (
                Decimal(str(existing.balance))
                if existing.balance is not None
                else None
            )
            update_data = data.model_dump(
                exclude={'user_ids', 'balance_date', 'balance_note'},
                exclude_unset=True,
            )
            if data.iban is not None:
                update_data['iban'] = normalized

            for key, value in update_data.items():
                setattr(existing, key, value)
            self.db.flush()

            if 'balance' in update_data:
                balance_changed = balance_before != existing.balance
                if balance_changed:
                    self.balance_service.validate_checkpoint_date(
                        id,
                        data.balance_date or date.today(),
                    )
                    existing.balance_reconciled = existing.balance is not None
                    if existing.balance is not None:
                        self.balance_service.record(
                            existing,
                            balance_before,
                            data.balance_date or date.today(),
                            "manual_adjustment",
                            data.balance_note or "Ajuste manual del saldo",
                        )
            if user_ids is not None:
                self._set_account_users(id, user_ids)
                self.db.expire(existing, ["users"])

            self.db.refresh(existing)
            return self.read_schema.model_validate(existing)

    def reconcile(self, id: int, data: AccountReconcile) -> AccountRead | None:
        with atomic(self.db):
            account = self.repository.lock_by_ids({id}).get(id)
            if account is None:
                return None

            self.balance_service.validate_checkpoint_date(
                id,
                data.balance_date,
            )
            balance_before = (
                Decimal(str(account.balance))
                if account.balance is not None
                else None
            )
            account.balance = Decimal(str(data.balance))
            account.balance_reconciled = True
            self.db.flush()
            self.balance_service.record(
                account,
                balance_before,
                data.balance_date,
                "statement_balance",
                data.balance_note or "Saldo confirmado por extracto",
            )
            self.db.refresh(account)
            return self.read_schema.model_validate(account)

    def get_for_wealth(self, user_id: int) -> list[AccountRead]:
        """Get accounts associated with a user via account_users."""
        objs = self.repository.get_for_wealth(user_id)
        return [self.read_schema.model_validate(obj) for obj in objs]

    def is_user_owner(self, account_id: int, user_id: int) -> bool:
        """Check if a user is associated with an account."""
        account = self.repository.get_by_id(account_id)
        if not account:
            return False
        return any(u.id == user_id for u in account.users)

    def _get_user_account_ids(self, user_id: int) -> set[int]:
        """Get all account IDs accessible by a user."""
        accounts = self.repository.get_for_wealth(user_id)
        return {a.id for a in accounts}

    def _set_account_users(self, account_id: int, user_ids: list[int]) -> None:
        """Set users for an account (replaces existing associations)."""
        # Delete existing associations
        self.db.execute(
            delete(AccountUser).where(AccountUser.account_id == account_id)
        )

        # Verify all users exist
        users = self.db.execute(
            select(User).where(User.id.in_(user_ids))
        ).scalars().all()
        if len(users) != len(user_ids):
            raise ValueError('One or more users do not exist')
        
        # Create new associations
        for user_id in user_ids:
            account_user = AccountUser(account_id=account_id, user_id=user_id)
            self.db.add(account_user)
        
    # ISearchService
    def search(self, **filters) -> list[AccountRead]:
        """Search accounts by filters."""
        objs = self.repository.search(**filters)
        return [AccountRead.model_validate(obj) for obj in objs]

    def count(self, **filters) -> int:
        """Count accounts matching filters."""
        return self.repository.count(**filters)
