from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from models import Account, AccountBalanceLog, Bank, Saving
from models.core.enums import CurrencyEnum
from schemas.savings.saving_schema import SavingCreate
from schemas.finance.account_schema import AccountUpdate
from services.finance.account_service import AccountService
from services.savings.saving_service import SavingService


def _seed_term_deposit_account(db_session, balance=Decimal("5000.00")):
    bank = Bank(name="Term Deposit Bank", cif="B00000000", active=True)
    account = Account(
        name="Cuenta Naranja",
        iban="ES98765432109876543210",
        currency=CurrencyEnum.EUR,
        balance=balance,
        active=True,
        bank=bank,
    )
    db_session.add(account)
    db_session.commit()
    return account


def test_term_deposit_debits_account_and_calculates_net_interest(db_session):
    account = _seed_term_deposit_account(db_session)
    service = SavingService(db_session)

    deposit = service.create(SavingCreate(
        description="Depósito 3 meses",
        amount=Decimal("1000.00"),
        date=date(2026, 1, 1),
        currency=CurrencyEnum.EUR,
        account_id=account.id,
        is_term_deposit=True,
        term_months=3,
        annual_interest_rate=Decimal("3"),
        tax_rate=Decimal("19"),
    ))

    db_session.refresh(account)
    assert account.balance == Decimal("4000.00")
    assert deposit.maturity_date == date(2026, 4, 1)
    assert deposit.gross_interest == Decimal("7.40")
    assert deposit.tax_amount == Decimal("1.41")
    assert deposit.net_interest == Decimal("5.99")
    assert deposit.maturity_amount == Decimal("1005.99")
    assert deposit.status.value == "active"
    account_logs = db_session.execute(
        select(AccountBalanceLog).where(AccountBalanceLog.account_id == account.id)
    ).scalars().all()
    assert account_logs == []


def test_term_deposit_settlement_is_idempotent(db_session):
    account = _seed_term_deposit_account(db_session)
    service = SavingService(db_session)
    deposit = service.create(SavingCreate(
        description="Depósito 3 meses",
        amount=Decimal("1000.00"),
        date=date(2026, 1, 1),
        currency=CurrencyEnum.EUR,
        account_id=account.id,
        is_term_deposit=True,
        term_months=3,
        annual_interest_rate=Decimal("3"),
    ))

    db_session.refresh(account)
    assert account.balance == Decimal("4000.00")
    assert service.process_matured(date(2026, 4, 1)) == [deposit.id]
    assert service.process_matured(date(2026, 4, 1)) == []

    db_session.refresh(account)
    stored = db_session.get(Saving, deposit.id)
    assert account.balance == Decimal("5005.99")
    assert stored.status == "matured"
    assert stored.settled_at is not None
    logs = db_session.execute(
        select(AccountBalanceLog)
        .where(AccountBalanceLog.account_id == account.id)
    ).scalars().all()
    assert logs == []
    assert service.delete(deposit.id) is True
    db_session.refresh(account)
    assert account.balance == Decimal("5005.99")


def test_regular_saving_does_not_move_account_balance(db_session):
    account = _seed_term_deposit_account(db_session)

    saving = SavingService(db_session).create(SavingCreate(
        description="Fondo de emergencia",
        amount=Decimal("1000.00"),
        date=date(2026, 1, 1),
        currency=CurrencyEnum.EUR,
        account_id=account.id,
    ))

    db_session.refresh(account)
    assert account.balance == Decimal("5000.00")
    assert saving.is_term_deposit is False
    assert saving.maturity_amount is None


def test_deleting_active_term_deposit_returns_principal_once(db_session):
    account = _seed_term_deposit_account(db_session)
    service = SavingService(db_session)
    deposit = service.create(SavingCreate(
        description="Depósito cancelado",
        amount=Decimal("1000.00"),
        date=date(2026, 1, 1),
        currency=CurrencyEnum.EUR,
        account_id=account.id,
        is_term_deposit=True,
        term_months=3,
        annual_interest_rate=Decimal("3"),
    ))

    db_session.refresh(account)
    assert account.balance == Decimal("4000.00")
    assert service.delete(deposit.id) is True
    assert service.delete(deposit.id) is False
    db_session.refresh(account)
    assert account.balance == Decimal("5000.00")


def test_term_deposit_rejects_principal_above_account_balance(db_session):
    account = _seed_term_deposit_account(db_session, Decimal("500.00"))
    service = SavingService(db_session)

    with pytest.raises(ValueError, match="INSUFFICIENT_ACCOUNT_BALANCE"):
        service.create(SavingCreate(
            description="Depósito demasiado grande",
            amount=Decimal("1000.00"),
            date=date(2026, 1, 1),
            currency=CurrencyEnum.EUR,
            account_id=account.id,
            is_term_deposit=True,
            term_months=3,
            annual_interest_rate=Decimal("3"),
        ))

    db_session.refresh(account)
    assert account.balance == Decimal("500.00")


def test_account_balance_is_replaced_and_records_the_difference(db_session):
    account = _seed_term_deposit_account(db_session, Decimal("1221.56"))

    updated = AccountService(db_session).update(
        account.id,
        AccountUpdate(
            balance=Decimal("3221.56"),
            balance_date=date(2026, 12, 4),
            balance_note="Ingreso inicial de 2000",
        ),
    )

    log = db_session.execute(
        select(AccountBalanceLog).where(AccountBalanceLog.account_id == account.id)
    ).scalar_one()
    assert updated.balance == Decimal("3221.56")
    assert log.balance_before == Decimal("1221.56")
    assert log.amount == Decimal("2000.00")
    assert log.balance_after == Decimal("3221.56")
    assert log.date == date(2026, 12, 4)
