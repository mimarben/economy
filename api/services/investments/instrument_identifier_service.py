"""Service for InstrumentIdentifier implementing CRUD operations."""
from typing import List
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import InstrumentIdentifier, IdentifierTypeEnum, Instrument
from repositories.investments.instrument_identifier_repository import InstrumentIdentifierRepository
from schemas.investments.instrument_identifier_schema import (
    InstrumentIdentifierCreate,
    InstrumentIdentifierRead,
    InstrumentIdentifierUpdate
)
from services.core.base_service import BaseService


class InstrumentIdentifierService(BaseService[InstrumentIdentifier, InstrumentIdentifierRead, InstrumentIdentifierCreate, InstrumentIdentifierUpdate]):
    """Service for InstrumentIdentifier domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=InstrumentIdentifier,
            repository=InstrumentIdentifierRepository(db),
            read_schema=InstrumentIdentifierRead
        )

    def get_by_instrument(self, instrument_id: int) -> List[InstrumentIdentifierRead]:
        """Get all identifiers for an instrument."""
        objs = self.repository.get_by_instrument(instrument_id)
        return [self.read_schema.model_validate(o) for o in objs]

    def create(self, data: InstrumentIdentifierCreate) -> InstrumentIdentifierRead:
        instrument = self.db.get(Instrument, data.instrument_id)
        if instrument is None or instrument.deleted_at is not None:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        payload = self._normalized_payload(data.model_dump())
        self._ensure_unique(payload)
        try:
            obj = self.repository.create(InstrumentIdentifier(**payload))
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            raise ValueError("DUPLICATED_IDENTIFIER") from error
        return self.read_schema.model_validate(obj)

    def update(
        self, id: int, data: InstrumentIdentifierUpdate
    ) -> InstrumentIdentifierRead | None:
        current = self.repository.get_by_id(id)
        if current is None:
            return None
        payload = self._normalized_payload(data.model_dump(exclude_unset=True))
        if "instrument_id" in payload and payload["instrument_id"] != current.instrument_id:
            raise ValueError("IDENTIFIER_INSTRUMENT_IMMUTABLE")
        merged = {
            "identifier_type": payload.get("identifier_type", current.identifier_type),
            "value": payload.get("value", current.value),
            "provider": payload.get("provider", current.provider),
            "exchange": payload.get("exchange", current.exchange),
            "instrument_id": current.instrument_id,
        }
        self._ensure_unique(merged, exclude_id=id)
        try:
            obj = self.repository.update(id, **payload)
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            raise ValueError("DUPLICATED_IDENTIFIER") from error
        return self.read_schema.model_validate(obj)

    def _ensure_unique(self, payload: dict, exclude_id: int | None = None) -> None:
        existing = self.repository.find_existing(
            payload["identifier_type"],
            payload["value"],
            provider=payload.get("provider"),
            exchange=payload.get("exchange"),
            exclude_id=exclude_id,
        )
        if existing is not None:
            raise ValueError("DUPLICATED_IDENTIFIER")

    @staticmethod
    def _normalized_payload(payload: dict) -> dict:
        if "identifier_type" in payload:
            try:
                payload["identifier_type"] = IdentifierTypeEnum(
                    str(payload["identifier_type"]).strip().upper()
                )
            except ValueError as error:
                raise ValueError("INVALID_IDENTIFIER_TYPE") from error
        if "value" in payload:
            payload["value"] = "".join(str(payload["value"]).split()).upper()
        return payload
