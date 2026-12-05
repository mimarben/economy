"""Repository for Saving entity following segregated interfaces."""
from datetime import date

from sqlalchemy import select

from repositories.core.base_repository import BaseRepository
from models import Saving


class SavingRepository(BaseRepository[Saving]):
    """Repository for Saving with custom queries."""

    def __init__(self, db):
        super().__init__(db, Saving)

    def lock_by_ids(self, saving_ids: set[int]) -> dict[int, Saving]:
        """Lock savings participating in one balance update."""
        if not saving_ids:
            return {}
        stmt = (
            select(Saving)
            .where(Saving.id.in_(saving_ids), Saving.deleted_at.is_(None))
            .order_by(Saving.id)
            .with_for_update()
        )
        return {saving.id: saving for saving in self.db.execute(stmt).scalars().all()}

    def matured_for_update(self, cutoff: date) -> list[Saving]:
        stmt = (
            self._base_query()
            .where(
                Saving.is_term_deposit.is_(True),
                Saving.status == "active",
                Saving.maturity_date.is_not(None),
                Saving.maturity_date <= cutoff,
            )
            .order_by(Saving.id)
            .with_for_update()
        )
        return list(self.db.execute(stmt).scalars().all())

    def by_account_including_deleted(self, account_id: int) -> list[Saving]:
        stmt = (
            select(Saving)
            .where(Saving.account_id == account_id)
            .order_by(Saving.date, Saving.id)
        )
        return list(self.db.execute(stmt).scalars().all())

    def active_term_deposits(
        self,
        account_ids: set[int],
    ) -> list[Saving]:
        if not account_ids:
            return []
        stmt = (
            self._base_query()
            .where(
                Saving.account_id.in_(account_ids),
                Saving.is_term_deposit.is_(True),
                Saving.status == "active",
            )
            .order_by(Saving.account_id, Saving.id)
        )
        return list(self.db.execute(stmt).scalars().all())
