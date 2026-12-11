"""Service for Investment (a position held in one account)."""
from db.database import atomic
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from repositories.investments.investment_repository import InvestmentRepository
from schemas.investments.investment_schema import InvestmentCreate, InvestmentRead, InvestmentUpdate
from models import Account, Investment, Instrument
from services.core.base_service import BaseService
from services.core.dedup_service import generate_dedup_hash


class InvestmentService(BaseService[Investment, InvestmentRead, InvestmentCreate, InvestmentUpdate]):
    """Service for Investment domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=Investment,
            repository=InvestmentRepository(db),
            read_schema=InvestmentRead
        )

    def create(self, data: InvestmentCreate) -> InvestmentRead:
        # A position has no amount: the same product opened twice in the same
        # account on the same day with the same name is the same position.
        dedup_hash = generate_dedup_hash(
            account_id=data.account_id,
            txn_date=data.date,
            amount=0,
            description=data.description,
        )

        payload = data.model_dump(exclude={'dedup_hash'})
        if payload.get("instrument_id") is not None:
            instrument = self.db.get(Instrument, payload["instrument_id"])
            if instrument is None or instrument.deleted_at is not None:
                raise ValueError("INSTRUMENT_NOT_FOUND")
        obj = Investment(**payload, dedup_hash=dedup_hash)

        try:
            with self.db.begin_nested():
                obj = self.repository.create(obj)
            self.db.commit()
        except IntegrityError as e:
            self.db.rollback()
            if 'uq_investments_account_dedup_hash' in str(e.orig):
                raise ValueError("DUPLICATE_TRANSACTION")
            raise

        return InvestmentRead.model_validate(obj)

    def update(self, id: int, data: InvestmentUpdate) -> InvestmentRead | None:
        with atomic(self.db):
            rows = self.repository.lock_group(id)
            current = next((row for row in rows if row.id == id), None)
            if current is None:
                return None

            changes = data.model_dump(exclude_unset=True)
            target_account_id = changes.get("account_id", current.account_id)
            account_changed = target_account_id != current.account_id
            currency_changed = (
                "currency" in changes and changes["currency"] != current.currency
            )
            members = [row for row in rows if row.parent_investment_id == id]
            grouped = current.parent_investment_id is not None or bool(members)

            if (account_changed or currency_changed) and current.parent_investment_id is not None:
                raise ValueError("VALIDATION_INVALID")
            if currency_changed and members:
                raise ValueError("VALIDATION_INVALID")

            if account_changed:
                if target_account_id is None or self.db.get(Account, target_account_id) is None:
                    raise ValueError("ACCOUNT_NOT_FOUND")
                positions_to_move = [current, *members] if grouped else [current]
                group_ids = {position.id for position in positions_to_move}
                target_hashes = {
                    position.id: generate_dedup_hash(
                        account_id=target_account_id,
                        txn_date=position.date,
                        amount=0,
                        description=position.description,
                    )
                    for position in positions_to_move
                }
                if len(set(target_hashes.values())) != len(target_hashes) or any(
                    self.repository.exists_by_dedup(
                        target_account_id,
                        target_hashes[position.id],
                        exclude_investment_ids=group_ids,
                    )
                    for position in positions_to_move
                ):
                    raise ValueError("DUPLICATE_TRANSACTION")
                for position in positions_to_move:
                    position.account_id = target_account_id
                    position.dedup_hash = target_hashes[position.id]

            for key, value in changes.items():
                if key != "account_id" and hasattr(current, key):
                    setattr(current, key, value)
            self.db.flush()
            self.db.refresh(current)
            return self.read_schema.model_validate(current)

    def delete(self, id: int) -> bool:
        if self.repository.has_group_members(id):
            raise ValueError("VALIDATION_INVALID")
        return super().delete(id)
