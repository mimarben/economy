from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from models import Account, AccountBalanceLog, Bank, Saving, SavingLog, Source
from models.core.enums import CurrencyEnum, SourceTypeEnum
from schemas.savings.saving_log_schema import SavingLogCreate, SavingLogUpdate
from schemas.savings.saving_schema import SavingCreate
from schemas.finance.account_schema import AccountUpdate
from services.finance.account_service import AccountService
from services.savings.saving_log_service import SavingLogService
from services.savings.saving_service import SavingService


def _seed_savings(db_session):
    bank = Bank(name="Test Bank", cif="A00000000", active=True)
    account = Account(
        name="Savings Account",
        iban="ES12345678901234567890",
        currency=CurrencyEnum.EUR,
        balance=Decimal("100.00"),
        active=True,
        bank=bank,
    )
    source = Source(name="Manual", active=True, type=SourceTypeEnum.SAVING)
    first = Saving(
        description="Emergency fund",
        amount=Decimal("100.00"),
        date=date(2026, 1, 1),
        currency=CurrencyEnum.EUR,
        account=account,
    )
    second = Saving(
        description="Holidays",
        amount=Decimal("200.00"),
        date=date(2026, 1, 1),
        currency=CurrencyEnum.EUR,
        account=account,
    )
    db_session.add_all([first, second, source])
    db_session.commit()
    return first, second, source


def test_deposit_updates_balance_and_records_total(db_session):
    saving, _, source = _seed_savings(db_session)
    service = SavingLogService(db_session)

    created = service.create(SavingLogCreate(
        date=date(2026, 2, 1),
        amount=Decimal("25.50"),
        note="Monthly deposit",
        saving_id=saving.id,
        source_id=source.id,
    ))

    db_session.refresh(saving)
    stored = db_session.get(SavingLog, created.id)
    assert saving.amount == Decimal("125.50")
    assert stored.total_amount == Decimal("125.50")


def test_backdated_deposit_rebuilds_running_totals(db_session):
    saving, _, source = _seed_savings(db_session)
    service = SavingLogService(db_session)
    service.create(SavingLogCreate(
        date=date(2026, 2, 2),
        amount=Decimal("50.00"),
        saving_id=saving.id,
        source_id=source.id,
    ))

    service.create(SavingLogCreate(
        date=date(2026, 2, 1),
        amount=Decimal("25.00"),
        saving_id=saving.id,
        source_id=source.id,
    ))

    logs = service.get_all_unpaginated()
    totals = {
        log.date: log.total_amount
        for log in logs
        if log.saving_id == saving.id
    }
    db_session.refresh(saving)
    assert totals == {
        date(2026, 2, 1): Decimal("125.00"),
        date(2026, 2, 2): Decimal("175.00"),
    }
    assert saving.amount == Decimal("175.00")


def test_edit_and_move_deposit_rebalances_both_savings(db_session):
    first, second, source = _seed_savings(db_session)
    service = SavingLogService(db_session)
    created = service.create(SavingLogCreate(
        date=date(2026, 2, 1),
        amount=Decimal("25.00"),
        saving_id=first.id,
        source_id=source.id,
    ))

    service.update(created.id, SavingLogUpdate(
        amount=Decimal("40.00"),
        saving_id=second.id,
    ))

    db_session.refresh(first)
    db_session.refresh(second)
    moved = db_session.get(SavingLog, created.id)
    assert first.amount == Decimal("100.00")
    assert second.amount == Decimal("240.00")
    assert moved.total_amount == Decimal("240.00")


def test_delete_deposit_restores_previous_balance(db_session):
    saving, _, source = _seed_savings(db_session)
    service = SavingLogService(db_session)
    created = service.create(SavingLogCreate(
        date=date(2026, 2, 1),
        amount=Decimal("25.00"),
        saving_id=saving.id,
        source_id=source.id,
    ))

    assert service.delete(created.id) is True

    db_session.refresh(saving)
    assert saving.amount == Decimal("100.00")
    assert db_session.get(SavingLog, created.id).deleted_at is not None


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
    account_log = db_session.execute(
        select(AccountBalanceLog).where(AccountBalanceLog.account_id == account.id)
    ).scalar_one()
    assert account_log.balance_before == Decimal("5000.00")
    assert account_log.amount == Decimal("-1000.00")
    assert account_log.balance_after == Decimal("4000.00")
    assert account_log.source == "term_deposit_open"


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
        .order_by(AccountBalanceLog.id)
    ).scalars().all()
    assert [log.amount for log in logs] == [
        Decimal("-1000.00"),
        Decimal("1005.99"),
    ]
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
