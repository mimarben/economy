"""Repository for InvestmentComposition entity (instrument -> component
instruments, time-versioned by validity period)."""
from typing import List, Sequence

from sqlalchemy import func, select

from models import InvestmentComposition, Instrument
from repositories.core.base_repository import BaseRepository


class InvestmentCompositionRepository(BaseRepository[InvestmentComposition]):
    """Repository for InvestmentComposition with custom queries."""

    def __init__(self, db):
        super().__init__(db, InvestmentComposition)

    def get_current_by_instrument(self, instrument_id: int) -> List[InvestmentComposition]:
        """Current (still valid) composition rows of an instrument."""
        stmt = (
            self._base_query()
            .where(
                InvestmentComposition.instrument_id == instrument_id,
                InvestmentComposition.valid_to.is_(None),
            )
            .order_by(InvestmentComposition.weight.desc(), InvestmentComposition.id)
        )
        return self.db.execute(stmt).scalars().all()

    def get_history_by_instrument(self, instrument_id: int) -> List[InvestmentComposition]:
        """All composition versions of an instrument (including closed ones)."""
        stmt = (
            self._base_query()
            .where(InvestmentComposition.instrument_id == instrument_id)
            .order_by(InvestmentComposition.valid_from.desc(), InvestmentComposition.valid_to.desc().nullsfirst())
        )
        return self.db.execute(stmt).scalars().all()

    def close_current_versions(self, instrument_id: int, valid_to) -> int:
        """Close every current version of the composition (valid_to = given date).

        Returns the number of rows closed. Flushes; the caller owns the
        transaction.
        """
        rows = self.get_current_by_instrument(instrument_id)
        for row in rows:
            row.valid_to = valid_to
        if rows:
            self.db.flush()
        return len(rows)

    def get_current_rows_for_instruments(self, instrument_ids: Sequence[int]) -> list[tuple]:
        """Current composition rows for several instruments in one query.

        Row shape: (instrument_id, component_instrument_id, component name,
        isin, asset_class, currency, weight, note, valid_from), ordered by weight desc.
        """
        ids = list({instrument_id for instrument_id in instrument_ids if instrument_id})
        if not ids:
            return []
        stmt = (
            select(
                InvestmentComposition.instrument_id,
                InvestmentComposition.component_instrument_id,
                Instrument.name,
                Instrument.isin,
                Instrument.asset_class,
                Instrument.currency,
                InvestmentComposition.weight,
                InvestmentComposition.note,
                InvestmentComposition.valid_from,
            )
            .join(Instrument, Instrument.id == InvestmentComposition.component_instrument_id)
            .where(
                InvestmentComposition.instrument_id.in_(ids),
                InvestmentComposition.valid_to.is_(None),
                InvestmentComposition.deleted_at.is_(None),
                Instrument.deleted_at.is_(None),
            )
            .order_by(InvestmentComposition.weight.desc(), Instrument.name)
        )
        return list(self.db.execute(stmt).all())

    def get_current_total_weight(self, instrument_id: int) -> float | None:
        """Sum of weights of the current composition version, if any."""
        stmt = select(func.sum(InvestmentComposition.weight)).where(
            InvestmentComposition.instrument_id == instrument_id,
            InvestmentComposition.valid_to.is_(None),
            InvestmentComposition.deleted_at.is_(None),
        )
        result = self.db.execute(stmt).scalar()
        return float(result) if result is not None else None
