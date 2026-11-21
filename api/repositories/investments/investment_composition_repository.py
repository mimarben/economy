"""Repository for InvestmentComposition entity (investment -> component
instruments, time-versioned by validity period)."""
from typing import List, Optional, Sequence

from sqlalchemy import func, select

from models import InvestmentComposition, Instrument, InstrumentIdentifier
from repositories.core.base_repository import BaseRepository


class InvestmentCompositionRepository(BaseRepository[InvestmentComposition]):
    """Repository for InvestmentComposition with custom queries."""

    def __init__(self, db):
        super().__init__(db, InvestmentComposition)

    def get_current_by_parent(self, parent_investment_id: int) -> List[InvestmentComposition]:
        """Current (still valid) composition rows of an investment."""
        stmt = (
            self._base_query()
            .where(
                InvestmentComposition.parent_investment_id == parent_investment_id,
                InvestmentComposition.valid_to.is_(None),
            )
            .order_by(InvestmentComposition.weight.desc(), InvestmentComposition.id)
        )
        return self.db.execute(stmt).scalars().all()

    def get_history_by_parent(self, parent_investment_id: int) -> List[InvestmentComposition]:
        """All composition versions of an investment (including closed ones)."""
        stmt = (
            self._base_query()
            .where(InvestmentComposition.parent_investment_id == parent_investment_id)
            .order_by(InvestmentComposition.valid_from.desc(), InvestmentComposition.valid_to.desc().nullsfirst())
        )
        return self.db.execute(stmt).scalars().all()

    def close_current_versions(self, parent_investment_id: int, valid_to) -> int:
        """Close every current version of the composition (valid_to = given date).

        Returns the number of rows closed. Flushes; the caller owns the
        transaction.
        """
        rows = self.get_current_by_parent(parent_investment_id)
        for row in rows:
            row.valid_to = valid_to
        if rows:
            self.db.flush()
        return len(rows)

    def get_current_rows_for_parents(self, parent_investment_ids: Sequence[int]) -> List[tuple]:
        """Current composition rows for several investments in one query.

        Row shape: (parent_investment_id, component_instrument_id, name,
        asset_class, currency, weight, note, isin), ordered by weight desc.
        """
        if not parent_investment_ids:
            return []
        isin_label = (
            select(
                InstrumentIdentifier.instrument_id,
                func.max(InstrumentIdentifier.value).label("isin"),
            )
            .where(
                InstrumentIdentifier.identifier_type == "ISIN",
                InstrumentIdentifier.deleted_at.is_(None),
            )
            .group_by(InstrumentIdentifier.instrument_id)
            .subquery()
        )
        stmt = (
            select(
                InvestmentComposition.parent_investment_id,
                InvestmentComposition.component_instrument_id,
                Instrument.name,
                Instrument.asset_class,
                Instrument.currency,
                InvestmentComposition.weight,
                InvestmentComposition.note,
                isin_label.c.isin,
            )
            .join(Instrument, Instrument.id == InvestmentComposition.component_instrument_id)
            .outerjoin(isin_label, isin_label.c.instrument_id == Instrument.id)
            .where(
                InvestmentComposition.parent_investment_id.in_(list(parent_investment_ids)),
                InvestmentComposition.valid_to.is_(None),
                InvestmentComposition.deleted_at.is_(None),
                Instrument.deleted_at.is_(None),
            )
            .order_by(InvestmentComposition.weight.desc(), Instrument.name)
        )
        return list(self.db.execute(stmt).all())

    def get_current_total_weight(self, parent_investment_id: int) -> Optional[float]:
        """Sum of weights of the current composition version, if any."""
        stmt = select(func.sum(InvestmentComposition.weight)).where(
            InvestmentComposition.parent_investment_id == parent_investment_id,
            InvestmentComposition.valid_to.is_(None),
            InvestmentComposition.deleted_at.is_(None),
        )
        result = self.db.execute(stmt).scalar()
        return float(result) if result is not None else None
