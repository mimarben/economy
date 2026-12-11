"""Groups and valuation origins in PositionService.

These tests build positions against the current schema (units live in
``investment_instruments`` legs, not on ``investments``) and pin the
behaviour the dashboard relies on:

- a group sums its funds and keeps market / bank / cost apart,
- a leg without a quote is valued at cost but reported as ``cost``,
- the P/L percentage of a group always comes from the same ``total_pl`` the
  UI shows in euros.
"""
from datetime import date
from decimal import Decimal

from models import (
    Account,
    Bank,
    Instrument,
    Investment,
    InvestmentInstrument,
    InvestmentLog,
    InvestmentsCategory,
)
from position_helpers import seed_quote
from services.investments.position_service import PositionService

D1 = date(2026, 1, 10)
D2 = date(2026, 2, 10)
CENT = Decimal("0.01")


def _book(db):
    bank = Bank(name="Test Bank", description="T", active=True, cif="B12345678")
    db.add(bank)
    db.commit()
    account = Account(
        name="Account", iban="ES1111111111111111111111",
        currency="EUR", active=True, bank_id=bank.id,
    )
    category = InvestmentsCategory(name="Cat", description="D", active=True)
    db.add_all([account, category])
    db.commit()
    return account, category


def _instrument(db, name, isin, asset_class="FUND"):
    instrument = Instrument(name=name, asset_class=asset_class, currency="EUR", isin=isin)
    db.add(instrument)
    db.commit()
    return instrument


def _position(db, account, category, name, instruments=(), parent=None):
    position = Investment(
        description=name,
        date=D1,
        currency="EUR",
        dedup_hash=f"hash-{name}",
        account_id=account.id,
        category_id=category.id,
        parent_investment_id=parent.id if parent else None,
    )
    db.add(position)
    db.commit()
    legs = [
        InvestmentInstrument(investment_id=position.id, instrument_id=instrument.id)
        for instrument in instruments
    ]
    db.add_all(legs)
    db.commit()
    return position, legs


def _movement(db, position, leg, action, when, quantity=None, price=None,
              amount=None, current_value=None):
    log = InvestmentLog(
        investment_id=position.id,
        source_account_id=position.account_id,
        investment_instrument_id=leg.id if leg else None,
        date=when,
        action=action,
        quantity=Decimal(quantity) if quantity is not None else None,
        price_per_unit=Decimal(price) if price is not None else None,
        invested_amount=Decimal(amount) if amount is not None else None,
        current_value=Decimal(current_value) if current_value is not None else None,
        origin="manual",
        currency="EUR",
    )
    db.add(log)
    db.commit()
    return log


def _group_with_three_funds(db):
    """A portfolio whose funds are quoted, unquoted and bank-valued."""
    account, category = _book(db)
    quoted = _instrument(db, "Quoted fund", "IE0000000001")
    unquoted = _instrument(db, "Unquoted fund", "IE0000000002")
    banked = _instrument(db, "Bank-valued fund", "IE0000000003")

    parent, _ = _position(db, account, category, "Group")
    first, [first_leg] = _position(db, account, category, "Quoted", [quoted], parent=parent)
    second, [second_leg] = _position(db, account, category, "Unquoted", [unquoted], parent=parent)
    third, [third_leg] = _position(db, account, category, "Banked", [banked], parent=parent)

    _movement(db, first, first_leg, "buy", D1, quantity="10", price="100")
    _movement(db, second, second_leg, "buy", D1, quantity="10", price="50")
    _movement(db, third, third_leg, "buy", D1, quantity="10", price="30")
    _movement(db, third, None, "hold", D2, quantity="10", price="36", current_value="360")
    seed_quote(db, quoted, "110")
    return parent


def test_group_sums_market_cost_and_bank_value(db_session):
    parent = _group_with_three_funds(db_session)

    result = PositionService(db_session, providers=[]).list_positions()
    group = next(item for item in result.positions if item.investment_id == parent.id)

    assert group.has_members
    assert group.value == Decimal("1960.00")  # 1100 quoted + 500 cost + 360 bank
    assert group.market_value == Decimal("1100.00")
    assert group.cost_value == Decimal("500.00")
    assert group.cash_in == Decimal("1800.00")

    [total] = result.totals
    assert total.value == Decimal("1960.00")
    assert total.market_value == Decimal("1100.00")
    assert total.cost_value == Decimal("500.00")
    assert total.bank_value == Decimal("360.00")
    assert total.unvalued == 0
    assert total.value == total.market_value + total.cost_value + total.bank_value


def test_group_pl_percentage_matches_the_euros_shown(db_session):
    parent = _group_with_three_funds(db_session)

    result = PositionService(db_session, providers=[]).list_positions()
    group = next(item for item in result.positions if item.investment_id == parent.id)
    [total] = result.totals

    expected = (group.total_pl * 100 / group.cash_in).quantize(CENT)
    assert group.pl_pct == expected == Decimal("8.89")
    assert total.pl_pct == group.pl_pct


def test_leg_without_quote_is_reported_as_cost_not_as_bank(db_session):
    account, category = _book(db_session)
    instrument = _instrument(db_session, "Unquoted fund", "IE0000000004")
    position, [leg] = _position(db_session, account, category, "Unquoted", [instrument])
    _movement(db_session, position, leg, "buy", D1, quantity="10", price="50")

    item = PositionService(db_session, providers=[]).get_position(position.id)

    assert item.value == Decimal("500.00")
    assert item.valuation_source == "cost"
    assert item.cost_value == Decimal("500.00")
    assert item.market_value is None
    assert item.pl_pct == Decimal("0.00")
    assert item.unrealized_pl == Decimal("0.00")
