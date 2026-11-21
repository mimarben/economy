"""Service for Investment implementing CRUD operations."""
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from repositories.investments.investment_repository import InvestmentRepository
from schemas.investments.investment_schema import InvestmentCreate, InvestmentRead, InvestmentUpdate
from models import Investment, Instrument
from repositories.investments.instrument_repository import InstrumentRepository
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
        dedup_hash = generate_dedup_hash(
            account_id=data.account_id,
            txn_date=data.date,
            amount=data.amount,
            description=data.description,
        )

        payload = data.model_dump(exclude={'dedup_hash'})
        if payload.get("instrument_id") is not None:
            instrument = self.db.get(Instrument, payload["instrument_id"])
            if instrument is None or instrument.deleted_at is not None:
                raise ValueError("INSTRUMENT_NOT_FOUND")
        if payload.get("instrument_id") is None and payload.get("isin"):
            existing = InstrumentRepository(self.db).get_by_isin(payload["isin"])
            if existing is not None:
                payload["instrument_id"] = existing.id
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
        if data.instrument_id is not None:
            instrument = self.db.get(Instrument, data.instrument_id)
            if instrument is None or instrument.deleted_at is not None:
                raise ValueError("INSTRUMENT_NOT_FOUND")
        return super().update(id, data)

