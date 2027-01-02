"""Repository for Income entity following segregated interfaces."""
from decimal import Decimal
from typing import List, Optional
from sqlalchemy import and_, func, or_, select
from repositories.core.base_repository import BaseRepository
from models import Income, Source, IncomesCategory, Account


class IncomeRepository(BaseRepository[Income]):
    """Repository for Income with custom queries."""

    def __init__(self, db):
        super().__init__(db, Income)

    def get_by_user(self, user_id: int) -> List[Income]:
        """Get all incomes for a specific user."""
        stmt = self._base_query().where(Income.user_id == user_id)
        return list(self.db.execute(stmt).scalars().all())

    def get_by_id_and_user(self, income_id: int, user_id: int) -> Optional[Income]:
        """Get income by id and user_id."""
        stmt = self._base_query().where(
            Income.id == income_id,
            Income.user_id == user_id
        )
        return self.db.execute(stmt).scalars().one_or_none()

    def source_exists(self, source_id: int) -> bool:
        stmt = select(Source).where(Source.id == source_id)
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def category_exists(self, category_id: int) -> bool:
        stmt = select(IncomesCategory).where(IncomesCategory.id == category_id)
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def is_dividend_category(self, category_id: int | None) -> bool:
        stmt = select(IncomesCategory.id).where(
            IncomesCategory.id == category_id,
            func.lower(func.trim(IncomesCategory.name)).in_(
                (
                    "dividendo",
                    "dividendos",
                    "dividend",
                    "dividends",
                    "dividendos (inversion)",
                    "dividendos (inversión)",
                    "dividends (investment)",
                )
            ),
        )
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def account_exists(self, account_id: int) -> bool:
        stmt = select(Account).where(Account.id == account_id)
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def exists_by_dedup(self, account_id: int, dedup_hash: str) -> bool:
        stmt = self._base_query().where(
            Income.account_id == account_id,
            Income.dedup_hash == dedup_hash
        )
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def get_by_dedup_including_deleted(self, account_id: int, dedup_hash: str) -> Optional[Income]:
        """
        Find a transaction by dedup hash INCLUDING soft-deleted rows.

        The UNIQUE (account_id, dedup_hash) constraint covers deleted rows too,
        so a soft-deleted transaction blocks re-import forever unless we can
        find and revive it.
        """
        stmt = select(Income).where(
            Income.account_id == account_id,
            Income.dedup_hash == dedup_hash
        )
        return self.db.execute(stmt).scalars().one_or_none()

    def total_after_checkpoint(
        self,
        account_id: int,
        checkpoint_date,
        checkpoint_created_at,
        excluded_ids: set[int] | None = None,
    ):
        stmt = (
            select(func.coalesce(func.sum(Income.amount), 0))
            .where(
                Income.account_id == account_id,
                Income.deleted_at.is_(None),
                or_(
                    Income.date > checkpoint_date,
                    and_(
                        Income.date == checkpoint_date,
                        Income.created_at >= checkpoint_created_at,
                    ),
                ),
            )
        )
        if excluded_ids:
            stmt = stmt.where(Income.id.notin_(excluded_ids))
        return Decimal(str(self.db.execute(stmt).scalar_one()))

    def total_forced_after_checkpoint(
        self,
        account_id: int,
        checkpoint_date,
        transaction_ids: set[int],
    ):
        if not transaction_ids:
            return Decimal("0")
        stmt = select(func.coalesce(func.sum(Income.amount), 0)).where(
            Income.id.in_(transaction_ids),
            Income.account_id == account_id,
            Income.deleted_at.is_(None),
            Income.date >= checkpoint_date,
        )
        return Decimal(str(self.db.execute(stmt).scalar_one()))

    def validate_foreign_keys(
        self,
        source_id: int,
        category_id: Optional[int],
        account_id: int
    ) -> tuple[bool, Optional[str]]:
        """
        Validate all foreign keys at once.
        category_id can be None for auto-categorization (needs_review status).
        Returns: (is_valid, error_message)
        """
        if not self.source_exists(source_id):
            return False, "SOURCE_NOT_FOUND"
        # category_id can be None (needs_review)
        if category_id is not None and not self.category_exists(category_id):
            return False, "CATEGORY_NOT_FOUND"
        if not self.account_exists(account_id):
            return False, "ACCOUNT_NOT_FOUND"
        return True, None
