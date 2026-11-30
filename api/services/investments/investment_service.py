"""Service for Investment (a position held in one account)."""
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from repositories.investments.investment_repository import InvestmentRepository
from schemas.investments.investment_schema import InvestmentCreate, InvestmentRead, InvestmentUpdate
from models import Investment, Instrument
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
        current = self.repository.get_by_id(id)
        if current is None:
            return None
        changes = data.model_dump(exclude_unset=True)
        if any(key in changes and changes[key] != getattr(current, key) for key in ("account_id", "currency")):
            if current.parent_investment_id is not None or self.repository.has_group_members(id):
                raise ValueError("VALIDATION_INVALID")
        if data.instrument_id is not None:
            instrument = self.db.get(Instrument, data.instrument_id)
            if instrument is None or instrument.deleted_at is not None:
                raise ValueError("INSTRUMENT_NOT_FOUND")
        return super().update(id, data)

    def delete(self, id: int) -> bool:
        if self.repository.has_group_members(id):
            raise ValueError("VALIDATION_INVALID")
        return super().delete(id)
