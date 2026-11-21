"""Service for Instrument: CRUD with identifiers, resolution and dedup."""
from typing import List, Optional
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import Instrument, InstrumentIdentifier, IdentifierTypeEnum
from repositories.investments.instrument_identifier_repository import InstrumentIdentifierRepository
from repositories.investments.instrument_repository import InstrumentRepository
from schemas.investments.instrument_schema import InstrumentCreate, InstrumentRead, InstrumentUpdate
from services.core.base_service import BaseService
from services.logs.logger_service import setup_logger

logger = setup_logger("instrument_service")

# Resolution priority for market data providers (spec: ISIN > ticker > provider id)
IDENTIFIER_RESOLUTION_ORDER = (
    IdentifierTypeEnum.ISIN,
    IdentifierTypeEnum.TICKER,
    IdentifierTypeEnum.SYMBOL,
    IdentifierTypeEnum.CUSIP,
    IdentifierTypeEnum.SEDOL,
    IdentifierTypeEnum.WKN,
    IdentifierTypeEnum.EULERPOOL_ID,
    IdentifierTypeEnum.PROVIDER,
    IdentifierTypeEnum.INTERNAL,
)


class InstrumentService(BaseService[Instrument, InstrumentRead, InstrumentCreate, InstrumentUpdate]):
    """Instrument domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=Instrument,
            repository=InstrumentRepository(db),
            read_schema=InstrumentRead,
        )
        self.identifier_repository = InstrumentIdentifierRepository(db)

    def create(self, data: InstrumentCreate) -> InstrumentRead:
        """Create an instrument with its identifiers in one transaction.

        Raises ValueError('DUPLICATED_IDENTIFIER') when one of the
        identifiers already belongs to another instrument (the same asset
        must not be registered twice).
        """
        payload = data.model_dump(exclude={"identifiers"})
        instrument = Instrument(**payload)

        try:
            with self.db.begin_nested():
                instrument = self.repository.create(instrument)
                for identifier in data.identifiers:
                    self._validate_new_identifier(
                        identifier.identifier_type,
                        identifier.value,
                        provider=identifier.provider,
                        exchange=identifier.exchange,
                    )
                    self.identifier_repository.create(InstrumentIdentifier(
                        instrument_id=instrument.id,
                        identifier_type=self._to_identifier_type(identifier.identifier_type),
                        value=self._normalize_value(identifier.identifier_type, identifier.value),
                        exchange=identifier.exchange,
                        provider=identifier.provider,
                        is_primary=identifier.is_primary,
                    ))
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            logger.warning("Instrument creation failed (integrity): %s", error)
            raise ValueError("DUPLICATED_IDENTIFIER")

        logger.info("Instrument '%s' created with %d identifier(s)", instrument.name, len(data.identifiers))
        return self.read_schema.model_validate(instrument)

    def find_or_create(self, data: InstrumentCreate) -> InstrumentRead:
        """Return the existing instrument when one of its identifiers
        matches; create it otherwise. Avoids duplicating the same asset."""
        for identifier in data.identifiers:
            existing = self.identifier_repository.find_existing(
                identifier.identifier_type,
                self._normalize_value(identifier.identifier_type, identifier.value),
                provider=identifier.provider,
                exchange=identifier.exchange,
            )
            if existing is not None:
                obj = self.repository.get_by_id(existing.instrument_id)
                if obj is not None:
                    return self.read_schema.model_validate(obj)

        # fall back to a name+asset_class match (no identifiers provided)
        if not data.identifiers:
            for candidate in self.repository.search_by_name(data.name):
                if candidate.asset_class == data.asset_class:
                    return self.read_schema.model_validate(candidate)

        return self.create(data)

    def add_identifier(self, instrument_id: int, identifier_type: str, value: str,
                       exchange=None, provider=None, is_primary=False) -> InstrumentRead:
        """Attach a new identifier to an instrument without changing its identity."""
        instrument = self.repository.get_by_id(instrument_id)
        if instrument is None:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        self._validate_new_identifier(
            identifier_type, value, provider=provider, exchange=exchange
        )
        try:
            with self.db.begin_nested():
                self.identifier_repository.create(InstrumentIdentifier(
                    instrument_id=instrument_id,
                    identifier_type=self._to_identifier_type(identifier_type),
                    value=self._normalize_value(identifier_type, value),
                    exchange=exchange,
                    provider=provider,
                    is_primary=is_primary,
                ))
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            logger.warning("Identifier add failed (integrity): %s", error)
            raise ValueError("DUPLICATED_IDENTIFIER")
        return self.read_schema.model_validate(self.repository.get_by_id(instrument_id))

    def remove_identifier(self, instrument_id: int, identifier_id: int) -> InstrumentRead:
        """Soft-delete one identifier of an instrument (identity unchanged)."""
        instrument = self.repository.get_by_id(instrument_id)
        if instrument is None:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        identifier = self.identifier_repository.get_by_id(identifier_id)
        if identifier is None or identifier.instrument_id != instrument_id:
            raise ValueError("IDENTIFIER_NOT_FOUND")
        self.identifier_repository.delete(identifier_id)
        self.db.commit()
        return self.read_schema.model_validate(self.repository.get_by_id(instrument_id))

    # ======================
    # SEARCH (existing behavior kept)
    # ======================

    def search_by_isin(self, isin: str) -> List[InstrumentRead]:
        objs = self.repository.search_by_isin(self._normalize_value("ISIN", isin))
        return [self.read_schema.model_validate(o) for o in objs]

    def search_by_name(self, name: str) -> List[InstrumentRead]:
        objs = self.repository.search_by_name(name)
        return [self.read_schema.model_validate(o) for o in objs]

    def search_by_ticker(self, ticker: str) -> List[InstrumentRead]:
        objs = self.repository.search_by_ticker(self._normalize_value("TICKER", ticker))
        return [self.read_schema.model_validate(o) for o in objs]

    def search_by_provider_identifier(self, provider: str, identifier: str) -> List[InstrumentRead]:
        objs = self.repository.search_by_provider_identifier(provider, identifier)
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

    def _validate_new_identifier(
        self, identifier_type: str, value: str, provider=None, exchange=None
    ) -> None:
        existing = self.identifier_repository.find_existing(
            identifier_type,
            self._normalize_value(identifier_type, value),
            provider=provider,
            exchange=exchange,
        )
        if existing is not None:
            raise ValueError(
                f"DUPLICATED_IDENTIFIER: identifier already on instrument {existing.instrument_id}"
            )

    @staticmethod
    def _to_identifier_type(raw: str) -> IdentifierTypeEnum:
        try:
            return IdentifierTypeEnum(raw.upper())
        except ValueError as error:
            raise ValueError(f"INVALID_IDENTIFIER_TYPE: {raw}") from error

    @staticmethod
    def _normalize_value(identifier_type: str, value: str) -> str:
        """Normalized identifier value (upper-case, no spaces)."""
        return "".join(value.split()).upper()
