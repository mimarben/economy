"""Repository for Instrument entity following segregated interfaces."""
from typing import Dict, List, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import aliased, selectinload

from models import Instrument, InstrumentIdentifier, Investment
from repositories.core.base_repository import BaseRepository


class InstrumentRepository(BaseRepository[Instrument]):
    """Repository for Instrument with custom queries."""

    def __init__(self, db):
        super().__init__(db, Instrument)

    def search_by_isin(self, isin: str) -> List[Instrument]:
        """Search instruments by ISIN identifier."""
        stmt = self._base_query()
        stmt = stmt.join(InstrumentIdentifier).where(
            InstrumentIdentifier.identifier_type == "ISIN",
            InstrumentIdentifier.value == isin
        )
        return self.db.execute(stmt).scalars().all()

    def search_by_name(self, name: str) -> List[Instrument]:
        """Search instruments by name (partial match)."""
        stmt = self._base_query()
        stmt = stmt.where(Instrument.name.ilike(f"%{name}%"))
        return self.db.execute(stmt).scalars().all()

    def search_by_ticker(self, ticker: str) -> List[Instrument]:
        """Search instruments by ticker identifier."""
        stmt = self._base_query()
        stmt = stmt.join(InstrumentIdentifier).where(
            InstrumentIdentifier.identifier_type == "TICKER",
            InstrumentIdentifier.value == ticker
        )
        return self.db.execute(stmt).scalars().all()

    def search_by_provider_identifier(self, provider: str, identifier: str) -> List[Instrument]:
        """Search instruments by provider identifier."""
        stmt = self._base_query()
        stmt = stmt.join(InstrumentIdentifier).where(
            InstrumentIdentifier.identifier_type == "PROVIDER",
            InstrumentIdentifier.provider == provider,
            InstrumentIdentifier.value == identifier
        )
        return self.db.execute(stmt).scalars().all()

    def attach_investment(self, instrument_id: int, investment_id: int) -> bool:
        """Attach an existing investment to an instrument."""
        investment = self.db.execute(
            select(Investment).where(
                Investment.id == investment_id,
                Investment.deleted_at.is_(None)
            )
        ).scalars().one_or_none()
        
        if investment is None:
            return False
        
        investment.instrument_id = instrument_id
        self.db.flush()
        return True

    def get_by_isin(self, isin: str) -> Optional[Instrument]:
        """Get instrument by ISIN identifier."""
        stmt = self._base_query()
        stmt = stmt.join(InstrumentIdentifier).where(
            InstrumentIdentifier.identifier_type == "ISIN",
            InstrumentIdentifier.value == isin
        )
        return self.db.execute(stmt).scalars().one_or_none()

    def get_by_ticker(self, ticker: str) -> Optional[Instrument]:
        """Get instrument by ticker identifier."""
        stmt = self._base_query()
        stmt = stmt.join(InstrumentIdentifier).where(
            InstrumentIdentifier.identifier_type == "TICKER",
            InstrumentIdentifier.value == ticker
        )
        return self.db.execute(stmt).scalars().one_or_none()

    def get_by_provider_identifier(self, provider: str, identifier: str) -> Optional[Instrument]:
        """Get instrument by provider identifier."""
        stmt = self._base_query()
        stmt = stmt.join(InstrumentIdentifier).where(
            InstrumentIdentifier.identifier_type == "PROVIDER",
            InstrumentIdentifier.provider == provider,
            InstrumentIdentifier.value == identifier
        )
        return self.db.execute(stmt).scalars().one_or_none()

    def get_by_isins(self, isins: Sequence[str]) -> Dict[str, Instrument]:
        """Map ISIN -> Instrument for the given ISINs (single bulk query)."""
        if not isins:
            return {}
        stmt = (
            select(InstrumentIdentifier.value, Instrument)
            .join(Instrument, Instrument.id == InstrumentIdentifier.instrument_id)
            .where(
                InstrumentIdentifier.identifier_type == "ISIN",
                InstrumentIdentifier.value.in_(list(isins)),
                InstrumentIdentifier.deleted_at.is_(None),
                Instrument.deleted_at.is_(None),
            )
        )
        return {value: instrument for value, instrument in self.db.execute(stmt).all()}

    def get_by_ids_with_identifiers(self, instrument_ids: Sequence[int]) -> Dict[int, Instrument]:
        """Load instruments and their identifiers in two bounded queries."""
        ids = list({instrument_id for instrument_id in instrument_ids if instrument_id})
        if not ids:
            return {}
        stmt = (
            self._base_query()
            .options(selectinload(Instrument.identifiers))
            .where(Instrument.id.in_(ids))
        )
        return {
            instrument.id: instrument
            for instrument in self.db.execute(stmt).scalars().all()
        }

    def find_missing_ids(self, instrument_ids: Sequence[int]) -> set[int]:
        """Ids from the input that do NOT exist as active instruments."""
        if not instrument_ids:
            return set()
        stmt = select(Instrument.id).where(
            Instrument.id.in_(list(set(instrument_ids))),
            Instrument.deleted_at.is_(None),
        )
        found = set(self.db.execute(stmt).scalars().all())
        return set(instrument_ids) - found

    def get_isins_by_instrument_ids(self, instrument_ids: Sequence[int]) -> Dict[int, str]:
        """Map instrument id -> ISIN (prefers the primary identifier, falls back to any)."""
        if not instrument_ids:
            return {}
        stmt = (
            select(InstrumentIdentifier)
            .where(
                InstrumentIdentifier.identifier_type == "ISIN",
                InstrumentIdentifier.instrument_id.in_(list(instrument_ids)),
                InstrumentIdentifier.deleted_at.is_(None),
            )
            .order_by(InstrumentIdentifier.is_primary.desc())
        )
        result: Dict[int, str] = {}
        for identifier in self.db.execute(stmt).scalars():
            result.setdefault(identifier.instrument_id, identifier.value)
        return result
