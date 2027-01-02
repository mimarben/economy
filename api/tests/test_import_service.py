import pytest
from datetime import date, datetime
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB

# SQLite does not support PostgreSQL JSONB natively. Register a custom compiler.
@compiles(JSONB, "sqlite")
def compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"

from models import (
    Base, User, Bank, Account, Source, IncomesCategory, ExpensesCategory,
    Expense, Income, TransferSide, Investment, InvestmentLog, InvestmentsCategory, ActionEnum,
    UserRoleEnum, CurrencyEnum, SourceTypeEnum
)
from schemas.imports.import_schema import BulkImportRequest, ExpenseImportCreate, IncomeImportCreate
from services.ai.fast_categorization_service import FastCategorizationService
from services.imports.import_service import ImportService


@pytest.fixture

def db_session():
    # Set up an in-memory SQLite database
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    
    Session = sessionmaker(bind=engine)
    session = Session()
    
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def seed_data(db_session):
    # 1. Create a user
    user = User(
        name="Test",
        surname1="User",
        surname2="Demo",
        dni="12345678A",
        email="test@user.com",
        active=True,
        password="hashed_password",
        role=UserRoleEnum.ADMIN
    )
    db_session.add(user)
    
    # 2. Create a bank
    bank = Bank(
        name="Test Bank",
        description="A test bank",
        active=True,
        cif="A1234567B"
    )
    db_session.add(bank)
    db_session.commit()
    
    # 3. Create an account
    account = Account(
        name="Test Account",
        description="Checking account",
        iban="ES12345678901234567890",
        balance=1000.0,
        active=True,
        bank_id=bank.id,
        currency=CurrencyEnum.EUR
    )
    db_session.add(account)
    db_session.commit()
    
    # Associate user and account
    from models import AccountUser
    db_session.add(AccountUser(account_id=account.id, user_id=user.id))
    db_session.commit()
    
    # 4. Create sources for expense and income
    source_expense = Source(
        name="Supermarket",
        description="Groceries",
        active=True,
        type=SourceTypeEnum.EXPENSE
    )
    source_income = Source(
        name="Salary Source",
        description="Monthly Salary",
        active=True,
        type=SourceTypeEnum.INCOME
    )
    db_session.add_all([source_expense, source_income])
    
    # 5. Create categories
    expense_category = ExpensesCategory(
        name="Food",
        description="Groceries & Dining",
        active=True
    )
    income_category = IncomesCategory(
        name="Salary",
        description="Job income",
        active=True
    )
    db_session.add_all([expense_category, income_category])
    db_session.commit()
    
    return {
        "user_id": user.id,
        "account_id": account.id,
        "expense_source_id": source_expense.id,
        "income_source_id": source_income.id,
        "expense_category_id": expense_category.id,
        "income_category_id": income_category.id
    }


def test_import_transactions_atomic_success(db_session, seed_data):
    # Prepare payload with 1 expense and 1 income
    payload = BulkImportRequest(
        expenses=[
            ExpenseImportCreate(
                name="Grocery shopping",
                description="Bought milk and bread",
                amount=25.50,
                date="2026-05-20T10:00:00",
                currency="EUR",
                user_id=seed_data["user_id"],
                source_id=seed_data["expense_source_id"],
                category_id=seed_data["expense_category_id"],
                account_id=seed_data["account_id"],
                ignore_in_analysis=False
            )
        ],
        incomes=[
            IncomeImportCreate(
                name="Monthly Salary",
                description="Salary payment May 2026",
                amount=2500.00,
                date="2026-05-20T09:00:00",
                currency="EUR",
                source_id=seed_data["income_source_id"],
                category_id=seed_data["income_category_id"],
                account_id=seed_data["account_id"],
                ignore_in_analysis=False
            )
        ],
        auto_categorize=False
    )
    
    service = ImportService(db_session)
    result = service.import_transactions_atomic(payload)
    
    # Verify return counts
    assert result["inserted"] == 2
    assert result["duplicates"] == 0
    assert result["total"] == 2
    
    # Verify in DB
    expenses_in_db = db_session.query(Expense).all()
    assert len(expenses_in_db) == 1
    assert expenses_in_db[0].amount == 25.50
    assert expenses_in_db[0].description == "Bought milk and bread"
    assert expenses_in_db[0].name == "Grocery shopping"

    incomes_in_db = db_session.query(Income).all()
    assert len(incomes_in_db) == 1
    assert incomes_in_db[0].amount == 2500.00
    assert incomes_in_db[0].description == "Salary payment May 2026"
    assert incomes_in_db[0].ignore_in_analysis is False


def test_interest_and_dividend_patterns_resolve_to_separate_categories(db_session):
    interest_category = IncomesCategory(
        name="Intereses (cuenta)",
        description="Intereses generados por una cuenta",
        active=True,
    )
    dividend_category = IncomesCategory(
        name="Dividendos (inversión)",
        description="Dividendos generados por un producto de inversión",
        active=True,
    )
    db_session.add_all([interest_category, dividend_category])
    db_session.commit()
    categorizer = FastCategorizationService(db_session)

    assert categorizer.categorize("DIVIDENDOS DEL FONDO", "income") == dividend_category.id
    assert categorizer.categorize("Interés de la cuenta", "income") == interest_category.id


def test_import_transactions_atomic_duplicate_handling(db_session, seed_data):
    service = ImportService(db_session)
    
    payload1 = BulkImportRequest(
        expenses=[
            ExpenseImportCreate(
                name="Coffee",
                description="Morning coffee",
                amount=2.50,
                date="2026-05-20T08:00:00",
                currency="EUR",
                user_id=seed_data["user_id"],
                source_id=seed_data["expense_source_id"],
                category_id=seed_data["expense_category_id"],
                account_id=seed_data["account_id"],
                ignore_in_analysis=False
            )
        ],
        incomes=[],
        auto_categorize=False
    )
    
    # First import - successful
    res1 = service.import_transactions_atomic(payload1)
    assert res1["inserted"] == 1
    assert res1["duplicates"] == 0
    
    # Second import with identical transaction - detected as duplicate
    res2 = service.import_transactions_atomic(payload1)
    assert res2["inserted"] == 0
    assert res2["duplicates"] == 1
    
    # Verify only 1 exists in DB
    expenses_in_db = db_session.query(Expense).all()
    assert len(expenses_in_db) == 1


def test_account_interest_is_regular_income_and_dividends_require_investment(db_session, seed_data):
    interest_category = IncomesCategory(
        name="Intereses (cuenta)",
        description="Intereses generados por una cuenta",
        active=True,
    )
    dividend_category = IncomesCategory(
        name="Dividendos (inversión)",
        description="Dividendos generados por un producto de inversión",
        active=True,
    )
    investment_category = InvestmentsCategory(
        name="Portfolio",
        description="Portfolio",
        active=True,
    )
    db_session.add_all([interest_category, dividend_category, investment_category])
    db_session.flush()
    investment = Investment(
        description="Index fund",
        date=datetime(2026, 1, 1).date(),
        currency=CurrencyEnum.EUR,
        dedup_hash="investment-interest-import-test",
        account_id=seed_data["account_id"],
        category_id=investment_category.id,
    )
    db_session.add(investment)
    db_session.commit()

    account_interest_payload = BulkImportRequest(
        incomes=[
            IncomeImportCreate(
                description="Interés de la cuenta",
                amount=5.25,
                date="2026-05-20",
                currency="EUR",
                source_id=seed_data["income_source_id"],
                category_id=interest_category.id,
                account_id=seed_data["account_id"],
            )
        ],
        auto_categorize=False,
    )

    service = ImportService(db_session)
    account_interest = service.import_transactions_atomic(
        account_interest_payload,
        user_id=seed_data["user_id"],
    )
    assert account_interest["inserted"] == 1
    assert db_session.execute(select(Income)).scalar_one().category_id == interest_category.id
    assert db_session.execute(select(InvestmentLog)).scalars().all() == []

    interest_with_investment = account_interest_payload.model_copy(update={
        "incomes": [
            account_interest_payload.incomes[0].model_copy(update={
                "investment_id": investment.id,
            }),
        ],
    })
    with pytest.raises(ValueError, match="INVESTMENT_DIVIDEND_CATEGORY_REQUIRED"):
        service.import_transactions_atomic(
            interest_with_investment,
            user_id=seed_data["user_id"],
        )

    dividend_payload = BulkImportRequest(
        incomes=[
            IncomeImportCreate(
                description="Distribution from fund",
                amount=5.25,
                date="2026-05-20",
                currency="EUR",
                category_id=dividend_category.id,
                account_id=seed_data["account_id"],
                investment_id=investment.id,
            )
        ],
        auto_categorize=False,
    )
    first = service.import_transactions_atomic(dividend_payload, user_id=seed_data["user_id"])
    second = service.import_transactions_atomic(dividend_payload, user_id=seed_data["user_id"])

    logs = db_session.execute(
        select(InvestmentLog).where(InvestmentLog.investment_id == investment.id)
    ).scalars().all()
    assert first["inserted"] == 1
    assert first["duplicates"] == 0
    assert second["inserted"] == 0
    assert second["duplicates"] == 1
    assert len(logs) == 1
    assert logs[0].action == ActionEnum.DIVIDEND
    assert logs[0].invested_amount == 5.25
    assert len(db_session.execute(select(Income)).scalars().all()) == 1

    mismatched_currency_payload = dividend_payload.model_copy(update={
        "incomes": [dividend_payload.incomes[0].model_copy(update={"currency": "USD"})],
    })
    with pytest.raises(ValueError, match="INVESTMENT_DIVIDEND_CURRENCY_MISMATCH"):
        service.import_transactions_atomic(
            mismatched_currency_payload,
            user_id=seed_data["user_id"],
        )
    assert db_session.execute(
        select(InvestmentLog).where(InvestmentLog.investment_id == investment.id)
    ).scalars().all() == logs

    missing_product_payload = dividend_payload.model_copy(update={
        "incomes": [
            dividend_payload.incomes[0].model_copy(update={"investment_id": None}),
        ],
    })
    with pytest.raises(ValueError, match="INVESTMENT_REQUIRED_FOR_DIVIDEND"):
        service.import_transactions_atomic(
            missing_product_payload,
            user_id=seed_data["user_id"],
        )


def test_import_transfer_uses_payload_accounts_and_requires_both_accounts(db_session, seed_data):
    account = db_session.get(Account, seed_data["account_id"])
    target = Account(
        name="Transfer target",
        description="",
        iban="ES12345678901234567891",
        balance=0.0,
        active=True,
        bank_id=account.bank_id,
        currency=CurrencyEnum.EUR,
    )
    db_session.add(target)
    db_session.commit()

    payload = BulkImportRequest(
        auto_categorize=False,
        expenses=[
            ExpenseImportCreate(
                name="Traspaso interno",
                description="Traspaso interno",
                amount=75,
                date="2026-12-12",
                currency="EUR",
                user_id=seed_data["user_id"],
                account_id=seed_data["account_id"],
                transfer_counterparty_account_id=target.id,
            )
        ],
    )
    result = ImportService(db_session).import_transactions_atomic(payload)

    side = db_session.execute(
        select(TransferSide).where(TransferSide.direction == "out")
    ).scalar_one()
    assert result["inserted"] == 0
    assert side.account_id == seed_data["account_id"]
    assert side.counterpart_account_id == target.id

    missing_counterparty = payload.model_copy(update={
        "expenses": [
            payload.expenses[0].model_copy(update={
                "transfer_counterparty_account_id": None,
            }),
        ],
    })
    with pytest.raises(ValueError, match="TRANSFER_COUNTERPARTY_REQUIRED"):
        ImportService(db_session).import_transactions_atomic(missing_counterparty)

    missing_account = payload.model_copy(update={
        "expenses": [
            payload.expenses[0].model_copy(update={
                "account_id": None,
                "transfer_counterparty_account_id": target.id,
            }),
        ],
    })
    with pytest.raises(ValueError, match="TRANSFER_ACCOUNT_REQUIRED"):
        ImportService(db_session).import_transactions_atomic(missing_account)


def test_explicit_non_transfer_type_overrides_transfer_description(db_session, seed_data):
    payload = BulkImportRequest(
        auto_categorize=False,
        expenses=[
            ExpenseImportCreate(
                name="Traspaso reversado",
                description="Traspaso reversado",
                amount=75,
                date="2026-12-12",
                currency="EUR",
                user_id=seed_data["user_id"],
                source_id=seed_data["expense_source_id"],
                account_id=seed_data["account_id"],
                category_id=seed_data["expense_category_id"],
                transaction_type="expense",
            )
        ],
        incomes=[
            IncomeImportCreate(
                description="Transferencia de salario",
                amount=75,
                date="2026-12-12",
                currency="EUR",
                source_id=seed_data["income_source_id"],
                account_id=seed_data["account_id"],
                category_id=seed_data["income_category_id"],
                transaction_type="income",
            )
        ],
    )

    result = ImportService(db_session).import_transactions_atomic(payload)

    assert result["inserted"] == 2
    assert db_session.execute(select(Expense)).scalar_one().description == "Traspaso reversado"
    assert db_session.execute(select(Income)).scalar_one().description == "Transferencia de salario"
    assert db_session.execute(select(TransferSide)).scalars().all() == []


def test_import_transactions_atomic_fk_error(db_session, seed_data):
    # Payload with invalid category ID
    payload = BulkImportRequest(
        expenses=[
            ExpenseImportCreate(
                name="Grocery shopping",
                description="Bought milk and bread",
                amount=25.50,
                date="2026-05-20T10:00:00",
                currency="EUR",
                user_id=seed_data["user_id"],
                source_id=seed_data["expense_source_id"],
                category_id=9999,  # Non-existent category
                account_id=seed_data["account_id"],
                ignore_in_analysis=False
            )
        ],
        incomes=[],
        auto_categorize=False
    )

    service = ImportService(db_session)

    # Should raise ValueError and fail transaction
    with pytest.raises(ValueError) as exc_info:
        service.import_transactions_atomic(payload)

    assert "Expense FK error" in str(exc_info.value)

    # Verify nothing was added
    assert len(db_session.query(Expense).all()) == 0


def test_import_revives_soft_deleted_transaction(db_session, seed_data):
    """A soft-deleted row holds the UNIQUE dedup slot: re-importing the same
    statement must revive it instead of reporting it as a duplicate."""
    from datetime import datetime

    service = ImportService(db_session)
    payload = BulkImportRequest(
        expenses=[
            ExpenseImportCreate(
                name="Coffee",
                description="Morning coffee",
                amount=2.50,
                date="2026-05-20T08:00:00",
                currency="EUR",
                user_id=seed_data["user_id"],
                source_id=seed_data["expense_source_id"],
                category_id=seed_data["expense_category_id"],
                account_id=seed_data["account_id"],
                ignore_in_analysis=False
            )
        ],
        incomes=[],
        auto_categorize=False
    )

    # First import
    res1 = service.import_transactions_atomic(payload)
    assert res1["inserted"] == 1

    # Soft-delete the row (as BaseRepository.delete does)
    row = db_session.query(Expense).one()
    row.deleted_at = datetime.utcnow()
    db_session.commit()

    # Re-import the same statement → must revive, not count as duplicate
    res2 = service.import_transactions_atomic(payload)
    assert res2["inserted"] == 1
    assert res2["duplicates"] == 0

    revived = db_session.query(Expense).one()
    assert revived.deleted_at is None
    assert revived.amount == 2.50


def test_import_identical_legitimate_transactions_both_inserted(db_session, seed_data):
    """Two identical purchases on the same day (same amount, same description)
    are LEGITIMATE: both must be inserted, not deduplicated away."""
    service = ImportService(db_session)

    def make_payload():
        row = dict(
            name="Coffee",
            description="Morning coffee",
            amount=2.50,
            date="2026-05-20T08:00:00",
            currency="EUR",
            user_id=seed_data["user_id"],
            source_id=seed_data["expense_source_id"],
            category_id=seed_data["expense_category_id"],
            account_id=seed_data["account_id"],
            ignore_in_analysis=False,
        )
        return BulkImportRequest(
            expenses=[ExpenseImportCreate(**row), ExpenseImportCreate(**row)],
            incomes=[],
            auto_categorize=False,
        )

    # First import: file contains the two identical occurrences
    res1 = service.import_transactions_atomic(make_payload())
    assert res1["inserted"] == 2
    assert res1["duplicates"] == 0

    # Re-import the same file: idempotent, everything is a duplicate
    res2 = service.import_transactions_atomic(make_payload())
    assert res2["inserted"] == 0
    assert res2["duplicates"] == 2

    rows = db_session.query(Expense).all()
    assert len(rows) == 2

    # Postgres enforces dedup_hash VARCHAR(64) (SQLite does not): every stored
    # hash, ordinal occurrences included, must fit the column.
    for row in rows:
        assert len(row.dedup_hash) == 64
    assert len({row.dedup_hash for row in rows}) == 2
