"""PositionService and the log service: what the positions endpoints return."""
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from models import Account, AccountUser, MarketQuote, User, UserRoleEnum
from models.investments.market_quote_history_model import MarketDailyClose
from position_helpers import (
    add_movement,
    make_instrument,
    make_position,
    seed_book,
    seed_quote,
)
from schemas.investments.investment_composition_schema import CompositionUpsertRequest
from schemas.investments.investment_log_schema import InvestmentLogCreate, InvestmentLogUpdate
from services.investments.investment_composition_service import InvestmentCompositionService
from services.investments.investment_log_service import InvestmentLogService
from services.investments.market_quote_service import MarketQuoteService
from services.investments.market_provider import MarketDataProvider, ProviderQuote, listing_symbol
from services.investments.position_service import PositionService

D1 = date(2026, 1, 10)
D2 = date(2026, 2, 10)
D3 = date(2026, 3, 10)


class FakeProvider(MarketDataProvider):
    """Scripted provider: returns canned quotes and counts calls."""

    def __init__(self, quotes: dict):
        self.quotes = quotes
        self.calls: list = []

    @property
    def source_name(self) -> str:
        return "fake"

    def fetch_quote(self, isin, known_symbol=None, ticker=None, exchange=None):
        self.calls.append((isin, ticker, exchange))
        quote = self.quotes.get(ticker or isin)
        if quote is None:
            return None
        return ProviderQuote(
            isin=isin, symbol=listing_symbol(ticker, exchange) or isin, name=None, instrument_type="ETF",
            currency="EUR", last_price=Decimal(quote[0]), previous_close=Decimal(quote[1]),
            source="fake",
        )


def _service(db_session, quotes=None):
    provider = FakeProvider(quotes or {})
    return PositionService(db_session, providers=[provider]), provider


def test_grouped_funds_use_ordinary_logs_and_are_counted_once(db_session):
    parent = make_position(db_session, make_instrument(db_session, "Group", asset_class="MANAGED_PORTFOLIO"))
    first = make_position(db_session, make_instrument(db_session, "Fund A", "IE0032126645"))
    second = make_position(db_session, make_instrument(db_session, "Fund B", "LU0389811539"))
    first.parent_investment_id = second.parent_investment_id = parent.id
    db_session.commit()
    opening = add_movement(db_session, first, "buy", D1, quantity="20", price="74.22", amount="1484.41")
    opening.external_ref = "portfolio-opening:1"
    add_movement(db_session, first, "hold", D1, quantity="20", price="81.5", current_value="1630")
    add_movement(db_session, second, "buy", D1, quantity="3", price="10", amount="30")
    add_movement(db_session, second, "hold", D1, quantity="3", price="11", current_value="33")

    log_data = InvestmentLogCreate(date=D2, action="buy", investment_id=first.id, quantity="5", price_per_unit="50")
    logs = InvestmentLogService(db_session)
    with pytest.raises(ValueError, match="PORTFOLIO_RECORD_TRADE_BY_FUND"):
        logs.create(log_data.model_copy(update={"investment_id": parent.id}))
    logs.create(log_data)

    service, _ = _service(db_session)
    result = service.list_positions()
    group = service.get_position(parent.id)
    child = service.get_position(first.id)
    assert group.has_members and not group.has_composition
    assert (child.parent_investment_id, child.units, child.avg_price, child.cash_in, child.fees) == (
        parent.id, Decimal(25), Decimal("69.3764"), Decimal("1734.41"), Decimal(0),
    )
    assert (group.value, group.cash_in) == (Decimal("2070.50"), Decimal("1764.41"))
    totals, = result.totals
    assert (totals.positions, totals.value, totals.cash_in) == (1, group.value, group.cash_in)


# ─────────────────────────────────────────────────────────────────────────────
# Log service: what the user types vs what gets stored
# ─────────────────────────────────────────────────────────────────────────────

class TestInvestmentLogService:
    def test_buy_amount_and_currency_are_calculated(self, db_session):
        position = make_position(db_session)

        log = InvestmentLogService(db_session).create(InvestmentLogCreate(
            date=D1, action="buy", investment_id=position.id,
            quantity="14", price_per_unit="312.30", fees="1",
        ))

        assert log.invested_amount == Decimal("4373.20")
        assert log.currency == "EUR"
        assert log.origin == "manual"
        assert log.current_value is None

    def test_sell_amount_deducts_the_commission(self, db_session):
        position = make_position(db_session)
        service = InvestmentLogService(db_session)
        service.create(InvestmentLogCreate(
            date=D1, action="buy", investment_id=position.id, quantity="10", price_per_unit="100",
        ))

        log = service.create(InvestmentLogCreate(
            date=D2, action="sell", investment_id=position.id, quantity="4", price_per_unit="150", fees="5",
        ))

        assert log.invested_amount == Decimal("595.00")

    @pytest.mark.parametrize(("quantity", "price", "expected_quantity", "expected_price"), [
        ("3", None, "3", "33.33333333"),
        (None, "30", "3.33333333", "30"),
    ])
    def test_buy_infers_the_missing_value_from_the_total_after_fees(
        self, db_session, quantity, price, expected_quantity, expected_price,
    ):
        position = make_position(db_session)
        log = InvestmentLogService(db_session).create(InvestmentLogCreate(
            date=D1, action="buy", investment_id=position.id, quantity=quantity,
            price_per_unit=price, invested_amount="101", fees="1",
        ))

        assert log.quantity == Decimal(expected_quantity)
        assert log.price_per_unit == Decimal(expected_price)
        assert log.invested_amount == Decimal("101")

    def test_sell_infers_units_from_net_proceeds_and_checks_the_balance(self, db_session):
        position = make_position(db_session)
        add_movement(db_session, position, "buy", D1, quantity="3", price="10", amount="30")
        service = InvestmentLogService(db_session)
        sale = InvestmentLogCreate(
            date=D2, action="sell", investment_id=position.id,
            price_per_unit="20", invested_amount="59", fees="1",
        )

        log = service.create(sale)
        assert log.quantity == Decimal("3")
        assert log.invested_amount == Decimal("59")
        with pytest.raises(ValueError, match="INSUFFICIENT_UNITS"):
            service.create(sale.model_copy(update={"date": D3}))

    def test_rejects_a_total_that_cannot_cover_fees_for_an_inferred_purchase(self, db_session):
        position = make_position(db_session)
        service = InvestmentLogService(db_session)

        with pytest.raises(ValueError, match="INVALID_TRADE_AMOUNT"):
            service.create(InvestmentLogCreate(
                date=D1, action="buy", investment_id=position.id,
                quantity="2", invested_amount="1", fees="1",
            ))

    def test_rounds_the_calculated_total_to_cents(self, db_session):
        position = make_position(db_session)
        log = InvestmentLogService(db_session).create(InvestmentLogCreate(
            date=D1, action="buy", investment_id=position.id, quantity="3", price_per_unit="0.335",
        ))

        assert log.invested_amount == Decimal("1.01")

    def test_deposit_records_capital_without_units_and_requires_a_current_balance(self, db_session):
        instrument = make_instrument(db_session, "Managed portfolio", asset_class="MANAGED_PORTFOLIO")
        position = make_position(db_session, instrument)
        logs = InvestmentLogService(db_session)
        deposit = logs.create(InvestmentLogCreate(
            date=D1, action="deposit", investment_id=position.id, invested_amount="40000",
        ))
        logs.create(InvestmentLogCreate(
            date=D2, action="hold", investment_id=position.id, current_value="46000",
        ))
        service, _ = _service(db_session)

        assert deposit.quantity is None and deposit.price_per_unit is None
        item = service.get_position(position.id)
        assert item.net_contributed == Decimal("40000.00")
        assert item.total_pl == Decimal("6000.00")
        assert item.pl_pct == Decimal("15.00")
        assert item.units is None and item.avg_price is None
        assert item.buy_count == 0 and item.contribution_count == 1
        assert item.last_contribution_date == D1

        logs.create(InvestmentLogCreate(
            date=D3, action="deposit", investment_id=position.id, invested_amount="100",
        ))
        item = service.get_position(position.id)
        assert item.net_contributed == Decimal("40100.00")
        assert item.bank_value == Decimal("46000")
        assert item.total_pl is None  # The last statement predates the new contribution.

    def test_deposit_rejects_non_managed_positions_and_conflicting_fields(self, db_session):
        ordinary = make_position(db_session)
        managed = make_position(db_session, make_instrument(db_session, "Managed", asset_class="MANAGED_PORTFOLIO"))
        service = InvestmentLogService(db_session)

        with pytest.raises(ValueError, match="DEPOSIT_MANAGED_ONLY"):
            service.create(InvestmentLogCreate(
                action="deposit", investment_id=ordinary.id, invested_amount="100",
            ))
        with pytest.raises(ValueError, match="DEPOSIT_AMOUNT_ONLY"):
            service.create(InvestmentLogCreate(
                action="deposit", investment_id=managed.id, invested_amount="100", current_value="110",
            ))

    def test_cannot_sell_more_units_than_held(self, db_session):
        position = make_position(db_session)
        service = InvestmentLogService(db_session)
        service.create(InvestmentLogCreate(
            date=D1, action="buy", investment_id=position.id, quantity="10", price_per_unit="100",
        ))

        with pytest.raises(ValueError, match="INSUFFICIENT_UNITS"):
            service.create(InvestmentLogCreate(
                date=D2, action="sell", investment_id=position.id, quantity="11", price_per_unit="100",
            ))

    def test_bank_valuation_keeps_the_value_a_buy_drops_it(self, db_session):
        position = make_position(db_session)
        service = InvestmentLogService(db_session)

        hold = service.create(InvestmentLogCreate(
            date=D1, action="hold", investment_id=position.id, current_value="1000", quantity="10", price_per_unit="100",
        ))
        buy = service.create(InvestmentLogCreate(
            date=D2, action="buy", investment_id=position.id, quantity="1", price_per_unit="100", current_value="999",
        ))

        assert hold.current_value == Decimal("1000")
        assert hold.invested_amount is None
        assert buy.current_value is None, "current_value only means something on 'hold'"

    def test_unknown_action_is_rejected(self, db_session):
        position = make_position(db_session)

        with pytest.raises(ValueError, match="UNSUPPORTED_ACTION"):
            InvestmentLogService(db_session).create(InvestmentLogCreate(
                date=D1, action="split", investment_id=position.id, quantity="2",
            ))

    def test_position_must_exist(self, db_session):
        with pytest.raises(ValueError, match="INVESTMENT_NOT_FOUND"):
            InvestmentLogService(db_session).create(InvestmentLogCreate(
                date=D1, action="buy", investment_id=999, quantity="1", price_per_unit="1",
            ))

    def test_update_recalculates_and_revalidates(self, db_session):
        position = make_position(db_session)
        service = InvestmentLogService(db_session)
        service.create(InvestmentLogCreate(
            date=D1, action="buy", investment_id=position.id, quantity="10", price_per_unit="100",
        ))
        sale = service.create(InvestmentLogCreate(
            date=D2, action="sell", investment_id=position.id, quantity="4", price_per_unit="150",
        ))

        updated = service.update(sale.id, InvestmentLogUpdate(fees="5"))

        assert updated.invested_amount == Decimal("595.00")
        assert updated.quantity == Decimal("4")

        # The other movements bound what this one may do
        with pytest.raises(ValueError, match="INSUFFICIENT_UNITS"):
            service.update(sale.id, InvestmentLogUpdate(quantity="11"))

    def test_update_missing_log_returns_none(self, db_session):
        assert InvestmentLogService(db_session).update(999, InvestmentLogUpdate(note="x")) is None


# ─────────────────────────────────────────────────────────────────────────────
# Position service
# ─────────────────────────────────────────────────────────────────────────────

class TestPositionService:
    def test_position_from_movements(self, db_session):
        instrument = make_instrument(db_session, "Gold ETC", "IE00B579F325", asset_class="ETF")
        position = make_position(db_session, instrument, description="TR: Oro")
        add_movement(db_session, position, "buy", D1, quantity="14", price="312.30", fees="1")
        add_movement(db_session, position, "buy", D2, quantity="6", price="330")
        service, provider = _service(db_session)

        result = service.list_positions()

        assert provider.calls == [], "opening the page never calls the provider"
        [item] = result.positions
        assert item.investment_id == position.id
        assert item.name == "TR: Oro"
        assert item.isin == "IE00B579F325"
        assert item.units == Decimal("20")
        assert item.cash_in == Decimal("6353.20")  # 4373.20 + 1980
        assert item.avg_price == Decimal("317.61")  # (14 x 312.30 + 6 x 330) / 20
        assert item.value is None
        assert item.valuation_source == "none"
        assert item.position_status == "ACTIVE"

    def test_market_valuation_when_the_quote_matches_the_currency(self, db_session):
        instrument = make_instrument(db_session, "Gold ETC", "IE00B579F325", asset_class="ETF")
        position = make_position(db_session, instrument)
        add_movement(db_session, position, "buy", D1, quantity="14", price="312.30", fees="1")
        seed_quote(db_session, instrument, "319.12", "318.00")

        [item] = _service(db_session)[0].list_positions().positions

        assert item.value == Decimal("4467.68")  # 14 x 319.12
        assert item.valuation_source == "market"
        assert item.unrealized_pl == Decimal("94.48"), "the open position includes the buy commission"
        assert item.total_pl == Decimal("94.48"), "the 1 EUR commission is deducted once"
        assert item.pl_pct == Decimal("2.16")

    def test_quote_in_another_currency_is_not_used_to_value(self, db_session):
        instrument = make_instrument(db_session, "Gold ETC", "IE00B579F325", asset_class="ETF")
        position = make_position(db_session, instrument)
        add_movement(db_session, position, "buy", D1, quantity="14", price="312.30")
        seed_quote(db_session, instrument, "261.93", currency="USD")
        add_movement(db_session, position, "hold", D2, current_value="4400")

        [item] = _service(db_session)[0].list_positions().positions

        assert item.quote_status == "currency_mismatch"
        assert item.last_price == Decimal("261.93")
        assert item.value == Decimal("4400"), "falls back to what the bank says"
        assert item.valuation_source == "bank"
        assert item.bank_date == D2

    def test_totals_keep_market_and_bank_valuations_separate(self, db_session):
        instrument = make_instrument(db_session, "Gold", "IE00B579F325", asset_class="ETF")
        quoted = make_position(db_session, instrument)
        bank = make_position(db_session)
        add_movement(db_session, quoted, "buy", D1, quantity="2", price="100")
        add_movement(db_session, quoted, "hold", D2, current_value="208")
        add_movement(db_session, bank, "hold", D2, current_value="500")
        seed_quote(db_session, instrument, "110")

        [total] = _service(db_session)[0].list_positions().totals

        assert total.market_value == Decimal("220")
        assert total.bank_value == Decimal("500")
        assert total.value == Decimal("720")

    def test_position_without_movements(self, db_session):
        instrument = make_instrument(db_session, "Fund", "LU0996175948")
        make_position(db_session, instrument)

        [item] = _service(db_session)[0].list_positions().positions

        assert item.units is None
        assert item.value is None
        assert item.total_pl is None
        assert item.movement_count == 0

    def test_totals_per_currency_and_unvalued(self, db_session):
        gold = make_instrument(db_session, "Gold", "IE00B579F325", asset_class="ETF")
        fund = make_instrument(db_session, "Fund", "LU0996175948")
        first = make_position(db_session, gold)
        second = make_position(db_session, fund)
        add_movement(db_session, first, "buy", D1, quantity="10", price="100")
        add_movement(db_session, second, "buy", D1, quantity="10", price="50")
        seed_quote(db_session, gold, "110")

        result = _service(db_session)[0].list_positions()

        [total] = result.totals
        assert total.currency == "EUR"
        assert total.positions == 2
        assert total.cash_in == Decimal("1500.00")
        assert total.unvalued == 1
        assert total.value == Decimal("1100.00"), "only what is valued is summed"
        assert total.total_pl == Decimal("100.00")

    def test_detail_lists_movements_with_running_state(self, db_session):
        instrument = make_instrument(db_session, "Gold", "IE00B579F325", asset_class="ETF")
        position = make_position(db_session, instrument)
        add_movement(db_session, position, "buy", D1, quantity="10", price="100")
        add_movement(db_session, position, "sell", D2, quantity="4", price="150", fees="5")

        detail = _service(db_session)[0].get_position(position.id)

        assert [(m.action, m.units_after) for m in detail.movements] == [
            ("buy", Decimal("10")), ("sell", Decimal("6")),
        ]
        assert detail.movements[1].amount == Decimal("595.00")
        assert detail.realized_pl == Decimal("195.00")  # 595 - 4 x 100

    def test_detail_of_unknown_position(self, db_session):
        with pytest.raises(ValueError, match="INVESTMENT_NOT_FOUND"):
            _service(db_session)[0].get_position(999)

    def test_only_the_user_own_accounts(self, db_session):
        from services.core.security_service import hash_password

        instrument = make_instrument(db_session, "Fund", "LU0996175948")
        _, account, category = seed_book(db_session)
        user = User(
            name="Ana", surname1="Test", dni="11111111H", email="ana@test.com",
            active=True, password=hash_password("Password1!"), role=UserRoleEnum.USER,
        )
        db_session.add(user)
        db_session.commit()
        db_session.add(AccountUser(account_id=account.id, user_id=user.id))
        db_session.commit()
        other = Account(
            name="Other", iban="ES2222222222222222222222", currency="EUR", active=True,
            bank_id=account.bank_id,
        )
        db_session.add(other)
        db_session.commit()
        mine = make_position(db_session, instrument, name="mine", account=account, category=category)
        make_position(db_session, instrument, name="other", account=other, category=category)

        result = _service(db_session)[0].list_positions(user_id=user.id)

        assert [item.investment_id for item in result.positions] == [mine.id]

    def test_refresh_fetches_the_listing_quote(self, db_session):
        instrument = make_instrument(
            db_session, "Gold ETC", "IE00B579F325", asset_class="ETF",
            ticker="8PSG", exchange="XETR", quote_currency="EUR",
        )
        position = make_position(db_session, instrument)
        make_position(db_session, instrument, name="Same instrument in a second position")
        add_movement(db_session, position, "buy", D1, quantity="14", price="312.30", fees="1")
        service, provider = _service(db_session, {"8PSG": ("319.12", "318.00")})

        items = service.list_positions(refresh=True).positions
        item = next(candidate for candidate in items if candidate.investment_id == position.id)

        assert provider.calls == [("IE00B579F325", "8PSG", "XETR")]
        assert item.last_price == Decimal("319.12")
        assert item.value == Decimal("4467.68")
        stored = db_session.execute(select(MarketQuote)).scalars().one()
        assert stored.symbol == "8PSG.DE" and stored.currency == "EUR"

    def test_managed_portfolio_refreshes_components_but_values_only_the_bank_snapshot(self, db_session):
        parent = make_instrument(db_session, "Managed portfolio", asset_class="MANAGED_PORTFOLIO")
        fund = make_instrument(db_session, "First fund", "IE0032126645")
        missing = make_instrument(db_session, "Second fund", "LU0389811539")
        portfolio = make_position(db_session, parent)
        make_position(db_session, fund, name="Direct position in the same fund")
        add_movement(db_session, portfolio, "hold", D2, current_value="1001.25")
        InvestmentCompositionService(db_session).upsert_composition(parent.id, CompositionUpsertRequest(
            valid_from=D1, allow_incomplete=True,
            items=[
                {"component_instrument_id": fund.id, "weight": "31"},
                {"component_instrument_id": missing.id, "weight": "27"},
            ],
        ))
        service, provider = _service(db_session, {fund.isin: ("74.22", "73.97")})

        before = service.get_position(portfolio.id)
        assert not provider.calls
        assert before.total_pl is None  # The bank balance is not profit without recorded capital.
        assert all(part.last_price is None for part in before.composition)

        result = service.list_positions(refresh=True)
        item = next(candidate for candidate in result.positions if candidate.investment_id == portfolio.id)
        parts = {part.instrument_id: part for part in item.composition}
        assert provider.calls.count((fund.isin, None, None)) == 1
        assert provider.calls.count((missing.isin, None, None)) == 1
        assert item.value == Decimal("1001.25")
        assert item.valuation_source == "bank"
        assert result.totals[0].value == item.value
        assert parts[fund.id].last_price == Decimal("74.22")
        assert parts[fund.id].quote_currency == "EUR"
        assert parts[fund.id].estimated_value == Decimal("310.39")
        assert parts[missing.id].estimated_value == Decimal("270.34")
        assert parts[missing.id].quote_status == "unavailable"

    def test_managed_estimate_uses_only_complete_common_prices_and_reanchors_after_a_deposit(self, db_session):
        parent = make_instrument(db_session, "Managed portfolio", asset_class="MANAGED_PORTFOLIO")
        first = make_instrument(db_session, "First fund", "IE0032126645")
        second = make_instrument(db_session, "Second fund", "LU0389811539")
        position = make_position(db_session, parent)
        add_movement(db_session, position, "deposit", D1, amount="800")
        add_movement(db_session, position, "hold", D1, current_value="1000")
        InvestmentCompositionService(db_session).upsert_composition(parent.id, CompositionUpsertRequest(
            valid_from=D1, items=[
                {"component_instrument_id": first.id, "weight": "70"},
                {"component_instrument_id": second.id, "weight": "30"},
            ],
        ))
        service, _ = _service(db_session)

        def nav(instrument, day, price, currency="EUR"):
            service.market.repository.upsert_daily_closes([MarketDailyClose(
                instrument_id=instrument.id, listing=f"NAV:{instrument.isin}", day=day,
                quoted_at=datetime.combine(day, datetime.min.time()), price=Decimal(price), currency=currency,
            )])
            db_session.commit()

        nav(first, D1, "100")
        nav(first, D2, "110")
        nav(first, D3, "150")
        nav(second, D1, "100")
        nav(second, D2, "90", "USD")
        assert service.get_position(position.id).estimated_market_value is None
        nav(second, D2, "90")

        result = service.list_positions()
        item = result.positions[0]
        assert item.estimated_market_date == D2
        assert item.estimated_market_value == Decimal("1040.00")
        assert [part.estimated_market_value for part in item.composition] == [Decimal("770.00"), Decimal("270.00")]
        assert result.totals[0].value == Decimal("1000.00")
        assert item.total_pl == Decimal("200.00")

        add_movement(db_session, position, "deposit", D3, amount="100")
        assert service.get_position(position.id).estimated_market_value is None
        add_movement(db_session, position, "hold", D3, current_value="1150")
        D4 = date(2026, 4, 10)
        nav(first, D4, "165")
        nav(second, D3, "80")
        nav(second, D4, "80")
        item = service.get_position(position.id)
        assert item.estimated_market_date == D4
        assert item.estimated_market_value == Decimal("1230.50")
        assert item.bank_value == Decimal("1150.00")

    def test_cached_quote_from_another_listing_is_not_used(self, db_session):
        instrument = make_instrument(
            db_session, "Gold ETC", "IE00B579F325", asset_class="ETF",
            ticker="8PSG", exchange="XETR", quote_currency="EUR",
        )
        position = make_position(db_session, instrument)
        add_movement(db_session, position, "buy", D1, quantity="2", price="100")
        seed_quote(db_session, instrument, "261.93", currency="EUR", symbol="SGLD.L")

        [item] = _service(db_session)[0].list_positions().positions

        assert item.quote_status == "unavailable"
        assert item.value is None


# ─────────────────────────────────────────────────────────────────────────────
# Dashboard endpoint kept on top of the positions
# ─────────────────────────────────────────────────────────────────────────────

class TestDashboardFromPositions:
    def test_gold_case_has_no_double_count(self, db_session):
        """The case that started the refactor: one purchase, no 'amount' to add."""
        instrument = make_instrument(db_session, "Gold ETC", "IE00B579F325", asset_class="ETF")
        position = make_position(db_session, instrument, description="TR: Oro")
        add_movement(db_session, position, "buy", D1, quantity="14", price="312.30", fees="1")
        seed_quote(db_session, instrument, "319.12", "318.00")

        dashboard = MarketQuoteService(db_session, providers=[FakeProvider({})]).get_dashboard()

        [entry] = dashboard.entries
        assert entry.total_contributed == Decimal("4373.20"), "one purchase, counted once"
        assert entry.units == Decimal("14")
        assert entry.current_value == Decimal("4467.68")
        assert entry.valuation_source == "market"
        assert entry.total_pl == Decimal("94.48")
        assert dashboard.total_contributed == Decimal("4373.20")
        assert dashboard.total_market_value == Decimal("4467.68")
        assert dashboard.total_unrealized_pl == Decimal("94.48")

    def test_soft_deleted_position_is_excluded(self, db_session):
        instrument = make_instrument(db_session, "Fund", "LU0996175948")
        keep = make_position(db_session, instrument, name="keep")
        gone = make_position(db_session, instrument, name="gone")
        gone.deleted_at = datetime.utcnow()
        db_session.commit()

        dashboard = MarketQuoteService(db_session, providers=[FakeProvider({})]).get_dashboard()

        assert [entry.investment_id for entry in dashboard.entries] == [keep.id]
