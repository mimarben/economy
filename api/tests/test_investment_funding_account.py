from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from models import Account, AccountBalanceLog, Bank, Investment
from schemas.investments.investment_log_schema import (
    InvestmentLogCreate,
    InvestmentLogUpdate,
)
from services.finance.account_balance_service import AccountBalanceService
from services.investments.investment_log_service import InvestmentLogService
from repositories.investments.investment_log_repository import InvestmentLogRepository
from position_helpers import make_position, seed_book


def test_contribution_can_use_same_bank_account_and_rejects_insufficient_balance(db_session):
    bank, default_account, category = seed_book(db_session)
    funding_account = Account(
        name="Investment cash",
        iban="ES1100000000000000000021",
        currency="EUR",
        balance=Decimal("300"),
        balance_reconciled=True,
        active=True,
        bank_id=bank.id,
    )
    db_session.add(funding_account)
    db_session.flush()
    db_session.add(AccountBalanceLog(
        date=date.today(),
        balance_before=None,
        amount=Decimal("300"),
        balance_after=Decimal("300"),
        source="statement_balance",
        account_id=funding_account.id,
    ))
    db_session.commit()
    position = make_position(
        db_session,
        account=default_account,
        category=category,
    )
    service = InvestmentLogService(db_session)

    with pytest.raises(ValueError, match="INSUFFICIENT_ACCOUNT_BALANCE"):
        service.create(InvestmentLogCreate(
            date=date.today(),
            action="buy",
            investment_id=position.id,
            source_account_id=funding_account.id,
            quantity="1",
            price_per_unit="301",
        ))

    result = service.create(InvestmentLogCreate(
        date=date.today(),
        action="buy",
        investment_id=position.id,
        source_account_id=funding_account.id,
        quantity="1",
        price_per_unit="250",
    ))

    assert result.source_account_id == funding_account.id
    assert AccountBalanceService(db_session).recalculate(funding_account.id) == Decimal("50.0000000000")
    with pytest.raises(ValueError, match="INSUFFICIENT_ACCOUNT_BALANCE"):
        service.update(
            result.id,
            InvestmentLogUpdate(invested_amount=Decimal("301")),
        )
    assert AccountBalanceService(db_session).recalculate(funding_account.id) == Decimal("50.0000000000")


def test_contribution_rejects_account_from_another_bank(db_session):
    _, default_account, category = seed_book(db_session)
    other_bank = Bank(
        name="Other Bank",
        cif="M00000003",
        active=True,
    )
    db_session.add(other_bank)
    db_session.flush()
    other_account = Account(
        name="Other bank account",
        iban="ES1100000000000000000022",
        currency="EUR",
        active=True,
        bank_id=other_bank.id,
    )
    db_session.add(other_account)
    db_session.commit()
    position = make_position(db_session, account=default_account, category=category)

    with pytest.raises(ValueError, match="INVESTMENT_FUNDING_ACCOUNT_BANK_MISMATCH"):
        InvestmentLogService(db_session).create(InvestmentLogCreate(
            date=date.today(),
            action="buy",
            investment_id=position.id,
            source_account_id=other_account.id,
            quantity="1",
            price_per_unit="10",
        ))


def test_interest_is_counted_in_account_balance_and_position_earnings(db_session):
    bank, position_account, category = seed_book(db_session)
    funding_account = Account(
        name="Interest destination",
        iban="ES1100000000000000000024",
        currency="EUR",
        balance=Decimal("300"),
        balance_reconciled=True,
        active=True,
        bank_id=bank.id,
    )
    db_session.add(funding_account)
    db_session.flush()
    db_session.add(AccountBalanceLog(
        date=date.today() - timedelta(days=1),
        balance_before=None,
        amount=Decimal("300"),
        balance_after=Decimal("300"),
        source="statement_balance",
        account_id=funding_account.id,
    ))
    db_session.commit()
    position = Investment(
        description="Interest position",
        date=date(2026, 1, 1),
        currency="EUR",
        dedup_hash="interest-position",
        account_id=position_account.id,
        category_id=category.id,
    )
    db_session.add(position)
    db_session.commit()

    log = InvestmentLogService(db_session).create(InvestmentLogCreate(
        date=date.today(),
        action="interest",
        investment_id=position.id,
        source_account_id=funding_account.id,
        invested_amount="5.25",
    ))

    assert log.invested_amount == Decimal("5.25")
    assert log.quantity is None
    assert AccountBalanceService(db_session).recalculate(funding_account.id) == Decimal("305.2500000000")
    effects = InvestmentLogRepository(db_session).cash_effects_after_checkpoint(
        funding_account.id,
        date.min,
        datetime.min,
    )
    assert effects == Decimal("5.25")


def test_contribution_rejects_account_in_another_currency(db_session):
    bank, default_account, category = seed_book(db_session)
    foreign_currency_account = Account(
        name="Dollar account",
        iban="ES1100000000000000000023",
        currency="USD",
        active=True,
        bank_id=bank.id,
    )
    db_session.add(foreign_currency_account)
    db_session.commit()
    position = make_position(db_session, account=default_account, category=category)

    with pytest.raises(ValueError, match="INVESTMENT_FUNDING_ACCOUNT_CURRENCY_MISMATCH"):
        InvestmentLogService(db_session).create(InvestmentLogCreate(
            date=date.today(),
            action="buy",
            investment_id=position.id,
            source_account_id=foreign_currency_account.id,
            quantity="1",
            price_per_unit="10",
        ))


def test_contribution_requires_reconciled_source_account(db_session):
    _, default_account, category = seed_book(db_session)
    position = make_position(db_session, account=default_account, category=category)

    with pytest.raises(ValueError, match="ACCOUNT_BALANCE_REQUIRED"):
        InvestmentLogService(db_session).create(InvestmentLogCreate(
            date=date.today(),
            action="buy",
            investment_id=position.id,
            quantity="1",
            price_per_unit="10",
        ))
