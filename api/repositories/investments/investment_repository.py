"""Repository for Investment entity following segregated interfaces."""
from typing import List, Optional

from sqlalchemy import exists, select
from sqlalchemy.orm import selectinload

from models import Account, AccountUser, Investment, InvestmentsCategory
from repositories.core.base_repository import BaseRepository


class InvestmentRepository(BaseRepository[Investment]):
    """Repository for Investment with custom queries."""

    def __init__(self, db):
        super().__init__(db, Investment)

    def exists_by_dedup(
        self,
        account_id: int,
        dedup_hash: str,
        exclude_investment_ids: set[int] | None = None,
    ) -> bool:
        stmt = self._base_query().where(
            Investment.account_id == account_id,
            Investment.dedup_hash == dedup_hash
        )
        if exclude_investment_ids:
            stmt = stmt.where(Investment.id.not_in(exclude_investment_ids))
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def has_group_members(self, investment_id: int) -> bool:
        return bool(self.db.scalar(select(exists().where(
            Investment.parent_investment_id == investment_id,
            Investment.deleted_at.is_(None),
        ))))

    def lock_group(self, investment_id: int) -> List[Investment]:
        stmt = (
            self._base_query()
            .where(
                (Investment.id == investment_id)
                | (Investment.parent_investment_id == investment_id)
            )
            .order_by(Investment.id)
            .with_for_update()
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_group_members(self, investment_ids: List[int]) -> List[Investment]:
        if not investment_ids:
            return []
        stmt = self._base_query().where(Investment.parent_investment_id.in_(investment_ids))
        return list(self.db.execute(stmt).scalars())

    def get_positions_for_user(self, user_id: Optional[int]) -> List[tuple]:
        """One row per position with its category and account names.

        Row shape: (id, description, date, currency,
        parent_investment_id, category_id, category_name,
        account_id, account_name).
        Money and units are not selected: they are computed from the
        movements by the position service.
        """
        stmt = (
            select(
                Investment.id,
                Investment.description,
                Investment.date,
                Investment.currency,
                Investment.parent_investment_id,
                Investment.category_id,
                InvestmentsCategory.name.label("category_name"),
                Investment.account_id,
                Account.name.label("account_name"),
            )
            .join(InvestmentsCategory, InvestmentsCategory.id == Investment.category_id)
            .join(Account, Account.id == Investment.account_id)
            .where(Investment.deleted_at.is_(None))
            .order_by(Investment.date.desc(), Investment.id.desc())
        )
        if user_id is not None:
            scoped_account = exists(
                select(AccountUser.account_id)
                .where(
                    AccountUser.account_id == Investment.account_id,
                    AccountUser.user_id == user_id,
                )
            )
            stmt = stmt.where(scoped_account)
        return list(self.db.execute(stmt).all())