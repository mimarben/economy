"""Repository for InvestmentLog entity following segregated interfaces."""
from datetime import date as DateType, datetime
from decimal import Decimal
from typing import Dict, List

from sqlalchemy import and_, func, or_, select

from models import InvestmentLog, ActionEnum
from repositories.core.base_repository import BaseRepository

CASH_OUT_ACTIONS = {ActionEnum.BUY, ActionEnum.DEPOSIT, ActionEnum.FEE}
CASH_IN_ACTIONS = {
    ActionEnum.SELL,
    ActionEnum.DIVIDEND,
    ActionEnum.INTEREST,
    ActionEnum.WITHDRAW,
}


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

    def cash_effects_after_checkpoint(
        self,
        account_id: int,
        checkpoint_date: DateType,
        checkpoint_created_at: datetime,
    ) -> Decimal:
        """Net cash that left the account through investment logs after the checkpoint.

        Only actions that move money (BUY, SELL, DEPOSIT, WITHDRAW, DIVIDEND,
        INTEREST, FEE)
        are counted. Pure valuations (HOLD) and internal transfers are ignored.
        Filters by log date >= checkpoint_date so past movements don't double-count.

        Returns a negative value (money taken from the account) or positive
        (money returned to the account).
        """
        cash_actions = CASH_OUT_ACTIONS | CASH_IN_ACTIONS
        stmt = (
            select(
                func.coalesce(func.sum(InvestmentLog.invested_amount), 0),
                InvestmentLog.action,
            )
            .select_from(InvestmentLog)
            .join(InvestmentLog.investment)
            .where(
                InvestmentLog.source_account_id == account_id,
                InvestmentLog.deleted_at.is_(None),
                InvestmentLog.action.in_(cash_actions),
                or_(
                    InvestmentLog.date > checkpoint_date,
                    and_(
                        InvestmentLog.date == checkpoint_date,
                        InvestmentLog.created_at >= checkpoint_created_at,
                    ),
                ),
                func.coalesce(InvestmentLog.invested_amount, 0) != 0,
            )
            .group_by(InvestmentLog.action)
        )
        rows = self.db.execute(stmt).all()
        effect = Decimal("0")
        for total, action in rows:
            total = Decimal(str(total))
            if action in CASH_OUT_ACTIONS:
                effect -= total  # money left the account
            elif action in CASH_IN_ACTIONS:
                effect += total  # money returned to the account
        return effect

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
