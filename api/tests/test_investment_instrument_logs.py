"""Investment movements linked to their selected instrument."""
import json
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import sessionmaker

from models import Investment, InvestmentInstrument, ManagedPortfolioFundEntry, ManagedPortfolioOpening
from position_helpers import make_instrument, seed_book, seed_quote
from routers.investments.investment_instrument_router import create_instrument, delete_instrument, list_instruments, update_instrument
from routers.investments.investment_log_router import create as create_investment_log
from schemas.investments.investment_instrument_schema import InvestmentInstrumentCreate, InvestmentInstrumentUpdate
from schemas.investments.investment_log_schema import InvestmentLogCreate, InvestmentTransferCreate, InvestmentLogUpdate
from schemas.investments.managed_portfolio_schema import FundTradeCreate
from services.investments.investment_instrument_service import InvestmentInstrumentService
from services.investments.investment_log_service import InvestmentLogService
from services.investments.managed_portfolio_service import ManagedPortfolioService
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


def test_administrator_can_create_log_for_any_investment(db_session):
    position = _make_position(db_session, "Admin investment log")

    response = create_investment_log(
        InvestmentLogCreate(
            date=D1,
            action="buy",
            investment_id=position.id,
            quantity="1",
            price_per_unit="10",
        ),
        db_session,
        current_user_id=999,
        current_user_role="administrator",
    )

    assert response.status_code == 201


@pytest.mark.parametrize(("quantity", "price", "expected_quantity", "expected_price"), [
    ("2", None, "2", "10"),
    (None, "10", "2", "10"),
])
def test_sale_infers_missing_value_after_subtracting_fees(db_session, quantity, price, expected_quantity, expected_price):
    position = _make_position(db_session, "Sale inference")
    logs = InvestmentLogService(db_session)
    logs.create(InvestmentLogCreate(date=D1, action="buy", investment_id=position.id, quantity="3", price_per_unit="10"))
    sale = logs.create(InvestmentLogCreate(
        date=D2, action="sell", investment_id=position.id, quantity=quantity,
        price_per_unit=price, invested_amount="21", fees="1",
    ))
    assert (sale.quantity, sale.price_per_unit, sale.invested_amount) == (
        Decimal(expected_quantity), Decimal(expected_price), Decimal("21"),
    )


def test_sale_fee_updates_recalculate_legacy_and_new_automatic_totals(db_session):
    position = _make_position(db_session, "Sale update")
    logs = InvestmentLogService(db_session)
    logs.create(InvestmentLogCreate(date=D1, action="buy", investment_id=position.id, quantity="3", price_per_unit="10"))
    sale = logs.create(InvestmentLogCreate(
        date=D2, action="sell", investment_id=position.id, quantity="2", price_per_unit="10", fees="1",
    ))
    assert sale.invested_amount == Decimal("21")
    assert logs.update(sale.id, InvestmentLogUpdate(fees="0")).invested_amount == Decimal("20")
    legacy = logs.update(sale.id, InvestmentLogUpdate(fees="1", invested_amount="19"))
    assert legacy.invested_amount == Decimal("19")
    assert logs.update(sale.id, InvestmentLogUpdate(fees="2")).invested_amount == Decimal("22")
    manual = logs.update(sale.id, InvestmentLogUpdate(invested_amount="25"))
    assert logs.update(manual.id, InvestmentLogUpdate(fees="3")).invested_amount == Decimal("23")


def test_managed_sale_fee_update_recalculates_legacy_total(db_session, monkeypatch):
    position = _make_position(db_session, "Legacy managed sale")
    fund = make_instrument(db_session, "Managed fund", "IE0000000009")
    db_session.add(ManagedPortfolioOpening(investment_id=position.id, date=D1, nav_date=D1))
    db_session.add(ManagedPortfolioFundEntry(
        investment_id=position.id, instrument_id=fund.id, date=D1, action="opening",
        quantity=Decimal("3"), price_per_unit=Decimal("10"),
    ))
    db_session.commit()
    service = ManagedPortfolioService(db_session)
    monkeypatch.setattr(service, "_lock", lambda *_: position)
    monkeypatch.setattr(service, "_validate_fund", lambda *_: fund)
    data = FundTradeCreate(date=D2, isin=fund.isin, action="sell", quantity=2, price_per_unit=10, fees=1)
    sale_id = service.save_trade(position.id, data, None)
    sale = db_session.get(ManagedPortfolioFundEntry, sale_id)
    assert sale.amount == Decimal("21")
    sale.amount = Decimal("19")
    db_session.commit()
    service.save_trade(position.id, data.model_copy(update={"amount": Decimal("19")}), None, sale_id)
    db_session.refresh(sale)
    assert sale.amount == Decimal("19")
    service.save_trade(position.id, data.model_copy(update={"amount": Decimal("19"), "fees": Decimal("2")}), None, sale_id)
    db_session.refresh(sale)
    assert sale.amount == Decimal("22")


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
    assignments = InvestmentInstrumentService(db_session)
    with pytest.raises(ValueError, match="INSTRUMENT_HAS_MOVEMENTS"):
        assignments.update(first_leg.id, InvestmentInstrumentUpdate(instrument_id=second_instrument.id))
    with pytest.raises(ValueError, match="INSTRUMENT_HAS_MOVEMENTS"):
        assignments.delete(first_leg.id)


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
    assert detail.value is None and detail.valuation_source == "none"
    assert [(movement.id, movement.units_after) for movement in detail.movements] == [
        (first_buy.id, Decimal("10")),
        (second_buy.id, Decimal("5")),
        (first_sale.id, Decimal("8")),
    ]
    assert detail.realized_pl == Decimal("20.00")
    seed_quote(db_session, first_instrument, "120")
    assert PositionService(db_session, providers=[]).get_position(position.id).value is None
    seed_quote(db_session, second_instrument, "240")
    valued = PositionService(db_session, providers=[]).get_position(position.id)
    assert (valued.value, valued.valuation_source) == (Decimal("2160"), "market")


def test_parent_instruments_include_child_movements_and_only_complete_market_weights(db_session):
    first = make_instrument(db_session, "First fund", "IE0000000005")
    second = make_instrument(db_session, "Second fund", "IE0000000006")
    parent = _make_position(db_session, "Parent")
    child = _make_position(db_session, "Child")
    other_child = _make_position(db_session, "Other child")
    child.parent_investment_id = parent.id
    other_child.parent_investment_id = parent.id
    parent_first = InvestmentInstrument(investment_id=parent.id, instrument_id=first.id)
    parent_second = InvestmentInstrument(investment_id=parent.id, instrument_id=second.id)
    child_first = InvestmentInstrument(investment_id=child.id, instrument_id=first.id)
    child_second = InvestmentInstrument(investment_id=other_child.id, instrument_id=second.id)
    db_session.add_all([parent_first, parent_second, child_first, child_second])
    db_session.commit()
    logs = InvestmentLogService(db_session)
    logs.create(InvestmentLogCreate(
        date=D1, action="buy", investment_id=child.id,
        investment_instrument_id=child_first.id, quantity="10", price_per_unit="100",
    ))
    logs.create(InvestmentLogCreate(
        date=D2, action="sell", investment_id=child.id,
        investment_instrument_id=child_first.id, quantity="2", price_per_unit="110",
    ))
    logs.create(InvestmentLogCreate(
        date=D1, action="buy", investment_id=other_child.id,
        investment_instrument_id=child_second.id, quantity="5", price_per_unit="200",
    ))
    seed_quote(db_session, first, "120")

    [a, b] = InvestmentInstrumentService(db_session).get_by_investment(parent.id)
    assert (a.units, a.market_price, a.market_total) == (Decimal("8"), Decimal("120"), Decimal("960"))
    assert a.market_percentage is None
    assert (b.market_price, b.market_total, b.market_percentage) == (None, None, None)

    seed_quote(db_session, second, "240")
    [a, b] = InvestmentInstrumentService(db_session).get_by_investment(parent.id)
    assert (a.market_percentage, b.market_percentage) == (Decimal("44.44"), Decimal("55.56"))


def test_market_price_is_not_used_for_another_currency(db_session):
    instrument = make_instrument(db_session, "Foreign quote", "IE0000000007")
    position = _make_position(db_session, "Foreign quote position")
    leg = InvestmentInstrument(investment_id=position.id, instrument_id=instrument.id)
    db_session.add(leg)
    db_session.commit()
    InvestmentLogService(db_session).create(InvestmentLogCreate(
        date=D1, action="buy", investment_id=position.id,
        investment_instrument_id=leg.id, quantity="2", price_per_unit="10",
    ))
    seed_quote(db_session, instrument, "12", currency="USD")
    [result] = InvestmentInstrumentService(db_session).get_by_investment(position.id)
    assert result.units == Decimal("2")
    assert (result.market_price, result.market_total, result.market_percentage) == (None, None, None)


def test_fund_transfer_is_atomic_preserves_cost_and_cannot_be_edited_separately(db_session):
    source_instrument = make_instrument(db_session, "Source", "IE0000000008")
    target_instrument = make_instrument(db_session, "Target", "IE0000000009")
    parent = _make_position(db_session, "Transfer group")
    source = _make_position(db_session, "Source position")
    target = _make_position(db_session, "Target position")
    source.parent_investment_id = target.parent_investment_id = parent.id
    source_leg = InvestmentInstrument(investment_id=source.id, instrument_id=source_instrument.id)
    target_leg = InvestmentInstrument(investment_id=target.id, instrument_id=target_instrument.id)
    db_session.add_all([source_leg, target_leg])
    db_session.commit()
    logs = InvestmentLogService(db_session)
    purchase = logs.create(InvestmentLogCreate(
        date=D1, action="buy", investment_id=source.id,
        investment_instrument_id=source_leg.id, quantity="10", price_per_unit="100",
    ))
    payload = InvestmentTransferCreate(
        date=D2, source_leg_id=source_leg.id, target_leg_id=target_leg.id,
        source_quantity="4", target_quantity="8",
    )
    outgoing, incoming = logs.create_transfer(payload)
    assert outgoing.external_ref == incoming.external_ref
    assert (outgoing.quantity, incoming.quantity, incoming.price_per_unit) == (
        Decimal("-4"), Decimal("8"), Decimal("50"),
    )
    with pytest.raises(ValueError, match="TRANSFER_EDIT_UNSUPPORTED"):
        logs.update(incoming.id, InvestmentLogUpdate(quantity="9"))
    with pytest.raises(ValueError, match="TRANSFER_LATER_MOVEMENTS"):
        logs.delete(purchase.id)
    later_sale = logs.create(InvestmentLogCreate(
        date=D3, action="sell", investment_id=target.id,
        investment_instrument_id=target_leg.id, quantity="1", price_per_unit="60",
    ))
    with pytest.raises(ValueError, match="TRANSFER_LATER_MOVEMENTS"):
        logs.delete(outgoing.id)
    assert logs.get_by_id(incoming.id) is not None
    assert logs.delete(later_sale.id)
    assert logs.delete(outgoing.id)
    assert logs.get_by_id(incoming.id) is None


def test_fund_transfer_rejects_insufficient_units_without_creating_either_leg(db_session):
    source_instrument = make_instrument(db_session, "Source", "IE0000000010")
    target_instrument = make_instrument(db_session, "Target", "IE0000000011")
    position = _make_position(db_session, "Transfer")
    source = InvestmentInstrument(investment_id=position.id, instrument_id=source_instrument.id)
    target = InvestmentInstrument(investment_id=position.id, instrument_id=target_instrument.id)
    db_session.add_all([source, target])
    db_session.commit()
    service = InvestmentLogService(db_session)
    with pytest.raises(ValueError, match="INSUFFICIENT_UNITS"):
        service.create_transfer(InvestmentTransferCreate(
            date=D1, source_leg_id=source.id, target_leg_id=target.id,
            source_quantity="1", target_quantity="2",
        ))
    assert service.repository.get_by_investment(position.id) == []


def test_group_total_includes_parent_flows_and_child_trades(db_session):
    instrument = make_instrument(db_session, "Fund", "IE0000000012")
    parent = _make_position(db_session, "Group with flows")
    child = _make_position(db_session, "Group member")
    child.parent_investment_id = parent.id
    leg = InvestmentInstrument(investment_id=child.id, instrument_id=instrument.id)
    db_session.add(leg)
    db_session.commit()
    logs = InvestmentLogService(db_session)
    for action, amount in (("deposit", "1000"), ("withdraw", "200")):
        logs.create(InvestmentLogCreate(
            date=D1, action=action, investment_id=parent.id, invested_amount=amount,
        ))
    logs.create(InvestmentLogCreate(
        date=D1, action="buy", investment_id=child.id,
        investment_instrument_id=leg.id, quantity="10", price_per_unit="50",
    ))
    logs.create(InvestmentLogCreate(
        date=D2, action="sell", investment_id=child.id,
        investment_instrument_id=leg.id, quantity="2", price_per_unit="60",
    ))
    position = PositionService(db_session, providers=[]).get_position(parent.id)
    assert (position.cash_in, position.cash_out, position.net_contributed) == (
        Decimal("1500"), Decimal("320"), Decimal("1180"),
    )
