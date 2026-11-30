"""Service for Instrument: CRUD with ISIN, resolution and dedup."""
from typing import List, Optional
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import Instrument
from repositories.investments.instrument_repository import InstrumentRepository
from repositories.investments.managed_portfolio_repository import ManagedPortfolioRepository
from schemas.investments.instrument_schema import InstrumentCreate, InstrumentRead, InstrumentUpdate
from services.core.base_service import BaseService
from services.logs.logger_service import setup_logger

logger = setup_logger("instrument_service")


class InstrumentInUseError(ValueError):
    """An investment or composition still refers to the instrument."""


class InstrumentService(BaseService[Instrument, InstrumentRead, InstrumentCreate, InstrumentUpdate]):
    """Instrument domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=Instrument,
            repository=InstrumentRepository(db),
            read_schema=InstrumentRead,
        )

    def create(self, data: InstrumentCreate) -> InstrumentRead:
        """Create an instrument in one transaction.

        Raises ValueError('DUPLICATED_ISIN') when the ISIN already belongs to
        another instrument (the same asset must not be registered twice).
        """
        payload = data.model_dump()
        self._validate_new_isin(payload.get("isin"))
        instrument = Instrument(**payload)

        try:
            with self.db.begin_nested():
                instrument = self.repository.create(instrument)
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            logger.warning("Instrument creation failed (integrity): %s", error)
            raise ValueError("DUPLICATED_ISIN")

        logger.info("Instrument '%s' created", instrument.name)
        return self.read_schema.model_validate(instrument)

    def update(self, id: int, data: InstrumentUpdate) -> Optional[InstrumentRead]:
        """Update an instrument; a changed ISIN must not collide with another one."""
        update_data = data.model_dump(exclude_unset=True)
        if update_data.get("isin"):
            self._validate_new_isin(update_data["isin"], exclude_id=id)
        try:
            return super().update(id, data)
        except IntegrityError as error:
            self.db.rollback()
            logger.warning("Instrument update failed (integrity): %s", error)
            raise ValueError("DUPLICATED_ISIN")

    def find_or_create(self, data: InstrumentCreate) -> InstrumentRead:
        """Return the existing instrument when its ISIN matches; create it
        otherwise. Avoids duplicating the same asset."""
        if data.isin:
            existing = self.repository.get_by_isin(data.isin)
            if existing is not None:
                return self.read_schema.model_validate(existing)
        else:
            # fall back to a name+asset_class match (no ISIN provided)
            for candidate in self.repository.search_by_name(data.name):
                if candidate.asset_class == data.asset_class:
                    return self.read_schema.model_validate(candidate)

        return self.create(data)

    def delete(self, id: int) -> bool:
        if self.repository.get_by_id(id) is None:
            return False
        if self.repository.has_references(id) or ManagedPortfolioRepository(self.db).uses_instrument(id):
            raise InstrumentInUseError("INSTRUMENT_IN_USE")
        return super().delete(id)

    # ======================
    # SEARCH (existing behavior kept)
    # ======================

    def search_by_isin(self, isin: str) -> List[InstrumentRead]:
        objs = self.repository.search_by_isin(self._normalize_isin(isin))
        return [self.read_schema.model_validate(o) for o in objs]

    def search_by_name(self, name: str) -> List[InstrumentRead]:
        objs = self.repository.search_by_name(name)
        return [self.read_schema.model_validate(o) for o in objs]

    def attach_investment(self, instrument_id: int, investment_id: int) -> Optional[InstrumentRead]:
        """Attach an existing investment to an instrument (main instrument)."""
        success = self.repository.attach_investment(instrument_id, investment_id)
        if success:
            self.db.commit()
            obj = self.repository.get_by_id(instrument_id)
            return self.read_schema.model_validate(obj) if obj else None
        return None

    # ======================
    # INTERNALS
    # ======================

    def _validate_new_isin(self, isin: Optional[str], exclude_id: Optional[int] = None) -> None:
        if not isin:
            return
        existing = self.repository.get_by_isin(isin)
        if existing is not None and existing.id != exclude_id:
            raise ValueError(
                f"DUPLICATED_ISIN: ISIN already on instrument {existing.id}"
            )

    @staticmethod
    def _normalize_isin(value: str) -> str:
        """Normalized ISIN (upper-case, no spaces)."""
        return "".join(value.split()).upper()
