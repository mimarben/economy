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

    def latest_checkpoint(
        self,
        account_id: int,
        checkpoint_sources: set[str],
    ) -> AccountBalanceLog | None:
        stmt = (
            self._base_query()
            .where(
                AccountBalanceLog.account_id == account_id,
                AccountBalanceLog.source.in_(checkpoint_sources),
            )
            .order_by(
                AccountBalanceLog.date.desc(),
                AccountBalanceLog.created_at.desc(),
                AccountBalanceLog.id.desc(),
            )
            .limit(1)
        )
        return self.db.execute(stmt).scalars().one_or_none()
