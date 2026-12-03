from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import InvestmentInstrument
from repositories.core.base_repository import BaseRepository


class InvestmentInstrumentRepository(BaseRepository[InvestmentInstrument]):
    def __init__(self, db: Session):
        super().__init__(db, InvestmentInstrument)

    def get_by_investment(self, investment_id: int) -> list[InvestmentInstrument]:
        stmt = (
            select(InvestmentInstrument)
            .where(
                InvestmentInstrument.investment_id == investment_id,
                InvestmentInstrument.deleted_at.is_(None),
            )
            .order_by(InvestmentInstrument.id)
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_by_investments(self, investment_ids: list[int]) -> dict[int, list[InvestmentInstrument]]:
        if not investment_ids:
            return {}
        stmt = (
            select(InvestmentInstrument)
            .where(
                InvestmentInstrument.investment_id.in_(investment_ids),
                InvestmentInstrument.deleted_at.is_(None),
            )
            .order_by(InvestmentInstrument.id)
        )
        rows = list(self.db.execute(stmt).scalars().all())
        result: dict[int, list[InvestmentInstrument]] = {}
        for row in rows:
            result.setdefault(row.investment_id, []).append(row)
        return result

    def lock_by_ids(self, ids: list[int]) -> dict[int, InvestmentInstrument]:
        if not ids:
            return {}
        stmt = (
            select(InvestmentInstrument)
            .where(InvestmentInstrument.id.in_(ids), InvestmentInstrument.deleted_at.is_(None))
            .order_by(InvestmentInstrument.id)
            .with_for_update()
        )
        return {row.id: row for row in self.db.execute(stmt).scalars()}