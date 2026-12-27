from typing import Dict, Any
from datetime import datetime, timedelta
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from repositories.expenses.expense_repository import ExpenseRepository
from repositories.incomes.income_repository import IncomeRepository
from models import Expense, Income, Transfer, TransferSide
from services.rules.categorization_service import CategorizationService
from services.core.dedup_service import (
    generate_dedup_hash,
    generate_ordinal_dedup_hash,
    generate_scoped_dedup_hash,
)
from schemas.imports.import_schema import BulkImportRequest
from db.database import atomic
from services.finance.account_balance_service import AccountBalanceService
from services.logs.logger_service import setup_logger

logger = setup_logger("import_service")


class ImportService:
    """
    Service handling bulk import orchestration across domains.
    
    Features:
    - Atomic database transaction (all or nothing)
    - Automatic categorization if category_id is null
    - Validation of foreign keys
    - Fallback to AI service for categorization
    """

    def __init__(self, db: Session):
        self.db = db
        self.expense_repo = ExpenseRepository(db)
        self.income_repo = IncomeRepository(db)
        self.categorization_service = CategorizationService(db)
        self.balance_service = AccountBalanceService(db)

    @staticmethod
    def _validate_ownership(db: Session, user_id: int, account_id: int) -> None:
        """Raise ValueError if the user does not own the given account."""
        from models import AccountUser
        stmt = select(AccountUser).where(
            AccountUser.user_id == user_id,
            AccountUser.account_id == account_id,
        )
        if db.execute(stmt).first() is None:
            raise ValueError(f"ACCOUNT_NOT_OWNED: {account_id}")

    def import_transactions_atomic(self, data: BulkImportRequest, user_id: int | None = None) -> Dict[str, Any]:
        """
        Creates both incomes and expenses in a single atomic database transaction.

        Behavior:
        - If category_id is null and auto_categorize=True → apply rules + AI
        - If categorization fails → category_id remains null
        - If any FK validation fails → raise ValueError (transaction rolls back)
        - All transactions must pass validation or entire import fails

        Args:
            data: BulkImportRequest with expenses and incomes
            user_id: When set, verifies that every touched account belongs to this user.

        Returns:
            Dict with counts of created resources

        Raises:
            ValueError: If any foreign key validation fails
        """
        with atomic(self.db):
            # Step 1: Auto-categorize transactions if needed.
            # Uses the *_with_flags variant so category rules ALSO apply
            # source rules and the ignore_in_analysis flag independently.
            if data.auto_categorize:
                for expense in data.expenses:
                    if expense.category_id is None and expense.description:
                        flags = self.categorization_service.categorize_transaction_with_flags(
                            description=expense.description,
                            transaction_type="expense"
                        )
                        expense.category_id = flags["category_id"]
                        if expense.source_id is None and flags["source_id"]:
                            expense.source_id = flags["source_id"]
                        if flags["ignore_in_analysis"]:
                            expense.ignore_in_analysis = True

                for income in data.incomes:
                    if income.category_id is None and income.description:
                        flags = self.categorization_service.categorize_transaction_with_flags(
                            description=income.description,
                            transaction_type="income"
                        )
                        income.category_id = flags["category_id"]
                        if income.source_id is None and flags["source_id"]:
                            income.source_id = flags["source_id"]
                        if flags["ignore_in_analysis"]:
                            income.ignore_in_analysis = True

            # Step 1b: Validate ownership when user_id is provided
            if user_id is not None:
                seen_accounts: set[int] = set()
                for item in data.expenses:
                    if item.account_id is not None and item.account_id not in seen_accounts:
                        self._validate_ownership(self.db, user_id, item.account_id)
                        seen_accounts.add(item.account_id)
                for item in data.incomes:
                    if item.account_id is not None and item.account_id not in seen_accounts:
                        self._validate_ownership(self.db, user_id, item.account_id)
                        seen_accounts.add(item.account_id)

            # Step 2: Validate foreign keys for all expenses
            for item in data.expenses:
                if item.transfer_account_id is not None:
                    continue
                # category_id can be None now (needs_review)
                is_valid, error = self.expense_repo.validate_foreign_keys(
                    user_id=item.user_id,
                    source_id=item.source_id,
                    category_id=item.category_id,  # Can be None
                    account_id=item.account_id
                )
                if not is_valid:
                    raise ValueError(f"Expense FK error: {error}")

            # Step 3: Validate foreign keys for all incomes
            for item in data.incomes:
                if item.transfer_account_id is not None:
                    continue
                # category_id can be None now (needs_review)
                is_valid, error = self.income_repo.validate_foreign_keys(
                    source_id=item.source_id,
                    category_id=item.category_id,  # Can be None
                    account_id=item.account_id
                )
                if not is_valid:
                    raise ValueError(f"Income FK error: {error}")

            # Internal transfers are imported by known side. Sides with a known
            # counterparty can be materialized without waiting for the other
            # statement row.
            skipped_expense_items: set[int] = set()
            skipped_income_items: set[int] = set()
            affected_accounts: set[int] = set()

            for expense in data.expenses:
                if expense.transfer_direction != "out" or expense.account_id is None:
                    continue
                expense_date = (
                    datetime.fromisoformat(expense.date).date()
                    if isinstance(expense.date, str)
                    else expense.date
                )
                base_hash = generate_dedup_hash(
                    account_id=expense.account_id,
                    txn_date=expense_date,
                    amount=expense.amount,
                    description=expense.description,
                )
                dedup_hash = generate_scoped_dedup_hash(base_hash, "transfer|out")
                existing = self.db.scalar(
                    select(TransferSide).where(
                        TransferSide.dedup_hash == dedup_hash,
                        TransferSide.deleted_at.is_(None),
                    )
                )
                if existing is None:
                    existing = TransferSide(
                        date=expense_date,
                        amount=expense.amount,
                        description=expense.description,
                        direction="out",
                        account_id=expense.account_id,
                        counterpart_account_id=expense.transfer_account_id,
                        dedup_hash=dedup_hash,
                    )
                    self.db.add(existing)
                    self.db.flush()
                elif expense.transfer_account_id is not None:
                    existing.counterpart_account_id = expense.transfer_account_id
                skipped_expense_items.add(id(expense))
                affected_accounts.update({expense.account_id})
                if expense.transfer_account_id is not None:
                    affected_accounts.add(expense.transfer_account_id)

            for income in data.incomes:
                if income.transfer_direction != "in" or income.account_id is None:
                    continue
                income_date = (
                    datetime.fromisoformat(income.date).date()
                    if isinstance(income.date, str)
                    else income.date
                )
                base_hash = generate_dedup_hash(
                    account_id=income.account_id,
                    txn_date=income_date,
                    amount=income.amount,
                    description=income.description,
                )
                dedup_hash = generate_scoped_dedup_hash(base_hash, "transfer|in")
                existing = self.db.scalar(
                    select(TransferSide).where(
                        TransferSide.dedup_hash == dedup_hash,
                        TransferSide.deleted_at.is_(None),
                    )
                )
                if existing is None:
                    existing = TransferSide(
                        date=income_date,
                        amount=income.amount,
                        description=income.description,
                        direction="in",
                        account_id=income.account_id,
                        counterpart_account_id=income.transfer_account_id,
                        dedup_hash=dedup_hash,
                    )
                    self.db.add(existing)
                    self.db.flush()
                elif income.transfer_account_id is not None:
                    existing.counterpart_account_id = income.transfer_account_id
                skipped_income_items.add(id(income))
                affected_accounts.update({income.account_id})
                if income.transfer_account_id is not None:
                    affected_accounts.add(income.transfer_account_id)

            unmatched_out = list(self.db.scalars(
                select(TransferSide).where(
                    TransferSide.direction == "out",
                    TransferSide.matched_transfer_id.is_(None),
                    TransferSide.deleted_at.is_(None),
                )
            ).all())
            unmatched_in = list(self.db.scalars(
                select(TransferSide).where(
                    TransferSide.direction == "in",
                    TransferSide.matched_transfer_id.is_(None),
                    TransferSide.deleted_at.is_(None),
                )
            ).all())

            for out_side in unmatched_out:
                for in_side in unmatched_in:
                    if in_side.matched_transfer_id is not None:
                        continue
                    if abs((in_side.date - out_side.date).days) > 2:
                        continue
                    if Decimal(str(in_side.amount)) != Decimal(str(out_side.amount)):
                        continue
                    if (
                        out_side.counterpart_account_id is not None
                        and out_side.counterpart_account_id != in_side.account_id
                    ):
                        continue
                    if (
                        in_side.counterpart_account_id is not None
                        and in_side.counterpart_account_id != out_side.account_id
                    ):
                        continue

                    transfer = self.db.scalar(
                        select(Transfer).where(
                            Transfer.date == out_side.date,
                            Transfer.amount == out_side.amount,
                            Transfer.from_account_id == out_side.account_id,
                            Transfer.to_account_id == in_side.account_id,
                            Transfer.deleted_at.is_(None),
                        )
                    )
                    if transfer is None:
                        transfer = Transfer(
                            date=out_side.date,
                            amount=out_side.amount,
                            description=out_side.description or in_side.description,
                            from_account_id=out_side.account_id,
                            to_account_id=in_side.account_id,
                        )
                        self.db.add(transfer)
                        self.db.flush()
                    out_side.matched_transfer_id = transfer.id
                    in_side.matched_transfer_id = transfer.id
                    affected_accounts.update({out_side.account_id, in_side.account_id})
                    break

            self.db.flush()
            self._materialize_known_transfer_sides(affected_accounts)

            # Step 4: Deduplicate and insert.
            # Dedup scheme: each row gets a deterministic ordinal = its
            # position within its "family" (same account + date + amount +
            # description) IN THIS FILE. Occurrence 0 keeps the base hash
            # (legacy compatibility); occurrence N is stored as a re-hash of
            # '<base>|<N>' (64 chars, fits the VARCHAR(64) column).
            # Bank exports list whole days, so any export covering a day
            # contains ALL of that day's transactions: file position is
            # therefore stable across exports. Re-importing the same file
            # reproduces the same ordinals → everything is a duplicate
            # (idempotency), while a second identical coffee on the same day
            # gets its own slot and is no longer lost.
            inserted_expenses = 0
            inserted_incomes = 0
            duplicates = 0
            expense_family_positions: Dict[Any, int] = {}
            income_family_positions: Dict[Any, int] = {}
            affected_expense_ids: set[int] = set()
            affected_income_ids: set[int] = set()

            for item in data.expenses:
                if id(item) in skipped_expense_items:
                    continue
                date = item.date
                if isinstance(date, str):
                    date = datetime.fromisoformat(date)

                base_hash = generate_dedup_hash(
                    account_id=item.account_id,
                    txn_date=date,
                    amount=item.amount,
                    description=item.description
                )

                family_key = (item.account_id, base_hash)
                position = expense_family_positions.get(family_key, 0)
                expense_family_positions[family_key] = position + 1

                dedup_hash = generate_ordinal_dedup_hash(base_hash, position)

                existing = self.expense_repo.get_by_dedup_including_deleted(item.account_id, dedup_hash)
                if existing is not None:
                    if existing.deleted_at is not None:
                        # Soft-deleted row holds the UNIQUE slot: revive it with
                        # the statement's data instead of failing as "duplicate".
                        existing.deleted_at = None
                        existing.name = item.name
                        existing.description = item.description
                        existing.amount = item.amount
                        existing.date = date
                        existing.currency = item.currency
                        existing.user_id = item.user_id
                        existing.source_id = item.source_id
                        existing.category_id = item.category_id
                        existing.card_id = item.card_id
                        existing.ignore_in_analysis = bool(item.ignore_in_analysis)
                        inserted_expenses += 1
                        affected_accounts.add(existing.account_id)
                        affected_expense_ids.add(existing.id)
                    else:
                        duplicates += 1
                    continue

                obj = Expense(
                    name=item.name,
                    description=item.description,
                    amount=item.amount,
                    date=date,
                    currency=item.currency,
                    user_id=item.user_id,
                    source_id=item.source_id,
                    category_id=item.category_id,
                    account_id=item.account_id,
                    card_id=item.card_id,
                    ignore_in_analysis=bool(item.ignore_in_analysis),
                    dedup_hash=dedup_hash
                )

                try:
                    with self.db.begin_nested():
                        self.db.add(obj)
                        self.db.flush()
                    inserted_expenses += 1
                    affected_accounts.add(obj.account_id)
                    affected_expense_ids.add(obj.id)
                except IntegrityError as e:
                    if 'uq_expenses_account_dedup_hash' in str(e.orig):
                        duplicates += 1
                    else:
                        # Any other constraint violation (NOT NULL, FK...) must
                        # not be silently counted as a duplicate.
                        raise ValueError(f"Expense constraint error: {e.orig}")

            for item in data.incomes:
                if id(item) in skipped_income_items:
                    continue
                date = item.date
                if isinstance(date, str):
                    date = datetime.fromisoformat(date)

                base_hash = generate_dedup_hash(
                    account_id=item.account_id,
                    txn_date=date,
                    amount=item.amount,
                    description=item.description
                )

                family_key = (item.account_id, base_hash)
                position = income_family_positions.get(family_key, 0)
                income_family_positions[family_key] = position + 1

                dedup_hash = generate_ordinal_dedup_hash(base_hash, position)

                existing = self.income_repo.get_by_dedup_including_deleted(item.account_id, dedup_hash)
                if existing is not None:
                    if existing.deleted_at is not None:
                        # Soft-deleted row holds the UNIQUE slot: revive it with
                        # the statement's data instead of failing as "duplicate".
                        existing.deleted_at = None
                        existing.description = item.description
                        existing.amount = item.amount
                        existing.date = date
                        existing.currency = item.currency
                        existing.source_id = item.source_id
                        existing.category_id = item.category_id
                        existing.ignore_in_analysis = bool(item.ignore_in_analysis)
                        inserted_incomes += 1
                        affected_accounts.add(existing.account_id)
                        affected_income_ids.add(existing.id)
                    else:
                        duplicates += 1
                    continue

                obj = Income(
                    description=item.description,
                    amount=item.amount,
                    date=date,
                    currency=item.currency,
                    source_id=item.source_id,
                    category_id=item.category_id,
                    account_id=item.account_id,
                    ignore_in_analysis=bool(item.ignore_in_analysis),
                    dedup_hash=dedup_hash
                )

                try:
                    with self.db.begin_nested():
                        self.db.add(obj)
                        self.db.flush()
                    inserted_incomes += 1
                    affected_accounts.add(obj.account_id)
                    affected_income_ids.add(obj.id)
                except IntegrityError as e:
                    if 'uq_incomes_account_dedup_hash' in str(e.orig):
                        duplicates += 1
                    else:
                        # Any other constraint violation (NOT NULL, FK...) must
                        # not be silently counted as a duplicate.
                        raise ValueError(f"Income constraint error: {e.orig}")

            self.balance_service.recalculate_many(
                affected_accounts,
                forced_expense_ids=affected_expense_ids,
                forced_income_ids=affected_income_ids,
            )
            total = len(data.expenses) + len(data.incomes)
            logger.info(f"Import complete: {inserted_expenses + inserted_incomes} inserted, {duplicates} duplicates")

            return {
                "inserted": inserted_expenses + inserted_incomes,
                "duplicates": duplicates,
                "total": total
            }

    def _materialize_known_transfer_sides(self, affected_accounts: set[int]) -> None:
        pending_sides = self.db.scalars(
            select(TransferSide)
            .where(
                TransferSide.matched_transfer_id.is_(None),
                TransferSide.counterpart_account_id.is_not(None),
                TransferSide.deleted_at.is_(None),
            )
            .order_by(TransferSide.id)
        ).all()

        for side in pending_sides:
            if side.matched_transfer_id is not None:
                continue

            if side.direction == "out":
                from_account_id = side.account_id
                to_account_id = side.counterpart_account_id
            elif side.direction == "in":
                from_account_id = side.counterpart_account_id
                to_account_id = side.account_id
            else:
                raise ValueError(f"Invalid transfer side direction: {side.direction}")

            if from_account_id == to_account_id:
                raise ValueError("A transfer cannot have the same source and destination account")

            candidate_transfers = self.db.scalars(
                select(Transfer)
                .where(
                    Transfer.amount == side.amount,
                    Transfer.from_account_id == from_account_id,
                    Transfer.to_account_id == to_account_id,
                    Transfer.deleted_at.is_(None),
                )
                .where(
                    Transfer.date >= side.date - timedelta(days=2),
                    Transfer.date <= side.date + timedelta(days=2),
                )
                .order_by(Transfer.id)
            ).all()
            opposite_direction = "in" if side.direction == "out" else "out"
            opposite_account_id = (
                to_account_id if side.direction == "out" else from_account_id
            )
            transfers_with_opposite_side = []
            for candidate in candidate_transfers:
                opposite_side_exists = self.db.scalar(
                    select(TransferSide.id)
                    .where(
                        TransferSide.matched_transfer_id == candidate.id,
                        TransferSide.direction == opposite_direction,
                        TransferSide.account_id == opposite_account_id,
                        TransferSide.amount == side.amount,
                        TransferSide.date >= side.date - timedelta(days=2),
                        TransferSide.date <= side.date + timedelta(days=2),
                        TransferSide.deleted_at.is_(None),
                    )
                    .limit(1)
                )
                if opposite_side_exists is not None:
                    transfers_with_opposite_side.append(candidate)

            transfer = min(
                transfers_with_opposite_side,
                key=lambda candidate: (
                    abs((candidate.date - side.date).days),
                    candidate.id,
                ),
                default=None,
            )
            if transfer is None:
                transfer = next(
                    (
                        candidate
                        for candidate in candidate_transfers
                        if candidate.date == side.date
                    ),
                    None,
                )
            if transfer is None:
                transfer = Transfer(
                    date=side.date,
                    amount=side.amount,
                    description=side.description,
                    from_account_id=from_account_id,
                    to_account_id=to_account_id,
                )
                self.db.add(transfer)
                self.db.flush()

            side.matched_transfer_id = transfer.id
            affected_accounts.update({from_account_id, to_account_id})
            self.db.flush()
