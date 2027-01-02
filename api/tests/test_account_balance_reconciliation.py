from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from models import (
    Account,
    AccountBalanceLog,
    Bank,
    ExpensesCategory,
    IncomesCategory,
    Source,
    User,
    Transfer,
    TransferSide,
)
from models.core.enums import CurrencyEnum, SourceTypeEnum, UserRoleEnum
from schemas.expenses.expense_schema import ExpenseCreate, ExpenseUpdate
from schemas.finance.account_schema import AccountReconcile
from schemas.finance.transfer_schema import TransferCreate
from schemas.imports.import_schema import (
    BulkImportRequest,
    ExpenseImportCreate,
    IncomeImportCreate,
)
from schemas.incomes.income_schema import IncomeCreate, IncomeUpdate
from schemas.savings.saving_schema import SavingCreate
from services.expenses.expense_service import ExpenseService
from services.finance.account_balance_service import AccountBalanceService
from services.finance.account_service import AccountService
from services.finance.transfer_service import TransferService
from services.imports.import_service import ImportService
from services.incomes.income_service import IncomeService
from services.savings.saving_service import SavingService


def _seed_context(db_session, *, reconciled: bool = True):
    bank = Bank(name="Balance Bank", cif="C00000000", active=True)
    account = Account(
        name="Current account",
        iban="ES12345678901234567890",
        currency=CurrencyEnum.EUR,
        balance=Decimal("1000.00"),
        balance_reconciled=False,
        active=True,
        bank=bank,
    )
    expense_category = ExpensesCategory(name="Daily expense", active=True)
    income_category = IncomesCategory(name="Salary", active=True)
    expense_source = Source(
        name="Expense source",
        type=SourceTypeEnum.EXPENSE,
        active=True,
    )
    income_source = Source(
        name="Income source",
        type=SourceTypeEnum.INCOME,
        active=True,
    )
    user = User(
        name="Balance",
        surname1="Tester",
        dni="12345678Z",
        password="unused",
        role=UserRoleEnum.USER,
        active=True,
    )
    db_session.add_all([
        account,
        expense_category,
        income_category,
        expense_source,
        income_source,
        user,
    ])
    db_session.commit()

    if reconciled:
        AccountService(db_session).reconcile(
            account.id,
            AccountReconcile(
                balance=Decimal("1000.00"),
                balance_date=date(2026, 12, 1),
                balance_note="Saldo del extracto",
            ),
        )
    return account, expense_category, income_category, expense_source, income_source, user


def _expense_payload(category_id: int, source_id: int, account_id: int, amount: str = "100"):
    return ExpenseCreate(
        name="Compra",
        description="Compra",
        amount=Decimal(amount),
        date=date(2026, 12, 10),
        currency=CurrencyEnum.EUR,
        source_id=source_id,
        category_id=category_id,
        account_id=account_id,
        is_personal=False,
    )


def _income_payload(category_id: int, source_id: int, account_id: int, amount: str = "200"):
    return IncomeCreate(
        description="Ingreso",
        amount=Decimal(amount),
        date=date(2026, 12, 11),
        currency=CurrencyEnum.EUR,
        source_id=source_id,
        category_id=category_id,
        account_id=account_id,
    )


def test_reconcile_creates_only_one_checkpoint_and_marks_account(db_session):
    account, *_ = _seed_context(db_session, reconciled=False)

    result = AccountService(db_session).reconcile(
        account.id,
        AccountReconcile(
            balance=Decimal("2500.00"),
            balance_date=date(2026, 11, 30),
            balance_note="Extracto mensual",
        ),
    )

    db_session.refresh(account)
    logs = db_session.execute(
        select(AccountBalanceLog).where(AccountBalanceLog.account_id == account.id)
    ).scalars().all()
    assert result.balance_reconciled is True
    assert account.balance == Decimal("2500.00")
    assert len(logs) == 1
    assert logs[0].source == "statement_balance"
    assert logs[0].balance_after == Decimal("2500.00")


def test_reconcile_rejects_date_before_latest_checkpoint(db_session):
    account, *_ = _seed_context(db_session)

    with pytest.raises(ValueError, match="BALANCE_DATE_BEFORE_LATEST_CHECKPOINT"):
        AccountService(db_session).reconcile(
            account.id,
            AccountReconcile(
                balance=Decimal("900.00"),
                balance_date=date(2026, 11, 30),
            ),
        )


def test_expense_create_update_delete_recalculates_without_per_movement_logs(db_session):
    account, expense_category, _, expense_source, _, _ = _seed_context(db_session)
    service = ExpenseService(db_session)

    created = service.create(_expense_payload(
        expense_category.id,
        expense_source.id,
        account.id,
    ))
    db_session.refresh(account)
    assert account.balance == Decimal("900.00")

    service.update(
        created.id,
        ExpenseUpdate(amount=Decimal("150.00")),
    )
    db_session.refresh(account)
    assert account.balance == Decimal("850.00")

    assert service.delete(created.id) is True
    db_session.refresh(account)
    assert account.balance == Decimal("1000.00")

    logs = db_session.execute(
        select(AccountBalanceLog).where(AccountBalanceLog.account_id == account.id)
    ).scalars().all()
    assert [log.source for log in logs] == ["statement_balance"]


def test_income_create_update_delete_recalculates_without_per_movement_logs(db_session):
    account, _, income_category, _, income_source, _ = _seed_context(db_session)
    service = IncomeService(db_session)

    created = service.create(_income_payload(
        income_category.id,
        income_source.id,
        account.id,
    ))
    db_session.refresh(account)
    assert account.balance == Decimal("1200.00")

    service.update(
        created.id,
        IncomeUpdate(amount=Decimal("250.00")),
    )
    db_session.refresh(account)
    assert account.balance == Decimal("1250.00")

    assert service.delete(created.id) is True
    db_session.refresh(account)
    assert account.balance == Decimal("1000.00")

    assert db_session.scalar(
        select(AccountBalanceLog.id).where(AccountBalanceLog.account_id == account.id)
    ) is not None
    assert db_session.scalar(
        select(AccountBalanceLog.amount).where(
            AccountBalanceLog.account_id == account.id,
            AccountBalanceLog.source == "statement_balance",
        )
    ) == Decimal("0")


def test_moving_expense_between_reconciled_accounts_rebuilds_both(db_session):
    account, expense_category, _, expense_source, _, _ = _seed_context(db_session)
    target = Account(
        name="Destination account",
        iban="ES12345678901234567891",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.00"),
        balance_reconciled=False,
        active=True,
        bank=account.bank,
    )
    db_session.add(target)
    db_session.commit()
    AccountService(db_session).reconcile(
        target.id,
        AccountReconcile(
            balance=Decimal("100.00"),
            balance_date=date(2026, 12, 1),
            balance_note="Saldo del extracto",
        ),
    )
    service = ExpenseService(db_session)
    created = service.create(_expense_payload(
        expense_category.id,
        expense_source.id,
        account.id,
    ))

    service.update(created.id, ExpenseUpdate(account_id=target.id))

    db_session.refresh(account)
    db_session.refresh(target)
    assert account.balance == Decimal("1000.00")
    assert target.balance == Decimal("0.00")


def test_import_recalculates_once_without_changing_checkpoint_history(db_session):
    (
        account,
        expense_category,
        income_category,
        expense_source,
        income_source,
        user,
    ) = _seed_context(db_session)

    request = BulkImportRequest(
        auto_categorize=False,
        expenses=[
            ExpenseImportCreate(
                name="Compra importada",
                description="Compra importada",
                amount=Decimal("100.00"),
                date="2026-12-10",
                currency="EUR",
                user_id=user.id,
                source_id=expense_source.id,
                category_id=expense_category.id,
                account_id=account.id,
            )
        ],
        incomes=[
            IncomeImportCreate(
                description="Ingreso importado",
                amount=Decimal("300.00"),
                date="2026-12-11",
                currency="EUR",
                source_id=income_source.id,
                category_id=income_category.id,
                account_id=account.id,
            )
        ],
    )

    result = ImportService(db_session).import_transactions_atomic(request)
    db_session.refresh(account)
    assert result["inserted"] == 2
    assert account.balance == Decimal("1200.00")
    assert db_session.scalar(
        select(AccountBalanceLog.id).where(
            AccountBalanceLog.account_id == account.id,
            AccountBalanceLog.source.notin_({"statement_balance"}),
        )
    ) is None


def test_unreconciled_account_is_not_reinterpreted_automatically(db_session):
    account, expense_category, _, expense_source, _, _ = _seed_context(
        db_session,
        reconciled=False,
    )

    ExpenseService(db_session).create(_expense_payload(
        expense_category.id,
        expense_source.id,
        account.id,
    ))

    db_session.refresh(account)
    assert account.balance_reconciled is False
    assert account.balance == Decimal("1000.00")
    assert db_session.scalar(
        select(AccountBalanceLog.id).where(AccountBalanceLog.account_id == account.id)
    ) is None


def test_imported_internal_transfer_updates_both_accounts_once(db_session):
    account, expense_category, income_category, expense_source, income_source, user = _seed_context(db_session)
    target = Account(
        name="Destination account",
        iban="ES12345678901234567892",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.00"),
        balance_reconciled=True,
        active=True,
        bank=account.bank,
        users=[user],
    )
    db_session.add(target)
    db_session.commit()
    AccountService(db_session).reconcile(
        target.id,
        AccountReconcile(
            balance=Decimal("100.00"),
            balance_date=date(2026, 12, 1),
            balance_note="Saldo destino",
        ),
    )

    payload = BulkImportRequest(
        auto_categorize=False,
        expenses=[
            ExpenseImportCreate(
                name="Traspaso interno",
                description="Traspaso interno",
                amount=100,
                date="2026-12-12",
                currency="EUR",
                user_id=user.id,
                account_id=account.id,
                transfer_account_id=target.id,
                transfer_direction="out",
            )
        ],
        incomes=[
            IncomeImportCreate(
                description="Traspaso interno",
                amount=100,
                date="2026-12-12",
                currency="EUR",
                account_id=target.id,
                transfer_account_id=account.id,
                transfer_direction="in",
            )
        ],
    )

    result = ImportService(db_session).import_transactions_atomic(payload)
    db_session.refresh(account)
    db_session.refresh(target)

    assert result["inserted"] == 0
    assert account.balance == Decimal("900.00")
    assert target.balance == Decimal("200.00")
    transfer = db_session.scalar(
        select(Transfer).where(Transfer.from_account_id == account.id)
    )
    assert transfer is not None
    assert transfer.amount == Decimal("100.00")

    ImportService(db_session).import_transactions_atomic(payload)
    count = db_session.scalar(
        select(func.count()).select_from(Transfer).where(
            Transfer.from_account_id == account.id,
        )
    )
    assert count == 1


def test_manual_transfer_updates_both_reconciled_account_balances(db_session):
    account, *_tail, user = _seed_context(db_session)
    target = Account(
        name="Destination account",
        iban="ES12345678901234567895",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.00"),
        balance_reconciled=True,
        active=True,
        bank=account.bank,
        users=[user],
    )
    db_session.add(target)
    db_session.commit()
    AccountService(db_session).reconcile(
        target.id,
        AccountReconcile(
            balance=Decimal("100.00"),
            balance_date=date(2026, 12, 1),
            balance_note="Saldo destino",
        ),
    )

    TransferService(db_session).create(TransferCreate(
        date=date(2026, 12, 23),
        amount=Decimal("50.00"),
        from_account_id=account.id,
        to_account_id=target.id,
    ))

    db_session.refresh(account)
    db_session.refresh(target)
    assert account.balance == Decimal("950.00")
    assert target.balance == Decimal("150.00")


def test_manual_transfer_rejects_unreconciled_account_without_partial_balance_change(db_session):
    account, *_tail, user = _seed_context(db_session)
    target = Account(
        name="Unreconciled destination",
        iban="ES12345678901234567896",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.00"),
        balance_reconciled=False,
        active=True,
        bank=account.bank,
        users=[user],
    )
    db_session.add(target)
    db_session.commit()

    with pytest.raises(ValueError, match="TRANSFER_ACCOUNTS_NOT_RECONCILED"):
        TransferService(db_session).create(TransferCreate(
            date=date(2026, 12, 23),
            amount=Decimal("50.00"),
            from_account_id=account.id,
            to_account_id=target.id,
        ))

    db_session.refresh(account)
    db_session.refresh(target)
    assert account.balance == Decimal("1000.00")
    assert target.balance == Decimal("100.00")
    assert db_session.scalar(select(func.count()).select_from(Transfer)) == 0


def test_manual_transfer_rejects_date_before_destination_checkpoint(db_session):
    account, *_tail, user = _seed_context(db_session)
    target = Account(
        name="Later reconciled destination",
        iban="ES12345678901234567897",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.00"),
        balance_reconciled=True,
        active=True,
        bank=account.bank,
        users=[user],
    )
    db_session.add(target)
    db_session.commit()
    AccountService(db_session).reconcile(
        target.id,
        AccountReconcile(
            balance=Decimal("100.00"),
            balance_date=date(2026, 12, 30),
            balance_note="Saldo destino posterior",
        ),
    )

    with pytest.raises(ValueError, match="TRANSFER_DATE_BEFORE_CHECKPOINT"):
        TransferService(db_session).create(TransferCreate(
            date=date(2026, 12, 23),
            amount=Decimal("50.00"),
            from_account_id=account.id,
            to_account_id=target.id,
        ))

    db_session.refresh(account)
    db_session.refresh(target)
    assert account.balance == Decimal("1000.00")
    assert target.balance == Decimal("100.00")
    assert db_session.scalar(select(func.count()).select_from(Transfer)) == 0


def test_imported_transfer_side_updates_both_balances_before_opposite_side_is_imported(db_session):
    account, expense_category, income_category, expense_source, income_source, user = _seed_context(db_session)
    target = Account(
        name="Pending destination",
        iban="ES12345678901234567893",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.00"),
        balance_reconciled=True,
        active=True,
        bank=account.bank,
        users=[user],
    )
    db_session.add(target)
    db_session.commit()
    AccountService(db_session).reconcile(
        target.id,
        AccountReconcile(
            balance=Decimal("100.00"),
            balance_date=date(2026, 12, 1),
            balance_note="Saldo destino pendiente",
        ),
    )
    db_session.add(Transfer(
        date=date(2026, 11, 30),
        amount=Decimal("500.00"),
        from_account_id=account.id,
        to_account_id=target.id,
    ))
    db_session.commit()

    out_payload = BulkImportRequest(
        auto_categorize=False,
        expenses=[
            ExpenseImportCreate(
                name="Traspaso pendiente",
                description="Traspaso pendiente",
                amount=75,
                date="2026-12-12",
                currency="EUR",
                user_id=user.id,
                account_id=account.id,
                transfer_account_id=target.id,
                transfer_direction="out",
            )
        ],
    )
    ImportService(db_session).import_transactions_atomic(out_payload)
    transfer_side = db_session.scalar(
        select(TransferSide).where(
            TransferSide.direction == "out",
            TransferSide.date == date(2026, 12, 12),
        )
    )
    assert transfer_side is not None
    assert transfer_side.matched_transfer_id is not None
    assert len(transfer_side.dedup_hash) == 64
    db_session.refresh(account)
    db_session.refresh(target)
    assert account.balance == Decimal("925.00")
    assert target.balance == Decimal("175.00")

    in_payload = BulkImportRequest(
        auto_categorize=False,
        incomes=[
            IncomeImportCreate(
                description="Traspaso pendiente",
                amount=75,
                date="2026-12-13",
                currency="EUR",
                account_id=target.id,
                transfer_account_id=account.id,
                transfer_direction="in",
            )
        ],
    )
    ImportService(db_session).import_transactions_atomic(in_payload)

    db_session.refresh(account)
    db_session.refresh(target)
    assert account.balance == Decimal("925.00")
    assert target.balance == Decimal("175.00")
    assert db_session.scalar(
        select(func.count()).select_from(Transfer).where(
            Transfer.date == date(2026, 12, 12),
        )
    ) == 1
    assert db_session.scalar(
        select(func.count()).select_from(TransferSide).where(
            TransferSide.matched_transfer_id.is_not(None),
        )
    ) == 2
    transfer_sides = db_session.scalars(select(TransferSide)).all()
    assert all(len(side.dedup_hash) == 64 for side in transfer_sides)


def test_import_promotes_existing_known_transfer_side_and_recalculates_both_accounts(db_session):
    account, *_, user = _seed_context(db_session)
    target = Account(
        name="Legacy pending destination",
        iban="ES12345678901234567894",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.00"),
        balance_reconciled=True,
        active=True,
        bank=account.bank,
        users=[user],
    )
    db_session.add(target)
    db_session.commit()
    AccountService(db_session).reconcile(
        target.id,
        AccountReconcile(
            balance=Decimal("100.00"),
            balance_date=date(2026, 12, 1),
            balance_note="Saldo destino pendiente antiguo",
        ),
    )

    pending_side = TransferSide(
        date=date(2026, 12, 12),
        amount=Decimal("75.00"),
        description="Traspaso pendiente antiguo",
        direction="out",
        account_id=account.id,
        counterpart_account_id=target.id,
        dedup_hash="a" * 64,
    )
    db_session.add(pending_side)
    db_session.commit()

    ImportService(db_session).import_transactions_atomic(
        BulkImportRequest(auto_categorize=False)
    )

    db_session.refresh(account)
    db_session.refresh(target)
    db_session.refresh(pending_side)
    assert pending_side.matched_transfer_id is not None
    assert account.balance == Decimal("925.00")
    assert target.balance == Decimal("175.00")
    assert db_session.scalar(
        select(func.count()).select_from(Transfer).where(
            Transfer.date == date(2026, 12, 12),
        )
    ) == 1


def test_backdated_movement_before_checkpoint_does_not_change_cached_balance(db_session):
    account, expense_category, _, expense_source, _, _ = _seed_context(db_session)
    service = ExpenseService(db_session)

    service.create(ExpenseCreate(
        name="Movimiento anterior",
        description="Movimiento anterior",
        amount=Decimal("100.00"),
        date=date(2026, 11, 20),
        currency=CurrencyEnum.EUR,
        source_id=expense_source.id,
        category_id=expense_category.id,
        account_id=account.id,
        is_personal=False,
    ))

    db_session.refresh(account)
    assert account.balance == Decimal("1000.00")


def test_movement_created_after_same_day_checkpoint_recalculates_balance(db_session):
    account, expense_category, _, expense_source, _, _ = _seed_context(db_session)
    service = ExpenseService(db_session)

    service.create(ExpenseCreate(
        name="Movimiento del mismo día",
        description="Movimiento del mismo día",
        amount=Decimal("100.00"),
        date=date(2026, 12, 1),
        currency=CurrencyEnum.EUR,
        source_id=expense_source.id,
        category_id=expense_category.id,
        account_id=account.id,
        is_personal=False,
    ))

    db_session.refresh(account)
    assert account.balance == Decimal("900.00")


def test_term_deposit_is_rebuilt_from_savings_not_balance_logs(db_session):
    account, *_ = _seed_context(db_session)
    saving_service = SavingService(db_session)
    saving_service.create(SavingCreate(
        description="Depósito",
        amount=Decimal("500.00"),
        date=date(2026, 12, 10),
        currency=CurrencyEnum.EUR,
        account_id=account.id,
        is_term_deposit=True,
        term_months=1,
        annual_interest_rate=Decimal("0"),
    ))

    db_session.refresh(account)
    assert account.balance == Decimal("500.00")
    assert AccountBalanceService(db_session).recalculate(account.id) == Decimal("500.00")
    db_session.commit()

    saving_service.process_matured(date(2027, 1, 10))
    db_session.refresh(account)
    assert account.balance == Decimal("1000.00")
    assert AccountBalanceService(db_session).recalculate(account.id) == Decimal("1000.00")

    logs = db_session.execute(
        select(AccountBalanceLog).where(AccountBalanceLog.account_id == account.id)
    ).scalars().all()
    assert [log.source for log in logs] == ["statement_balance"]
