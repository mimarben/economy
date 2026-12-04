"""Repository for Saving entity following segregated interfaces."""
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
