"""Investment movements linked to their selected instrument."""
import json
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import sessionmaker

from models import Investment, InvestmentInstrument
from position_helpers import make_instrument, seed_book
from routers.investments.investment_instrument_router import create_instrument, delete_instrument, list_instruments, update_instrument
from schemas.investments.investment_instrument_schema import InvestmentInstrumentCreate, InvestmentInstrumentUpdate
from schemas.investments.investment_log_schema import InvestmentLogCreate
from services.investments.investment_instrument_service import InvestmentInstrumentService
from services.investments.investment_log_service import InvestmentLogService
from services.investments.position_service import PositionService

D1 = date(2026, 1, 10)
D2 = date(2026, 2, 10)
D3 = date(2026, 3, 10)


def _make_position(db_session, name: str) -> Investment:
    _, account, category = seed_book(db_session)
    position = Investment(
        description=name,
        date=D1,
        currency="EUR",
        dedup_hash=f"instrument-log-{name}",
        account_id=account.id,
        category_id=category.id,
    )
    db_session.add(position)
    db_session.commit()
    return position


def test_catalog_assignment_is_returned_after_create_and_update(db_session):
    position = _make_position(db_session, "Position")
    sap = make_instrument(db_session, "SAP", "DE0007164600")
    replacement = make_instrument(db_session, "Other instrument", "IE0000000001")

    created = create_instrument(
        position.id,
        InvestmentInstrumentCreate(investment_id=position.id, instrument_id=sap.id),
        db_session,
    )
    assert created.status_code == 201
    assignment = json.loads(created.body)["response"]
    assert assignment["investment_id"] == position.id
    assert assignment["instrument_id"] == sap.id
    assert Decimal(str(assignment["units"])) == 0
    assert assignment["price_per_unit"] is None

    updated = update_instrument(
        assignment["id"], InvestmentInstrumentUpdate(instrument_id=replacement.id), db_session,
    )
    assert updated.status_code == 200
    assert json.loads(updated.body)["response"]["instrument_id"] == replacement.id

    [stored] = json.loads(list_instruments(position.id, db_session).body)["response"]
    assert stored["id"] == assignment["id"]
    assert stored["instrument_id"] == replacement.id


def test_assignments_survive_separate_request_sessions(db_session):
    position = _make_position(db_session, "Cartera Red")
    first = make_instrument(db_session, "First fund", "IE0000000001")
    second = make_instrument(db_session, "Second fund", "IE0000000002")
    replacement = make_instrument(db_session, "Other fund", "IE0000000003")
    position_id, first_id, second_id, replacement_id = position.id, first.id, second.id, replacement.id
    Session = sessionmaker(bind=db_session.get_bind())
    db_session.close()

    assignment_ids = []
    for instrument_id in (first_id, second_id):
        with Session() as request_db:
            response = create_instrument(
                position_id,
                InvestmentInstrumentCreate(investment_id=position_id, instrument_id=instrument_id),
                request_db,
            )
            assert response.status_code == 201
            assignment_ids.append(json.loads(response.body)["response"]["id"])

    with Session() as request_db:
        rows = json.loads(list_instruments(position_id, request_db).body)["response"]
        assert [row["instrument_id"] for row in rows] == [first_id, second_id]

    with Session() as request_db:
        response = update_instrument(
            assignment_ids[0], InvestmentInstrumentUpdate(instrument_id=replacement_id), request_db,
        )
        assert response.status_code == 200

    with Session() as request_db:
        rows = json.loads(list_instruments(position_id, request_db).body)["response"]
        assert [row["instrument_id"] for row in rows] == [replacement_id, second_id]

    with Session() as request_db:
        assert delete_instrument(assignment_ids[0], request_db).status_code == 204

    with Session() as request_db:
        rows = json.loads(list_instruments(position_id, request_db).body)["response"]
        assert [row["instrument_id"] for row in rows] == [second_id]


def test_linked_trade_is_scoped_to_its_instrument_and_investment(db_session):
    first_instrument = make_instrument(db_session, "First fund", "IE0000000001")
    second_instrument = make_instrument(db_session, "Second fund", "IE0000000002")
    position = _make_position(db_session, "Position")
    other_position = _make_position(db_session, "Other position")
    first_leg = InvestmentInstrument(
        investment_id=position.id, instrument_id=first_instrument.id,
    )
    second_leg = InvestmentInstrument(
        investment_id=position.id, instrument_id=second_instrument.id,
    )
    foreign_leg = InvestmentInstrument(
        investment_id=other_position.id, instrument_id=second_instrument.id,
    )
    db_session.add_all([first_leg, second_leg, foreign_leg])
    db_session.commit()
    service = InvestmentLogService(db_session)

    service.create(InvestmentLogCreate(
        date=D1, action="buy", investment_id=position.id,
        investment_instrument_id=first_leg.id, quantity="3", price_per_unit="10",
    ))
    service.create(InvestmentLogCreate(
        date=D1, action="buy", investment_id=position.id,
        investment_instrument_id=second_leg.id, quantity="20", price_per_unit="10",
    ))

    with pytest.raises(ValueError, match="INVESTMENT_INSTRUMENT_MISMATCH"):
        service.create(InvestmentLogCreate(
            date=D2, action="buy", investment_id=position.id,
            investment_instrument_id=foreign_leg.id, quantity="1", price_per_unit="10",
        ))
    with pytest.raises(ValueError, match="INSUFFICIENT_UNITS"):
        service.create(InvestmentLogCreate(
            date=D2, action="sell", investment_id=position.id,
            investment_instrument_id=first_leg.id, quantity="4", price_per_unit="10",
        ))

    sale = service.create(InvestmentLogCreate(
        date=D2, action="sell", investment_id=position.id,
        investment_instrument_id=first_leg.id, quantity="2", price_per_unit="10",
    ))
    assert sale.investment_instrument_id == first_leg.id


def test_composition_and_running_units_are_calculated_per_instrument_leg(db_session):
    first_instrument = make_instrument(db_session, "First fund", "IE0000000003")
    second_instrument = make_instrument(db_session, "Second fund", "IE0000000004")
    position = _make_position(db_session, "Composed position")
    first_leg = InvestmentInstrument(
        investment_id=position.id, instrument_id=first_instrument.id,
    )
    second_leg = InvestmentInstrument(
        investment_id=position.id, instrument_id=second_instrument.id,
    )
    db_session.add_all([first_leg, second_leg])
    db_session.commit()
    logs = InvestmentLogService(db_session)
    first_buy = logs.create(InvestmentLogCreate(
        date=D1, action="buy", investment_id=position.id,
        investment_instrument_id=first_leg.id, quantity="10", price_per_unit="100",
    ))
    second_buy = logs.create(InvestmentLogCreate(
        date=D2, action="buy", investment_id=position.id,
        investment_instrument_id=second_leg.id, quantity="5", price_per_unit="200",
    ))
    first_sale = logs.create(InvestmentLogCreate(
        date=D3, action="sell", investment_id=position.id,
        investment_instrument_id=first_leg.id, quantity="2", price_per_unit="110",
    ))

    [first, second] = InvestmentInstrumentService(db_session).get_by_investments([position.id])[position.id]
    detail = PositionService(db_session, providers=[]).get_position(position.id)

    assert (first.units, first.price_per_unit, first.total, first.percentage) == (
        Decimal("8"), Decimal("100"), Decimal("800"), Decimal("44.44"),
    )
    assert (second.units, second.price_per_unit, second.total, second.percentage) == (
        Decimal("5"), Decimal("200"), Decimal("1000"), Decimal("55.56"),
    )
    assert [(part.units, part.avg_price, part.estimated_value) for part in detail.composition] == [
        (Decimal("8"), Decimal("100"), Decimal("800")),
        (Decimal("5"), Decimal("200"), Decimal("1000")),
    ]
    assert detail.units is None and detail.avg_price is None
    assert [(movement.id, movement.units_after) for movement in detail.movements] == [
        (first_buy.id, Decimal("10")),
        (second_buy.id, Decimal("5")),
        (first_sale.id, Decimal("8")),
    ]
    assert detail.realized_pl == Decimal("20.00")
