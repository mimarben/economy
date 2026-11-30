"""Repository for Instrument entity following segregated interfaces."""
from typing import Dict, List, Optional, Sequence

from sqlalchemy import or_, select

from models import Instrument, Investment, InvestmentComposition
from repositories.core.base_repository import BaseRepository


class InstrumentRepository(BaseRepository[Instrument]):
    """Repository for Instrument with custom queries."""

    def __init__(self, db):
        super().__init__(db, Instrument)

    def has_references(self, instrument_id: int) -> bool:
        positions = select(Investment.id).where(
            Investment.instrument_id == instrument_id,
            Investment.deleted_at.is_(None),
        ).exists()
        compositions = select(InvestmentComposition.id).where(
            or_(
                InvestmentComposition.instrument_id == instrument_id,
                InvestmentComposition.component_instrument_id == instrument_id,
            ),
            InvestmentComposition.deleted_at.is_(None),
        ).exists()
        return self.db.execute(select(or_(positions, compositions))).scalar_one()

    def search_by_isin(self, isin: str) -> List[Instrument]:
        """Search instruments by ISIN."""
        stmt = self._base_query().where(Instrument.isin == isin)
        return self.db.execute(stmt).scalars().all()

    def search_by_name(self, name: str) -> List[Instrument]:
        """Search instruments by name (partial match)."""
        stmt = self._base_query()
        stmt = stmt.where(Instrument.name.ilike(f"%{name}%"))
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
        """Get instrument by ISIN."""
        stmt = self._base_query().where(Instrument.isin == isin)
        return self.db.execute(stmt).scalars().one_or_none()

    def get_by_isins(self, isins: Sequence[str]) -> Dict[str, Instrument]:
        """Map ISIN -> Instrument for the given ISINs (single bulk query)."""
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
        """Load instruments by id in one bounded query.

        The name is kept for existing callers; since the ISIN lives on the
        instrument row there is no longer a separate identifiers load.
        """
        ids = list({instrument_id for instrument_id in instrument_ids if instrument_id})
        if not ids:
            return {}
        stmt = self._base_query().where(Instrument.id.in_(ids))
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
        """Map instrument id -> ISIN, for the instruments that have one."""
        if not instrument_ids:
            return {}
        stmt = select(Instrument.id, Instrument.isin).where(
            Instrument.id.in_(list(instrument_ids)),
            Instrument.isin.isnot(None),
            Instrument.deleted_at.is_(None),
        )
        return dict(self.db.execute(stmt).all())
