"""Servicio de importación optimizado con detección inteligente de traspasos."""

from typing import Dict, Any, List, Optional
from datetime import datetime
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from repositories.expenses.expense_repository import ExpenseRepository
from repositories.incomes.income_repository import IncomeRepository
from repositories.finance.account_repository import AccountRepository
from repositories.investments.investment_log_repository import InvestmentLogRepository
from repositories.investments.investment_repository import InvestmentRepository
from models import ActionEnum, Expense, Income, Transfer, TransferSide
from services.rules.categorization_service import CategorizationService
from services.core.dedup_service import (
    generate_dedup_hash,
    generate_ordinal_dedup_hash,
    generate_scoped_dedup_hash,
)
from schemas.imports.import_schema import BulkImportRequest
from schemas.investments.investment_log_schema import InvestmentLogCreate
from db.database import atomic
from services.finance.account_balance_service import AccountBalanceService
from services.investments.investment_log_service import InvestmentLogService
from services.logs.logger_service import setup_logger

logger = setup_logger("import_service")


class ImportService:
    """
    Service handling bulk import with optimized transfer logic.
    
    Transferencias (TRASPASOS):
    - Se detectan por descripción: "traspaso", "transferencia", etc.
    - amount < 0: traspaso SALIENTE (de la cuenta seleccionada)
    - amount >= 0: traspaso ENTRANTE (a la cuenta seleccionada)
    - La cuenta de la fila y transfer_counterparty_account_id identifican ambas cuentas
    - Ambos lados son obligatorios para importar un traspaso
    """

    def __init__(self, db: Session):
        self.db = db
        self.expense_repo = ExpenseRepository(db)
        self.income_repo = IncomeRepository(db)
        self.account_repo = AccountRepository(db)
        self.investment_repo = InvestmentRepository(db)
        self.investment_log_repo = InvestmentLogRepository(db)
        self.investment_log_service = InvestmentLogService(db)
        self.categorization_service = CategorizationService(db)
        self.balance_service = AccountBalanceService(db)

    def import_transactions_atomic(self, data: BulkImportRequest, user_id: int | None = None,
                                   selected_account_id: int | None = None) -> Dict[str, Any]:
        """
        Importa transacciones con detección inteligente de traspasos.
        
        Flujo:
        1. Clasificar transacciones (reglas + AI)
        2. Separar traspasos de gastos/ingresos normales
        3. Procesar traspasos con cuenta de destino/origen fija
        4. Procesar gastos/ingresos normales
        """
        with atomic(self.db):
            # Step 1: Auto-categorize
            if data.auto_categorize:
                for expense in data.expenses:
                    if expense.category_id is None and expense.description and not self._is_transfer(expense):
                        self._auto_categorize_transaction(expense, "expense")
                for income in data.incomes:
                    if income.category_id is None and income.description and not self._is_transfer(income):
                        self._auto_categorize_transaction(income, "income")

            # Step 2: Separate transfers
            regular_expenses, transfer_expenses = self._separate_transfers(data.expenses, "expense")
            regular_incomes, transfer_incomes = self._separate_transfers(data.incomes, "income")

            # Step 3: Process transfers
            affected_accounts = self._process_transfers(
                transfer_expenses, transfer_incomes, selected_account_id, user_id
            )

            # Step 4: Process regular expenses
            inserted_expenses, duplicate_expenses = self._bulk_insert_expenses(
                regular_expenses, user_id, selected_account_id, affected_accounts
            )

            # Step 5: Process regular incomes
            inserted_incomes, duplicate_incomes = self._bulk_insert_incomes(
                regular_incomes, user_id, selected_account_id, affected_accounts
            )

            # Step 6: Recalculate balances
            self.balance_service.recalculate_many(affected_accounts)

            total = len(data.expenses) + len(data.incomes)
            logger.info(f"Import complete: {inserted_expenses + inserted_incomes} inserted, "
                       f"{len(transfer_expenses) + len(transfer_incomes)} transfers, {total} total")

            return {
                "inserted": inserted_expenses + inserted_incomes,
                "duplicates": duplicate_expenses + duplicate_incomes,
                "transfers": len(transfer_expenses) + len(transfer_incomes),
                "total": total
            }

    def _separate_transfers(self, items: List, txn_type: str) -> tuple[List, List]:
        """Separate transfers from regular transactions."""
        regular = []
        transfers = []
        for item in items:
            if self._is_transfer(item):
                transfers.append(item)
            else:
                regular.append(item)
        return regular, transfers

    def _is_transfer(self, item: Any) -> bool:
        """Check if an item is a transfer."""
        transaction_type = getattr(item, "transaction_type", None)
        if transaction_type is not None:
            return transaction_type == "transfer"

        has_transfer = self._transfer_counterparty_id(item) is not None
        # O si la descripción indica traspaso
        is_desc = self._is_transfer_description(item.description) if item.description else False
        return has_transfer or is_desc

    @staticmethod
    def _transfer_counterparty_id(item: Any) -> int | None:
        return (
            getattr(item, "transfer_counterparty_account_id", None)
            or getattr(item, "transfer_account_id", None)
        )

    def _is_transfer_description(self, description: str) -> bool:
        """Detect transfer by description."""
        if not description:
            return False
        desc = str(description).lower()
        return any(p in desc for p in [
            'traspaso', 'transferencia', 'traspaso entre cuentas',
            'traspaso interno', 'traspaso emitido', 'traspaso recibido'
        ])

    def _process_transfers(self, transfer_expenses: List, transfer_incomes: List,
                          selected_account_id: int | None, user_id: int | None) -> set:
        """Process transfer transactions."""
        affected_accounts = set()
        
        # Process expense transfers (outgoing)
        for item in transfer_expenses:
            account_id = item.account_id or selected_account_id
            counterpart_account_id = self._transfer_counterparty_id(item)
            if not account_id:
                raise ValueError("TRANSFER_ACCOUNT_REQUIRED")
            if not counterpart_account_id:
                raise ValueError("TRANSFER_COUNTERPARTY_REQUIRED")
            if account_id == counterpart_account_id:
                raise ValueError("TRANSFER_ACCOUNTS_MUST_DIFFER")
            self._upsert_transfer_side(
                item=item,
                direction="out",
                account_id=account_id,
                counterpart_account_id=counterpart_account_id,
                user_id=user_id
            )
            affected_accounts.update({account_id, counterpart_account_id})

        # Process income transfers (incoming)
        for item in transfer_incomes:
            account_id = item.account_id or selected_account_id
            counterpart_account_id = self._transfer_counterparty_id(item)
            if not account_id:
                raise ValueError("TRANSFER_ACCOUNT_REQUIRED")
            if not counterpart_account_id:
                raise ValueError("TRANSFER_COUNTERPARTY_REQUIRED")
            if account_id == counterpart_account_id:
                raise ValueError("TRANSFER_ACCOUNTS_MUST_DIFFER")
            self._upsert_transfer_side(
                item=item,
                direction="in",
                account_id=account_id,
                counterpart_account_id=counterpart_account_id,
                user_id=user_id
            )
            affected_accounts.update({account_id, counterpart_account_id})

        # Match transfer sides
        self._match_transfer_sides(affected_accounts)
        
        return affected_accounts

    def _upsert_transfer_side(self, item: Any, direction: str, account_id: int,
                             counterpart_account_id: int | None, user_id: int | None) -> None:
        """Create or update TransferSide record."""
        if not counterpart_account_id:
            return

        item_date = item.date
        if isinstance(item_date, str):
            item_date = datetime.fromisoformat(item_date)

        base_hash = generate_dedup_hash(
            account_id=account_id,
            txn_date=item_date,
            amount=abs(item.amount),
            description=item.description,
        )
        dedup_hash = generate_scoped_dedup_hash(base_hash, f"transfer|{direction}")

        existing = self.db.scalar(
            select(TransferSide).where(
                TransferSide.dedup_hash == dedup_hash,
                TransferSide.deleted_at.is_(None),
            )
        )

        if existing:
            existing.counterpart_account_id = counterpart_account_id
            return

        transfer_side = TransferSide(
            date=item_date,
            amount=abs(item.amount),
            description=item.description,
            direction=direction,
            account_id=account_id,
            counterpart_account_id=counterpart_account_id,
            dedup_hash=dedup_hash,
        )

        if direction == "out" and user_id:
            transfer_side.user_id = user_id

        self.db.add(transfer_side)
        self.db.flush()

    def _match_transfer_sides(self, affected_accounts: set) -> None:
        """Match out and in sides to create Transfer records."""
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

                # Match criteria
                if abs((in_side.date - out_side.date).days) > 2:
                    continue
                if abs(float(in_side.amount) - float(out_side.amount)) > 0.01:
                    continue
                if out_side.counterpart_account_id != in_side.account_id:
                    continue
                if in_side.counterpart_account_id != out_side.account_id:
                    continue

                # Find or create Transfer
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

    def _auto_categorize_transaction(self, item: Any, txn_type: str) -> None:
        """Auto-categorize using rules + AI."""
        try:
            flags = self.categorization_service.categorize_transaction_with_flags(
                description=str(item.description or ''),
                transaction_type=txn_type
            )
            item.category_id = flags["category_id"]
            if item.source_id is None and flags["source_id"]:
                item.source_id = flags["source_id"]
            if flags["ignore_in_analysis"]:
                item.ignore_in_analysis = True
        except Exception as e:
            logger.warning(f"Auto-categorization failed: {e}")

    def _bulk_insert_expenses(self, expenses: List, user_id: int | None,
                             selected_account_id: int | None, affected_accounts: set) -> tuple[int, int]:
        """Insert expenses with deduplication."""
        inserted = 0
        duplicates = 0
        family_positions: Dict[Any, int] = {}

        for item in expenses:
            # Auto-cat if needed
            if item.category_id is None and item.description:
                self._auto_categorize_transaction(item, "expense")

            account_id = item.account_id or selected_account_id
            if not account_id:
                continue

            item_date = item.date
            if isinstance(item_date, str):
                item_date = datetime.fromisoformat(item_date)

            base_hash = generate_dedup_hash(
                account_id=account_id,
                txn_date=item_date,
                amount=abs(item.amount),
                description=item.description,
            )

            family_key = (account_id, base_hash)
            position = family_positions.get(family_key, 0)
            family_positions[family_key] = position + 1

            dedup_hash = generate_ordinal_dedup_hash(base_hash, position)

            existing = self.expense_repo.get_by_dedup_including_deleted(account_id, dedup_hash)

            if existing:
                if existing.deleted_at is not None:
                    existing.deleted_at = None
                    existing.name = str(item.description).strip()[:255]
                    existing.description = str(item.description).strip()
                    existing.amount = abs(item.amount)
                    existing.date = item_date
                    existing.currency = item.currency
                    existing.user_id = item.user_id or user_id
                    existing.source_id = item.source_id
                    existing.category_id = item.category_id
                    existing.card_id = item.card_id
                    existing.ignore_in_analysis = bool(item.ignore_in_analysis)
                    inserted += 1
                    affected_accounts.add(existing.account_id)
                else:
                    duplicates += 1
                continue

            obj = Expense(
                name=str(item.description).strip()[:255],
                description=str(item.description).strip(),
                amount=abs(item.amount),
                date=item_date,
                currency=item.currency,
                user_id=item.user_id or user_id,
                source_id=item.source_id,
                category_id=item.category_id,
                account_id=account_id,
                card_id=item.card_id,
                ignore_in_analysis=bool(item.ignore_in_analysis),
                dedup_hash=dedup_hash
            )

            try:
                with self.db.begin_nested():
                    self.db.add(obj)
                    self.db.flush()
                inserted += 1
                affected_accounts.add(obj.account_id)
            except IntegrityError as e:
                if 'uq_expenses_account_dedup_hash' not in str(e.orig):
                    raise ValueError(f"Expense constraint error: {e.orig}")

        return inserted, duplicates

    def _bulk_insert_incomes(self, incomes: List, user_id: int | None,
                            selected_account_id: int | None, affected_accounts: set) -> tuple[int, int]:
        """Insert incomes with deduplication."""
        inserted = 0
        duplicates = 0
        family_positions: Dict[Any, int] = {}
        investment_items = [item for item in incomes if item.investment_id is not None]
        accessible_investment_ids: set[int] = set()
        accessible_account_ids: set[int] = set()
        if investment_items:
            if user_id is None:
                raise ValueError("AUTH_FORBIDDEN")
            accessible_investment_ids = {
                int(row[0])
                for row in self.investment_repo.get_positions_for_user(user_id)
            }
            accessible_account_ids = {
                account.id
                for account in self.account_repo.get_for_wealth(user_id)
            }

        for item in incomes:
            if item.category_id is None and item.description:
                self._auto_categorize_transaction(item, "income")

            account_id = item.account_id or selected_account_id
            is_dividend = self.income_repo.is_dividend_category(item.category_id)
            if is_dividend and item.investment_id is None:
                raise ValueError("INVESTMENT_REQUIRED_FOR_DIVIDEND")

            if item.investment_id is not None:
                if not is_dividend:
                    raise ValueError("INVESTMENT_DIVIDEND_CATEGORY_REQUIRED")
                if item.amount <= 0:
                    raise ValueError("INVESTMENT_DIVIDEND_AMOUNT_REQUIRED")
                if not account_id or account_id not in accessible_account_ids:
                    raise ValueError("AUTH_FORBIDDEN")
                if item.investment_id not in accessible_investment_ids:
                    raise ValueError("INVESTMENT_NOT_FOUND")
                investment = self.investment_repo.get_by_id(item.investment_id)
                if investment is None:
                    raise ValueError("INVESTMENT_NOT_FOUND")
                investment_currency = getattr(
                    investment.currency, "value", investment.currency
                )
                if str(investment_currency).upper() != str(item.currency).upper():
                    raise ValueError("INVESTMENT_DIVIDEND_CURRENCY_MISMATCH")
                inserted_dividend, duplicate_dividend = self._import_investment_dividend(
                    item,
                    account_id,
                    family_positions,
                )
                inserted += inserted_dividend
                duplicates += duplicate_dividend
                if inserted_dividend:
                    affected_accounts.add(account_id)
                continue

            if not account_id:
                continue

            item_date = item.date
            if isinstance(item_date, str):
                item_date = datetime.fromisoformat(item_date)

            base_hash = generate_dedup_hash(
                account_id=account_id,
                txn_date=item_date,
                amount=abs(item.amount),
                description=item.description,
            )

            family_key = (account_id, base_hash)
            position = family_positions.get(family_key, 0)
            family_positions[family_key] = position + 1

            dedup_hash = generate_ordinal_dedup_hash(base_hash, position)

            existing = self.income_repo.get_by_dedup_including_deleted(account_id, dedup_hash)

            if existing:
                if existing.deleted_at is not None:
                    existing.deleted_at = None
                    existing.description = str(item.description).strip()
                    existing.amount = abs(item.amount)
                    existing.date = item_date
                    existing.currency = item.currency
                    existing.source_id = item.source_id
                    existing.category_id = item.category_id
                    existing.ignore_in_analysis = bool(item.ignore_in_analysis)
                    inserted += 1
                    affected_accounts.add(existing.account_id)
                else:
                    duplicates += 1
                continue

            obj = Income(
                description=str(item.description).strip(),
                amount=abs(item.amount),
                date=item_date,
                currency=item.currency,
                source_id=item.source_id,
                category_id=item.category_id,
                account_id=account_id,
                ignore_in_analysis=bool(item.ignore_in_analysis),
                dedup_hash=dedup_hash
            )

            try:
                with self.db.begin_nested():
                    self.db.add(obj)
                    self.db.flush()
                inserted += 1
                affected_accounts.add(obj.account_id)
            except IntegrityError as e:
                if 'uq_incomes_account_dedup_hash' not in str(e.orig):
                    raise ValueError(f"Income constraint error: {e.orig}")

        return inserted, duplicates

    def _import_investment_dividend(
        self,
        item,
        account_id: int,
        family_positions: Dict[Any, int],
    ) -> tuple[int, int]:
        """Persist one imported dividend as a single investment-log movement."""
        if not item.description or not item.description.strip():
            raise ValueError("INVESTMENT_DIVIDEND_DESCRIPTION_REQUIRED")

        item_date = item.date
        if isinstance(item_date, str):
            item_date = datetime.fromisoformat(item_date).date()
        elif isinstance(item_date, datetime):
            item_date = item_date.date()

        base_hash = generate_dedup_hash(
            account_id=account_id,
            txn_date=item_date,
            amount=item.amount,
            description=item.description,
        )
        # Keep this scope stable so pre-split imports retain the same dedup hash.
        scope = f"investment-interest|{item.investment_id}"
        scoped_hash = generate_scoped_dedup_hash(base_hash, scope)
        family_key = (account_id, item.investment_id, scoped_hash)
        position = family_positions.get(family_key, 0)
        family_positions[family_key] = position + 1
        dedup_hash = generate_ordinal_dedup_hash(scoped_hash, position)
        external_ref = f"import-dividend:{dedup_hash}"

        if self.investment_log_repo.get_by_external_ref(external_ref):
            return 0, 1

        log_data = InvestmentLogCreate(
            date=item_date,
            action=ActionEnum.DIVIDEND,
            investment_id=item.investment_id,
            source_account_id=account_id,
            invested_amount=Decimal(str(item.amount)),
            note=item.description.strip(),
            currency=item.currency,
            external_ref=external_ref,
        )
        try:
            with self.db.begin_nested():
                self.investment_log_service.create_in_transaction(log_data)
        except IntegrityError:
            if self.investment_log_repo.get_by_external_ref(external_ref):
                return 0, 1
            raise
        return 1, 0
