"""Service for Income implementing CRUD operations."""
import re
from typing import List, Optional
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from repositories.incomes.income_repository import IncomeRepository
from schemas.incomes.income_schema import IncomeCreate, IncomeRead, IncomeUpdate
from models import Income, CategoryRule, TransactionEnum
from services.core.base_service import BaseService
from services.core.dedup_service import generate_dedup_hash
from services.finance.account_balance_service import AccountBalanceService
from services.logs.logger_service import setup_logger

logger = setup_logger("income_service")


class IncomeService(BaseService[Income, IncomeRead, IncomeCreate, IncomeUpdate]):
    """Service for Income domain logic."""

    def __init__(self, db: Session, user_id: int | None = None):
        super().__init__(
            db=db,
            model=Income,
            repository=IncomeRepository(db),
            read_schema=IncomeRead
        )
        self.user_id = user_id
        self.balance_service = AccountBalanceService(db)

    def get_all(self, page: int = 1, per_page: int = 50):
        if self.user_id is not None:
            return self.get_by_user(self.user_id)
        return super().get_all(page=page, per_page=per_page)

    def get_all_unpaginated(self):
        if self.user_id is not None:
            return self.get_by_user(self.user_id)
        return super().get_all_unpaginated()

    @staticmethod
    def _to_income_model_kwargs(data: IncomeCreate) -> dict:
        """
        Keep only fields that exist in Income ORM model.
        This avoids runtime errors with extra schema fields.
        """
        payload = data.model_dump()
        allowed = {
            "name",
            "description",
            "amount",
            "date",
            "currency",
            "source_id",
            "category_id",
            "account_id",
            "ignore_in_analysis",
            "card_id",
            "is_personal",
            "user_id",
        }
        return {k: v for k, v in payload.items() if k in allowed}

    def create(self, data: IncomeCreate, user_id: int | None = None) -> IncomeRead:
        is_valid, error = self.repository.validate_foreign_keys(
            source_id=data.source_id,
            category_id=data.category_id,
            account_id=data.account_id,
        )
        if not is_valid:
            raise ValueError(f"Invalid foreign key: {error}")

        dedup_hash = generate_dedup_hash(
            account_id=data.account_id,
            txn_date=data.date,
            amount=data.amount,
            description=data.description,
        )

        kwargs = self._to_income_model_kwargs(data)
        if user_id is not None:
            kwargs["user_id"] = user_id
        obj = Income(**kwargs, dedup_hash=dedup_hash)

        try:
            with self.db.begin_nested():
                obj = self.repository.create(obj)
            self.balance_service.recalculate_many(
                {data.account_id},
                forced_income_ids={obj.id},
            )
            self.db.commit()
        except IntegrityError as e:
            self.db.rollback()
            if 'uq_incomes_account_dedup_hash' in str(e.orig):
                raise ValueError("DUPLICATE_TRANSACTION")
            raise

        return IncomeRead.model_validate(obj)

    def update(self, id: int, data: IncomeUpdate, current_user_id: int | None = None, current_user_role: str | None = None) -> Optional[IncomeRead]:
        """
        Update an income. When the user corrects the category and no active
        rule covers the description, learn a low-priority rule so future
        imports categorize this description automatically.
        """
        with self.db.begin_nested():
            existing = self.repository.get_by_id(id)
            if not existing:
                return None

            # Ownership check: non-admin users can only update own records
            if current_user_role != "administrator" and current_user_id is not None:
                if existing.user_id is not None and existing.user_id != current_user_id:
                    return None

            previous_category_id = existing.category_id
            previous_description = existing.description
            affected_accounts = {existing.account_id}
            for key, value in data.model_dump(exclude_unset=True).items():
                if hasattr(existing, key):
                    setattr(existing, key, value)
            affected_accounts.add(existing.account_id)
            self.db.flush()
            self.balance_service.recalculate_many(
                affected_accounts,
                forced_income_ids={existing.id},
            )
            result = self.read_schema.model_validate(existing)
        self.db.commit()

        if result is not None:
            update_data = data.model_dump(exclude_unset=True)
            category_changed = (
                "category_id" in update_data
                and update_data["category_id"] is not None
                and update_data["category_id"] != previous_category_id
            )
            if category_changed and previous_description:
                self._learn_category_rule(
                    description=previous_description,
                    category_id=update_data["category_id"],
                    transaction_type=TransactionEnum.INCOME,
                )

        return result

    def delete(self, id: int, current_user_id: int | None = None, current_user_role: str | None = None) -> bool:
        existing = self.repository.get_by_id(id)
        if existing is None:
            return False

        # Ownership check: non-admin users can only delete own records
        if current_user_role != "administrator" and current_user_id is not None:
            if existing.user_id is not None and existing.user_id != current_user_id:
                return False

        account_id = existing.account_id
        if not self.repository.delete(id):
            return False
        self.balance_service.recalculate_many({account_id})
        self.db.commit()
        return True

    # Domain-specific methods
    def get_by_user(self, user_id: int):
        """Get all incomes for a specific user."""
        incomes = self.repository.get_by_user(user_id)
        return [IncomeRead.model_validate(inc) for inc in incomes]

    def _learn_category_rule(
        self, description: str, category_id: int, transaction_type
    ) -> None:
        """Create an exact-match rule (low priority) if none covers the description."""
        try:
            from services.rules.categorization_service import CategorizationService

            categorizer = CategorizationService(self.db)
            already_covered = categorizer.categorize_transaction(
                description=description,
                transaction_type=transaction_type.value,
            )
            if already_covered is not None:
                return

            clean_description = description.strip()
            rule = CategoryRule(
                name=f"auto: {clean_description[:60]}",
                pattern=re.escape(clean_description),
                type=transaction_type,
                priority=10,  # learned rules stay below manual ones
                is_active=True,
                category_id=category_id,
            )
            with self.db.begin_nested():
                self.db.add(rule)
                self.db.flush()
            self.db.commit()
            logger.info(
                "Learned category rule for description (category_id=%s)", category_id
            )
        except Exception as e:
            self.db.rollback()
            logger.warning("Could not learn category rule: %s", e)

    # Ownership-aware methods
    def get_by_id_and_user(self, income_id: int, user_id: int, user_role: str) -> Optional[IncomeRead]:
        """Get income by id, filtered by user_id (admins bypass filter)."""
        income = self.repository.get_by_id(income_id)
        if not income:
            return None
        if user_role != "administrator" and income.user_id is not None and income.user_id != user_id:
            return None
        return IncomeRead.model_validate(income)

    def get_all_for_user(self, user_id: int, user_role: str, page: int = 1, per_page: int = 50) -> List[IncomeRead]:
        """Get all incomes, filtered by user_id (admins see all)."""
        if user_role == "administrator":
            incomes = self.repository.get_all(page=page, per_page=per_page)
        else:
            incomes = self.repository.get_by_user(user_id)
            start = (page - 1) * per_page
            incomes = incomes[start:start + per_page]
        return [IncomeRead.model_validate(inc) for inc in incomes]

    def create_batch_atomic(self, items: List[IncomeCreate], user_id: int | None = None) -> List[IncomeRead]:
        """Create multiple incomes atomically (all-or-nothing)."""
        if not items:
            return []

        for item in items:
            is_valid, error = self.repository.validate_foreign_keys(
                source_id=item.source_id,
                category_id=item.category_id,
                account_id=item.account_id,
            )
            if not is_valid:
                raise ValueError(f"Invalid foreign key: {error}")

        batch_seen = set()
        created_objects: List[Income] = []

        for item in items:
            dedup_hash = generate_dedup_hash(
                account_id=item.account_id,
                txn_date=item.date,
                amount=item.amount,
                description=item.description,
            )
            key = (item.account_id, dedup_hash)
            if key in batch_seen:
                continue
            batch_seen.add(key)

            if self.repository.exists_by_dedup(item.account_id, dedup_hash):
                continue

            kwargs = self._to_income_model_kwargs(item)
            if user_id is not None:
                kwargs["user_id"] = user_id
            obj = Income(**kwargs, dedup_hash=dedup_hash)

            # SAVEPOINT per row: a duplicate only rolls back its own insert.
            try:
                with self.db.begin_nested():
                    obj = self.repository.create(obj)
                created_objects.append(obj)
            except IntegrityError:
                continue

        self.balance_service.recalculate_many(
            {obj.account_id for obj in created_objects},
            forced_income_ids={obj.id for obj in created_objects},
        )
        self.db.commit()
        return [IncomeRead.model_validate(obj) for obj in created_objects]
