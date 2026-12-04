"""Repository for SavingLog entity following segregated interfaces."""
from sqlalchemy import select

from repositories.core.base_repository import BaseRepository
from models import SavingLog


class SavingLogRepository(BaseRepository[SavingLog]):
    """Repository for SavingLog with custom queries."""

    def __init__(self, db):
        super().__init__(db, SavingLog)

    def get_by_saving(self, saving_id: int) -> list[SavingLog]:
        stmt = (
            select(SavingLog)
            .where(
                SavingLog.saving_id == saving_id,
                SavingLog.deleted_at.is_(None),
            )
            .order_by(SavingLog.date, SavingLog.id)
        )
        return list(self.db.execute(stmt).scalars().all())
