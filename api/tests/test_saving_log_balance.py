from datetime import date
from decimal import Decimal

from models import Account, Bank, Saving, SavingLog, Source
from models.core.enums import CurrencyEnum, SourceTypeEnum
from schemas.savings.saving_log_schema import SavingLogCreate, SavingLogUpdate
from services.savings.saving_log_service import SavingLogService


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
