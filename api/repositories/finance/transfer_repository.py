"""Repository for Transfer entity."""
from datetime import date as DateType, datetime
from decimal import Decimal

from sqlalchemy import and_, func, or_, select

from models import Transfer
from repositories.core.base_repository import BaseRepository


class TransferRepository(BaseRepository[Transfer]):
    """Repository for Transfer with custom queries."""

    def __init__(self, db):
        super().__init__(db, Transfer)

    def total_sent_after_checkpoint(
        self,
        account_id: int,
        checkpoint_date: DateType,
        checkpoint_created_at: datetime,
    ) -> Decimal:
        """Sum of transfers sent FROM this account after the checkpoint."""
        stmt = (
            select(func.coalesce(func.sum(Transfer.amount), 0))
            .where(
                Transfer.from_account_id == account_id,
                Transfer.deleted_at.is_(None),
                or_(
                    Transfer.date > checkpoint_date,
                    and_(
                        Transfer.date == checkpoint_date,
                        Transfer.created_at >= checkpoint_created_at,
                    ),
                ),
            )
        )
        result = self.db.execute(stmt).scalar()
        return Decimal(str(result or 0))

    def total_received_after_checkpoint(
        self,
        account_id: int,
        checkpoint_date: DateType,
        checkpoint_created_at: datetime,
    ) -> Decimal:
        """Sum of transfers received TO this account after the checkpoint."""
        stmt = (
            select(func.coalesce(func.sum(Transfer.amount), 0))
            .where(
                Transfer.to_account_id == account_id,
                Transfer.deleted_at.is_(None),
                or_(
                    Transfer.date > checkpoint_date,
                    and_(
                        Transfer.date == checkpoint_date,
                        Transfer.created_at >= checkpoint_created_at,
                    ),
                ),
            )
        )
        result = self.db.execute(stmt).scalar()
        return Decimal(str(result or 0))