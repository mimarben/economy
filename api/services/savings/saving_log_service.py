"""Service for SavingLog implementing CRUD operations."""
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session
from db.database import atomic
from models import Saving, SavingLog
from repositories.savings.saving_log_repository import SavingLogRepository
from repositories.savings.saving_repository import SavingRepository
from schemas.savings.saving_log_schema import SavingLogCreate, SavingLogRead, SavingLogUpdate
from services.core.base_service import BaseService


class SavingLogService(BaseService[SavingLog, SavingLogRead, SavingLogCreate, SavingLogUpdate]):
    """Service for SavingLog domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=SavingLog,
            repository=SavingLogRepository(db),
            read_schema=SavingLogRead
        )
        self.saving_repository = SavingRepository(db)

    def create(self, data: SavingLogCreate) -> SavingLogRead:
        with atomic(self.db):
            savings = self.saving_repository.lock_by_ids({data.saving_id})
            saving = self._require_saving(savings, data.saving_id)
            self._ensure_loggable(saving)
            opening_balance = self._opening_balance(saving)

            obj = SavingLog(**data.model_dump(exclude={"total_amount"}))
            obj = self.repository.create(obj)
            self._recalculate_saving(saving, opening_balance)
            self.db.refresh(obj)
            return self.read_schema.model_validate(obj)

    def update(self, id: int, data: SavingLogUpdate) -> Optional[SavingLogRead]:
        current = self.repository.get_by_id(id)
        if current is None:
            return None

        changes = data.model_dump(exclude_unset=True, exclude={"total_amount"})
        target_saving_id = changes.get("saving_id", current.saving_id)

        with atomic(self.db):
            savings = self.saving_repository.lock_by_ids(
                {current.saving_id, target_saving_id}
            )
            affected = {saving_id: self._require_saving(savings, saving_id)
                        for saving_id in (current.saving_id, target_saving_id)}
            for saving in affected.values():
                self._ensure_loggable(saving)
            opening_balances = {
                saving_id: self._opening_balance(saving)
                for saving_id, saving in affected.items()
            }

            for key, value in changes.items():
                setattr(current, key, value)
            self.db.flush()

            for saving_id, saving in affected.items():
                self._recalculate_saving(saving, opening_balances[saving_id])
            self.db.refresh(current)
            return self.read_schema.model_validate(current)

    def delete(self, id: int) -> bool:
        current = self.repository.get_by_id(id)
        if current is None:
            return False

        with atomic(self.db):
            savings = self.saving_repository.lock_by_ids({current.saving_id})
            saving = self._require_saving(savings, current.saving_id)
            opening_balance = self._opening_balance(saving)

            if not self.repository.delete(id):
                return False
            self._recalculate_saving(saving, opening_balance)
            return True

    @staticmethod
    def _require_saving(savings: dict[int, Saving], saving_id: int) -> Saving:
        saving = savings.get(saving_id)
        if saving is None:
            raise ValueError("SAVING_NOT_FOUND")
        return saving

    def _opening_balance(self, saving: Saving) -> Decimal:
        current_balance = Decimal(str(saving.amount))
        deposited = sum(
            (Decimal(str(log.amount)) for log in self.repository.get_by_saving(saving.id)),
            Decimal("0"),
        )
        return current_balance - deposited

    @staticmethod
    def _ensure_loggable(saving: Saving) -> None:
        if saving.is_term_deposit:
            raise ValueError("TERM_DEPOSIT_LOGS_NOT_SUPPORTED")

    def _recalculate_saving(self, saving: Saving, opening_balance: Decimal) -> None:
        balance = opening_balance
        for log in self.repository.get_by_saving(saving.id):
            balance += Decimal(str(log.amount))
            log.total_amount = balance
        saving.amount = balance
        self.db.flush()
