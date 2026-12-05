"""Repository for Account entity following segregated interfaces."""
from sqlalchemy import exists, select
from sqlalchemy.orm import selectinload
from repositories.core.base_repository import BaseRepository
from models import Account, AccountUser


class AccountRepository(BaseRepository[Account]):
    """Repository for Account with custom queries."""

    def __init__(self, db):
        super().__init__(db, Account)

    def get_by_id(self, id: int):
        stmt = self._base_query().options(selectinload(Account.users)).where(Account.id == id)
        return self.db.execute(stmt).scalars().one_or_none()

    def get_all(self, page: int = 1, per_page: int = 50):
        stmt = self._base_query().options(selectinload(Account.users)).offset((page - 1) * per_page).limit(per_page)
        return self.db.execute(stmt).scalars().all()

    def find_by_iban(self, iban: str):
        stmt = self._base_query().where(Account.iban == iban)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_for_wealth(self, user_id: int | None = None) -> list[Account]:
        stmt = (
            self._base_query()
            .options(selectinload(Account.users))
            .order_by(Account.name)
        )
        if user_id is not None:
            stmt = stmt.where(exists(
                select(AccountUser.id).where(
                    AccountUser.account_id == Account.id,
                    AccountUser.user_id == user_id,
                    AccountUser.deleted_at.is_(None),
                )
            ))
        return list(self.db.execute(stmt).scalars().all())

    def lock_by_ids(self, account_ids: set[int]) -> dict[int, Account]:
        if not account_ids:
            return {}
        stmt = (
            self._base_query()
            .where(Account.id.in_(account_ids))
            .order_by(Account.id)
            .with_for_update()
        )
        return {
            account.id: account
            for account in self.db.execute(stmt).scalars().all()
        }
