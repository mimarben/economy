"""Service for Transfer: move money between accounts."""
from datetime import date
from typing import Optional

from sqlalchemy.orm import Session

from db.database import atomic
from models import Transfer
from repositories.finance.account_repository import AccountRepository
from repositories.finance.transfer_repository import TransferRepository
from schemas.finance.transfer_schema import TransferCreate, TransferRead, TransferUpdate
from services.core.base_service import BaseService
from services.finance.account_balance_service import AccountBalanceService


class TransferService(BaseService[Transfer, TransferRead, TransferCreate, TransferUpdate]):
    """Service for Transfer domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=Transfer,
            repository=TransferRepository(db),
            read_schema=TransferRead,
        )
        self.balance_service = AccountBalanceService(db)
        self.account_repository = AccountRepository(db)

    def _require_reconciled_accounts(self, account_ids: set[int]) -> None:
        accounts = self.account_repository.lock_by_ids(account_ids)
        if any(not account.balance_reconciled for account in accounts.values()):
            raise ValueError("TRANSFER_ACCOUNTS_NOT_RECONCILED")

    def _validate_checkpoint_dates(
        self,
        account_ids: set[int],
        transfer_date: date,
    ) -> None:
        for account_id in account_ids:
            try:
                self.balance_service.validate_checkpoint_date(
                    account_id,
                    transfer_date,
                )
            except ValueError as error:
                if str(error) != "BALANCE_DATE_BEFORE_LATEST_CHECKPOINT":
                    raise
                raise ValueError("TRANSFER_DATE_BEFORE_CHECKPOINT") from error

    def create(self, data: TransferCreate) -> TransferRead:
        with atomic(self.db):
            # Prevent transferring to the same account
            if data.from_account_id == data.to_account_id:
                raise ValueError("TRANSFER_SAME_ACCOUNT")

            account_ids = {
                data.from_account_id,
                data.to_account_id,
            }
            self._require_reconciled_accounts(account_ids)
            self._validate_checkpoint_dates(account_ids, data.date)

            transfer = self.repository.create(Transfer(**data.model_dump()))
            self.db.flush()

            # Recalculate balance of both accounts to reflect the transfer
            self.balance_service.recalculate_many({
                data.from_account_id,
                data.to_account_id,
            })

            self.db.refresh(transfer)
            return self.read_schema.model_validate(transfer)

    def delete(self, id: int) -> bool:
        with atomic(self.db):
            transfer = self.repository.get_by_id(id)
            if transfer is None:
                return False
            account_ids = {transfer.from_account_id, transfer.to_account_id}
            result = self.repository.delete(id)
            if result:
                self.balance_service.recalculate_many(account_ids)
            return result

    def update(self, id: int, data: TransferUpdate) -> TransferRead | None:
        with atomic(self.db):
            transfer = self.repository.get_by_id(id)
            if transfer is None:
                return None

            old_account_ids = {transfer.from_account_id, transfer.to_account_id}
            update_data = data.model_dump(exclude_unset=True)
            if (
                update_data.get("from_account_id", transfer.from_account_id)
                == update_data.get("to_account_id", transfer.to_account_id)
            ):
                raise ValueError("TRANSFER_SAME_ACCOUNT")

            account_ids = {
                update_data.get("from_account_id", transfer.from_account_id),
                update_data.get("to_account_id", transfer.to_account_id),
            }
            if {"date", "amount", "from_account_id", "to_account_id"} & update_data.keys():
                self._require_reconciled_accounts(account_ids)
                self._validate_checkpoint_dates(
                    account_ids,
                    update_data.get("date") or transfer.date,
                )

            for key, value in update_data.items():
                setattr(transfer, key, value)
            self.db.flush()

            new_account_ids = {transfer.from_account_id, transfer.to_account_id}
            self.balance_service.recalculate_many(old_account_ids | new_account_ids)
            self.db.refresh(transfer)
            return self.read_schema.model_validate(transfer)