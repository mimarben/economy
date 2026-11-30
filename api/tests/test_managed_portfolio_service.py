from datetime import date, datetime
from decimal import Decimal

import pytest

from models.investments.market_quote_history_model import MarketDailyClose
from schemas.investments.investment_log_schema import InvestmentLogCreate
from schemas.investments.managed_portfolio_schema import FundTradeCreate, PortfolioOpeningCreate
from services.investments.investment_log_service import InvestmentLogService
from services.investments.managed_portfolio_service import ManagedPortfolioService
from services.investments.position_service import PositionService

from position_helpers import add_movement, make_instrument, make_position

D = Decimal
FIRST = "IE0032126645"
SECOND = "LU0389811539"
OPENING = date(2026, 1, 5)


def create_book(db, cash=None):
    portfolio = make_instrument(db, "Portfolio", asset_class="MANAGED_PORTFOLIO")
    funds = [make_instrument(db, name, isin=isin) for name, isin in [("First", FIRST), ("Second", SECOND)]]
    position = make_position(db, instrument=portfolio, name="Tracked")
    add_movement(db, position, "deposit", OPENING, amount="100")
    add_movement(db, position, "hold", OPENING, current_value="161")
    service = ManagedPortfolioService(db)
    service.create_opening(position.id, PortfolioOpeningCreate(
        date=OPENING, nav_date=date(2026, 1, 2), cash=cash,
        funds=[
            {"isin": FIRST, "quantity": "10", "nav": "10", "reported_cost": "50"},
            {"isin": SECOND, "quantity": "3", "nav": "20", "reported_cost": "54"},
        ],
    ), None)
    return position, service, funds


def trade(isin=FIRST, when=date(2026, 1, 6), **changes):
    return FundTradeCreate.model_validate({
        "date": when, "isin": isin, "action": "buy", "quantity": "2", "price_per_unit": "20", **changes,
    })


def close(db, fund, day, price, currency="EUR"):
    db.add(MarketDailyClose(
        instrument_id=fund.id, listing=f"NAV:{fund.isin}", day=day,
        quoted_at=datetime.combine(day, datetime.min.time()), price=D(price), currency=currency,
    ))
    db.commit()


def test_opening_is_not_a_purchase_and_keeps_bank_cost_separate(db_session):
    position, service, _ = create_book(db_session)
    positions = PositionService(db_session)
    result = positions.list_positions()
    row, = result.positions
    book = row.managed_portfolio
    first = next(fund for fund in book.funds if fund.isin == FIRST)
    assert (book.opening_funds_value, book.funds_value, book.gain) == (D(160), D(160), D(0))
    assert (row.bank_value, row.value, book.value, book.cash) == (D(161), D(161), None, None)
    assert (first.purchase_average, first.average_price, first.comparable_average, first.comparable_gain) == (
        None, D(10), D(5), D(50),
    )
    assert first.weight_pct == D("62.5")
    assert first.comparable_gain_pct == D(100)
    assert first.trades == [] and book.contributions == 0
    assert result.totals[0].positions == 1
    service.set_opening_cash(position.id, D(1), None)
    value = positions.list_positions().totals[0]
    assert (value.value, value.market_value, value.bank_value) == (D(161), D(161), None)


def test_weighted_price_internal_cash_and_common_dated_nav(db_session):
    position, service, funds = create_book(db_session, cash=D(0))
    add_movement(db_session, position, "deposit", date(2026, 1, 6), amount="500")
    service.save_trade(position.id, trade(fees="1"), None)
    service.save_trade(position.id, trade(when=date(2026, 1, 7), quantity="8", price_per_unit="30"), None)
    add_movement(db_session, position, "withdraw", date(2026, 1, 7), amount="100")
    day = date(2026, 1, 8)
    close(db_session, funds[0], day, "21")
    close(db_session, funds[1], day, "20", "USD")
    positions = PositionService(db_session)
    result = positions.get_position(position.id).managed_portfolio
    assert result.funds_value is None and result.gain is None
    assert all(fund.weight_pct is None for fund in result.funds)
    close(db_session, funds[0], date(2026, 1, 9), "30")
    close(db_session, funds[1], date(2026, 1, 9), "22")
    result = positions.get_position(position.id).managed_portfolio
    first = next(fund for fund in result.funds if fund.isin == FIRST)
    assert (first.quantity, first.purchase_average, first.average_price, first.comparable_average) == (
        D(20), D(28), D(19), D("16.5"),
    )
    assert [entry.amount for entry in first.trades] == [D(41), D(240)]
    assert first.weight_pct.quantize(D(".01")) == D("90.09")
    assert (result.funds_value, result.cash, result.contributions, result.withdrawals, result.value, result.gain) == (
        D(666), D(119), D(500), D(100), D(785), D(225),
    )


def test_scoped_updates_and_backdated_sales_preserve_nonnegative_units(db_session):
    position, service, _ = create_book(db_session)
    with pytest.raises(ValueError, match="INVESTMENT_NOT_FOUND"):
        service.save_trade(position.id, trade(), 999999)
    with pytest.raises(ValueError, match="PORTFOLIO_INVALID_DATE"):
        service.save_trade(position.id, trade(when=OPENING), None)
    with pytest.raises(ValueError, match="PORTFOLIO_RECORD_TRADE_BY_FUND"):
        InvestmentLogService(db_session).create(InvestmentLogCreate(
            investment_id=position.id, date=date(2026, 1, 6), action="buy", quantity=D(1), price_per_unit=D(10),
        ))
    bought = service.save_trade(position.id, trade(), None)
    sold = service.save_trade(position.id, trade(when=date(2026, 1, 7), action="sell", quantity="12"), None)
    with pytest.raises(ValueError, match="INSUFFICIENT_UNITS"):
        service.save_trade(position.id, trade(quantity="1", amount="40"), None, bought)
    with pytest.raises(ValueError, match="INSUFFICIENT_UNITS"):
        service.delete_trade(position.id, bought, None)
    service.delete_trade(position.id, sold, None)
    service.save_trade(position.id, trade(quantity="1"), None, bought)
    first = next(f for f in PositionService(db_session).get_position(position.id).managed_portfolio.funds if f.isin == FIRST)
    assert (first.quantity, [entry.quantity for entry in first.trades]) == (D(11), [D(1)])
    assert first.trades[0].amount == D(20)


def test_twelve_equal_contributions_do_not_make_equal_trade_weights(db_session):
    position, service, funds = create_book(db_session, cash=D(0))
    for month in range(1, 13):
        day = date(2026, 1, 5 + month)
        add_movement(db_session, position, "deposit", day, amount="500")
        # Alternate one ISIN's execution price without changing the amount bought.
        quantity, price = ("2", "100") if month % 2 else ("1", "200")
        service.save_trade(position.id, trade(when=day, quantity=quantity, price_per_unit=price), None)
        service.save_trade(position.id, trade(isin=SECOND, when=day, quantity="3", price_per_unit="100"), None)
    day = date(2026, 1, 17)
    close(db_session, funds[0], day, "150")
    close(db_session, funds[1], day, "110")
    result = PositionService(db_session).get_position(position.id).managed_portfolio
    tracked = {fund.isin: fund for fund in result.funds}
    assert result.contributions == D("6000") and result.cash == 0
    assert (tracked[FIRST].quantity, tracked[SECOND].quantity) == (D(28), D(39))
    assert tracked[FIRST].purchase_average.quantize(D(".01")) == D("133.33")
    assert result.value == D("8490") and result.gain == D("2330")


def test_trade_exposes_exact_decimals_without_replacing_numeric_fields(db_session):
    position, service, _ = create_book(db_session)
    service.save_trade(position.id, trade(quantity="2.12345678", price_per_unit="20.00000001", fees="0.1234567891"), None)
    book = PositionService(db_session).get_position(position.id).managed_portfolio
    first = next(fund for fund in book.funds if fund.isin == FIRST)
    entry, = first.trades
    assert entry.model_dump()["quantity"] == D("2.12345678")
    assert entry.model_dump()["exact"] == {
        "quantity": "2.12345678", "price_per_unit": "20.00000001", "fees": "0.1234567891", "amount": "42.59",
    }
