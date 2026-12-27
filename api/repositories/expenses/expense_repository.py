"""Expense-specific repository with business logic for expense access."""
from decimal import Decimal
from typing import Optional, List
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload
from models import Expense, Source, ExpensesCategory, Account, User
from repositories.core.base_repository import BaseRepository


class ExpenseRepository(BaseRepository[Expense]):
    """Repository for Expense entity with custom queries."""

    def __init__(self, db: Session):
        super().__init__(db, Expense)

    def get_all(self, page: int = 1, per_page: int = 50):
        stmt = self._base_query().options(selectinload(Expense.user)).offset((page - 1) * per_page).limit(per_page)
        return self.db.execute(stmt).scalars().all()

    def get_by_user(self, user_id: int) -> List[Expense]:
        """Get all expenses for a specific user."""
        stmt = self._base_query().where(Expense.user_id == user_id)
        return list(self.db.execute(stmt).scalars().all())

    def get_by_id_and_user(self, expense_id: int, user_id: int) -> Optional[Expense]:
        """Get expense by id and user_id."""
        stmt = self._base_query().where(
            Expense.id == expense_id,
            Expense.user_id == user_id
        )
        return self.db.execute(stmt).scalars().one_or_none()

    def get_by_category(self, category_id: int) -> List[Expense]:
        """Get all expenses in a specific category."""
        stmt = self._base_query().where(Expense.category_id == category_id)
        return list(self.db.execute(stmt).scalars().all())

    def get_by_source(self, source_id: int) -> List[Expense]:
        """Get all expenses from a specific source."""
        stmt = self._base_query().where(Expense.source_id == source_id)
        return list(self.db.execute(stmt).scalars().all())

    def get_by_date_range(self, user_id: int, start_date, end_date) -> List[Expense]:
        """Get expenses for a user within a date range."""
        stmt = self._base_query().where(
            Expense.user_id == user_id,
            Expense.date >= start_date,
            Expense.date <= end_date
        )
        return list(self.db.execute(stmt).scalars().all())

    # Validation methods
    def source_exists(self, source_id: int) -> bool:
        """Check if source exists."""
        stmt = select(Source).where(Source.id == source_id)
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def category_exists(self, category_id: int) -> bool:
        """Check if expense category exists."""
        stmt = select(ExpensesCategory).where(ExpensesCategory.id == category_id)
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def account_exists(self, account_id: int) -> bool:
        """Check if account exists."""
        stmt = select(Account).where(Account.id == account_id)
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def exists_by_dedup(self, account_id: int, dedup_hash: str) -> bool:
        """Check if a transaction with this account_id + dedup_hash already exists."""
        stmt = self._base_query().where(
            Expense.account_id == account_id,
            Expense.dedup_hash == dedup_hash
        )
        return self.db.execute(stmt).scalar_one_or_none() is not None

    def get_by_dedup_including_deleted(self, account_id: int, dedup_hash: str) -> Optional[Expense]:
        """
        Find a transaction by dedup hash INCLUDING soft-deleted rows.

        The UNIQUE (account_id, dedup_hash) constraint covers deleted rows too,
        so a soft-deleted transaction blocks re-import forever unless we can
        find and revive it.
        """
        stmt = select(Expense).where(
            Expense.account_id == account_id,
            Expense.dedup_hash == dedup_hash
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
            select(func.coalesce(func.sum(Expense.amount), 0))
            .where(
                Expense.account_id == account_id,
                Expense.deleted_at.is_(None),
                or_(
                    Expense.date > checkpoint_date,
                    and_(
                        Expense.date == checkpoint_date,
                        Expense.created_at >= checkpoint_created_at,
                    ),
                ),
            )
        )
        if excluded_ids:
            stmt = stmt.where(Expense.id.notin_(excluded_ids))
        return Decimal(str(self.db.execute(stmt).scalar_one()))

    def total_forced_after_checkpoint(
        self,
        account_id: int,
        checkpoint_date,
        transaction_ids: set[int],
    ):
        if not transaction_ids:
            return Decimal("0")
        stmt = select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.id.in_(transaction_ids),
            Expense.account_id == account_id,
            Expense.deleted_at.is_(None),
            Expense.date >= checkpoint_date,
        )
        return Decimal(str(self.db.execute(stmt).scalar_one()))

    def validate_foreign_keys(self, source_id: int, category_id: Optional[int], account_id: int, user_id: Optional[int] = None) -> tuple[bool, Optional[str]]:
        """
        Validate all foreign keys at once.
        category_id can be None for auto-categorization (needs_review status).
        user_id can be provided for additional validation.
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
