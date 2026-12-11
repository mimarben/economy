from datetime import date
from hashlib import sha256

from models import Account, Bank, Investment, InvestmentLog, InvestmentsCategory
from schemas.investments.investment_schema import InvestmentCreate, InvestmentUpdate
from services.core.dedup_service import generate_dedup_hash
from services.investments.investment_service import InvestmentService


def test_position_account_can_be_updated_when_dialog_sends_instrument_id(db_session):
    bank = Bank(name="Account Move Bank", cif="M00000001", active=True)
    db_session.add(bank)
    db_session.flush()

    source = Account(
        name="Source",
        iban="ES1100000000000000000001",
        currency="EUR",
        active=True,
        bank_id=bank.id,
    )
    destination = Account(
        name="Destination",
        iban="ES1100000000000000000002",
        currency="EUR",
        active=True,
        bank_id=bank.id,
    )
    category = InvestmentsCategory(
        name="Account Move Category",
        description="Test category",
        active=True,
    )
    db_session.add_all([source, destination, category])
    db_session.commit()

    service = InvestmentService(db_session)
    position = service.create(InvestmentCreate(
        description="Fondo NARANJA Garantizado 2026 II",
        date=date(2026, 1, 1),
        currency="EUR",
        account_id=source.id,
        category_id=category.id,
    ))

    update = InvestmentUpdate.model_validate({
        "account_id": destination.id,
        "instrument_id": 24,
    })
    result = service.update(position.id, update)

    assert result.account_id == destination.id


def test_moving_group_changes_default_account_but_keeps_historical_funding(db_session):
    bank = Bank(name="Grouped Account Move Bank", cif="M00000002", active=True)
    db_session.add(bank)
    db_session.flush()
    source = Account(
        name="Source",
        iban="ES1100000000000000000011",
        currency="EUR",
        active=True,
        bank_id=bank.id,
    )
    destination = Account(
        name="Destination",
        iban="ES1100000000000000000012",
        currency="EUR",
        active=True,
        bank_id=bank.id,
    )
    category = InvestmentsCategory(
        name="Grouped Account Move Category",
        description="Test category",
        active=True,
    )
    db_session.add_all([source, destination, category])
    db_session.flush()
    parent = Investment(
        description="Cartera Red",
        date=date(2026, 1, 1),
        currency="EUR",
        dedup_hash=sha256(b"group-parent").hexdigest(),
        account_id=source.id,
        category_id=category.id,
    )
    db_session.add(parent)
    db_session.flush()
    fund = Investment(
        description="Index fund",
        date=date(2026, 1, 1),
        currency="EUR",
        dedup_hash=sha256(b"group-fund").hexdigest(),
        account_id=source.id,
        category_id=category.id,
        parent_investment_id=parent.id,
    )
    db_session.add(fund)
    db_session.flush()
    movement = InvestmentLog(
        investment_id=fund.id,
        source_account_id=source.id,
        date=date(2026, 1, 2),
        action="BUY",
        invested_amount="450",
        currency="EUR",
    )
    db_session.add(movement)
    db_session.commit()

    result = InvestmentService(db_session).update(
        parent.id,
        InvestmentUpdate.model_validate({"account_id": destination.id}),
    )

    db_session.refresh(fund)
    db_session.refresh(movement)
    assert result.account_id == destination.id
    assert fund.account_id == destination.id
    assert parent.dedup_hash == generate_dedup_hash(
        destination.id, parent.date, 0, parent.description,
    )
    assert fund.dedup_hash == generate_dedup_hash(
        destination.id, fund.date, 0, fund.description,
    )
    assert movement.source_account_id == source.id
