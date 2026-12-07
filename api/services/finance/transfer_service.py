"""Service for Transfer: move money between accounts."""
from typing import Optional

from sqlalchemy.orm import Session

from db.database import atomic
from models import Transfer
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

    def create(self, data: TransferCreate) -> TransferRead:
        with atomic(self.db):
            # Prevent transferring to the same account
            if data.from_account_id == data.to_account_id:
                raise ValueError("TRANSFER_SAME_ACCOUNT")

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

            for key, value in update_data.items():
                setattr(transfer, key, value)
            self.db.flush()

            new_account_ids = {transfer.from_account_id, transfer.to_account_id}
            self.balance_service.recalculate_many(old_account_ids | new_account_ids)
            self.db.refresh(transfer)
            return self.read_schema.model_validate(transfer)