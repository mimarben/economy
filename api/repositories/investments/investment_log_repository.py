"""Repository for InvestmentLog entity following segregated interfaces."""
from datetime import date as DateType
from typing import Dict, List, Optional

from sqlalchemy import func, select

from models import Investment, InvestmentLog
from repositories.core.base_repository import BaseRepository


def _latest_log_column(column):
    """Scalar subquery: the given column of the LATEST non-deleted log of the
    investment being grouped (logs are position snapshots, so the latest row
    holds the current quantity/value for that investment)."""
    return (
        select(column)
        .where(
            InvestmentLog.investment_id == Investment.id,
            InvestmentLog.deleted_at.is_(None),
        )
        .order_by(InvestmentLog.date.desc(), InvestmentLog.id.desc())
        .limit(1)
        .correlate(Investment)
        .scalar_subquery()
    )


class InvestmentLogRepository(BaseRepository[InvestmentLog]):
    """Repository for InvestmentLog with custom queries."""

    def __init__(self, db):
        super().__init__(db, InvestmentLog)

    def get_by_investment(self, investment_id: int) -> List[InvestmentLog]:
        stmt = (
            self._base_query()
            .where(InvestmentLog.investment_id == investment_id)
            .order_by(InvestmentLog.date.desc(), InvestmentLog.id.desc())
        )
        return self.db.execute(stmt).scalars().all()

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
        return list(self.db.execute(stmt).scalars())

    def latest_snapshot(self, investment_id: int) -> Optional[InvestmentLog]:
        stmt = (
            self._base_query()
            .where(InvestmentLog.investment_id == investment_id)
            .order_by(InvestmentLog.date.desc(), InvestmentLog.id.desc())
            .limit(1)
        )
        return self.db.execute(stmt).scalars().one_or_none()

    def get_snapshots_for_investments(self) -> List[tuple]:
        """One row per investment with its latest log snapshot data:
        (investment_id, units, reported_value, last_log_date).

        - units / reported_value come from the latest log (snapshot semantics)
        - investments without logs simply do not appear
        """
        latest_quantity = _latest_log_column(InvestmentLog.quantity)
        latest_value = _latest_log_column(InvestmentLog.current_value)
        latest_date = _latest_log_column(InvestmentLog.date)

        stmt = select(
            Investment.id,
            latest_quantity.label("units"),
            latest_value.label("reported_value"),
            latest_date.label("last_log_date"),
        ).where(Investment.deleted_at.is_(None))
        return list(self.db.execute(stmt).all())

    def get_contributions_for_investments(self) -> List[tuple]:
        """One row per investment: (investment_id, contributions_count,
        total_invested, last_contribution_date) from buy/deposit logs."""
        stmt = (
            select(
                InvestmentLog.investment_id,
                func.count(InvestmentLog.id).label("contributions"),
                func.coalesce(func.sum(InvestmentLog.invested_amount), 0).label("total_invested"),
                func.max(InvestmentLog.date).label("last_date"),
            )
            .where(
                InvestmentLog.deleted_at.is_(None),
                InvestmentLog.invested_amount.isnot(None),
            )
            .group_by(InvestmentLog.investment_id)
        )
        return list(self.db.execute(stmt).all())
