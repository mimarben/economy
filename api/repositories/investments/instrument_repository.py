"""Repository for Instrument entity following segregated interfaces."""
from typing import Dict, List, Optional, Sequence

from sqlalchemy import or_, select

from models import Instrument, Investment, InvestmentInstrument
from repositories.core.base_repository import BaseRepository


class InstrumentRepository(BaseRepository[Instrument]):
    """Repository for Instrument with custom queries."""

    def __init__(self, db):
        super().__init__(db, Instrument)

    def has_references(self, instrument_id: int) -> bool:
        positions = select(InvestmentInstrument.id).where(
            InvestmentInstrument.instrument_id == instrument_id,
            InvestmentInstrument.deleted_at.is_(None),
        ).exists()
        return self.db.execute(select(or_(positions))).scalar_one()

    def search_by_isin(self, isin: str) -> List[Instrument]:
        stmt = self._base_query().where(Instrument.isin == isin)
        return self.db.execute(stmt).scalars().all()

    def search_by_name(self, name: str) -> List[Instrument]:
        stmt = self._base_query()
        stmt = stmt.where(Instrument.name.ilike(f"%{name}%"))
        return self.db.execute(stmt).scalars().all()

    def get_by_isin(self, isin: str) -> Optional[Instrument]:
        stmt = self._base_query().where(Instrument.isin == isin)
        return self.db.execute(stmt).scalars().one_or_none()

    def get_by_isins(self, isins: Sequence[str]) -> Dict[str, Instrument]:
        if not isins:
            return {}
        stmt = (
            select(Instrument.isin, Instrument)
            .where(
                Instrument.isin.in_(list(isins)),
                Instrument.deleted_at.is_(None),
            )
        )
        return {value: instrument for value, instrument in self.db.execute(stmt).all()}

    def get_by_ids_with_identifiers(self, instrument_ids: Sequence[int]) -> Dict[int, Instrument]:
        ids = list({instrument_id for instrument_id in instrument_ids if instrument_id})
        if not ids:
            return {}
        stmt = self._base_query().where(Instrument.id.in_(ids))
        return {
            instrument.id: instrument
            for instrument in self.db.execute(stmt).scalars().all()
        }

    def find_missing_ids(self, instrument_ids: Sequence[int]) -> set[int]:
        if not instrument_ids:
            return set()
        stmt = select(Instrument.id).where(
            Instrument.id.in_(list(set(instrument_ids))),
            Instrument.deleted_at.is_(None),
        )
        found = set(self.db.execute(stmt).scalars().all())
        return set(instrument_ids) - found

    def get_isins_by_instrument_ids(self, instrument_ids: Sequence[int]) -> Dict[int, str]:
        if not instrument_ids:
            return {}
        stmt = select(Instrument.id, Instrument.isin).where(
            Instrument.id.in_(list(instrument_ids)),
            Instrument.isin.isnot(None),
            Instrument.deleted_at.is_(None),
        )
        return dict(self.db.execute(stmt).all())