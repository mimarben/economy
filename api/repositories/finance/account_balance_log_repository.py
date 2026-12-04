from sqlalchemy import select

from models import AccountBalanceLog
from repositories.core.base_repository import BaseRepository


class AccountBalanceLogRepository(BaseRepository[AccountBalanceLog]):
    def __init__(self, db):
        super().__init__(db, AccountBalanceLog)

    def by_account(self, account_id: int) -> list[AccountBalanceLog]:
        stmt = (
            self._base_query()
            .where(AccountBalanceLog.account_id == account_id)
            .order_by(AccountBalanceLog.date, AccountBalanceLog.id)
        )
        return list(self.db.execute(stmt).scalars().all())
