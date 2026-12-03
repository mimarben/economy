"""Repository for InvestmentLog entity following segregated interfaces."""
from datetime import date as DateType
from typing import Dict, List

from sqlalchemy import select

from models import InvestmentLog
from repositories.core.base_repository import BaseRepository


class InvestmentLogRepository(BaseRepository[InvestmentLog]):
    """Repository for InvestmentLog with custom queries."""

    def __init__(self, db):
        super().__init__(db, InvestmentLog)

    def get_by_investment(self, investment_id: int) -> List[InvestmentLog]:
        """Movements of one position, oldest first."""
        stmt = (
            self._base_query()
            .where(InvestmentLog.investment_id == investment_id)
            .order_by(InvestmentLog.date, InvestmentLog.id)
        )
        return self.db.execute(stmt).scalars().all()

    def get_by_external_ref(self, external_ref: str) -> List[InvestmentLog]:
        return list(self.db.execute(
            self._base_query().where(InvestmentLog.external_ref == external_ref)
        ).scalars())

    def get_logs_for_investments(
        self, investment_ids: List[int]
    ) -> Dict[int, List[InvestmentLog]]:
        """All non-deleted logs of the given investments, oldest first."""
        if not investment_ids:
            return {}
        stmt = (
            self._base_query()
            .where(InvestmentLog.investment_id.in_(investment_ids))
            .order_by(
                InvestmentLog.investment_id,
                InvestmentLog.date,
                InvestmentLog.id,
            )
        )
        grouped: Dict[int, List[InvestmentLog]] = {}
        for log in self.db.execute(stmt).scalars():
            grouped.setdefault(log.investment_id, []).append(log)
        return grouped

    def get_by_investment_between(
        self,
        investment_id: int,
        start: DateType,
        end: DateType,
    ) -> List[InvestmentLog]:
        stmt = (
            self._base_query()
            .where(
                InvestmentLog.investment_id == investment_id,
                InvestmentLog.date >= start,
                InvestmentLog.date <= end,
            )
            .order_by(InvestmentLog.date, InvestmentLog.id)
        )
        return list(self.db.execute(stmt).scalars().all())
