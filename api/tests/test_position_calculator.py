"""Position arithmetic: units, average price and P/L added up from movements."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from services.investments.position_calculator import (
    MILLI,
    Movement,
    PositionMetrics,
    calculate,
    is_calculated_trade_amount,
    movement_amount,
    trade_amount,
    validate_movement,
)

D1 = date(2026, 1, 10)
D2 = date(2026, 2, 10)
D3 = date(2026, 3, 10)
D4 = date(2026, 4, 10)


def test_hold_nav_derives_known_units_and_manual_value():
    from services.investments.investment_log_service import InvestmentLogService

    service = object.__new__(InvestmentLogService)
    values = service._movement_values(
        {
            "date": D2,
            "action": "hold",
            "investment_id": 1,
            "investment_instrument_id": 2,
            "price_per_unit": Decimal("27.152345"),
        },
        SimpleNamespace(currency="EUR"),
        before=PositionMetrics(units=Decimal("189.150046")),
    )

    assert values["quantity"] == Decimal("189.150046")
    assert values["current_value"] == Decimal("5135.87")


def test_interest_is_counted_separately_and_in_position_profit():
    metrics, lines = calculate([
        _log(1, D1, "interest", amount="12.34"),
    ])

    assert metrics.interest == Decimal("12.34")
    assert metrics.dividends == Decimal("0.00")
    assert metrics.units is None
    assert metrics.total_pl(Decimal("0")) == Decimal("12.34")
    assert lines[0].movement.action == "interest"

    validate_movement(
        Movement(date=D1, action="interest", amount=Decimal("12.34")),
        PositionMetrics(),
    )


def _log(
    id,
    when,
    action,
    quantity=None,
    price=None,
    fees=None,
    amount=None,
    current_value=None,
    deleted_at=None,
):
    """A stand-in for an InvestmentLog row."""
    dec = lambda value: Decimal(str(value)) if value is not None else None  # noqa: E731
    return SimpleNamespace(
        id=id,
        date=when,
        action=action,
        quantity=dec(quantity),
        price_per_unit=dec(price),
        fees=dec(fees),
        invested_amount=dec(amount),
        current_value=dec(current_value),
        deleted_at=deleted_at,
        note=None,
    )


class TestUnitsAndAveragePrice:
    def test_no_movements_is_unknown_not_zero(self):
        metrics, lines = calculate([])
        assert metrics.units is None
        assert metrics.avg_price is None
        assert metrics.cash_in == Decimal("0.00")
        assert metrics.total_pl(Decimal("100")) is None
        assert lines == []

    def test_single_buy_calculates_the_amount(self):
        # The real case: 14 units at 312.30 plus 1 EUR commission = 4373.20
        metrics, _ = calculate([_log(1, D1, "buy", quantity="14", price="312.30", fees="1")])

        assert metrics.units == Decimal("14")
        assert metrics.avg_price == Decimal("312.30")
        assert metrics.cash_in == Decimal("4373.20")
        assert metrics.incomplete_count == 0

    def test_amount_charged_by_the_bank_wins_over_units_times_price(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="14", price="312.30", amount="4373.20"),
        ])

        assert metrics.cash_in == Decimal("4373.20")
        # The difference is the commission the bank did not itemize
        assert metrics.fees == Decimal("1.00")
        assert metrics.standalone_fees == Decimal("0.00")

    def test_average_price_is_the_mean_of_the_purchases(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "buy", quantity="10", price="120"),
        ])

        assert metrics.units == Decimal("20")
        assert metrics.avg_price == Decimal("110")
        assert metrics.net_contributed == Decimal("2200.00")

    def test_selling_never_changes_the_average_price(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "buy", quantity="10", price="120"),
            _log(3, D3, "sell", quantity="5", price="150"),
        ])

        assert metrics.units == Decimal("15")
        assert metrics.avg_price == Decimal("110")

    def test_purchase_after_a_sale_uses_the_units_still_held(self):
        metrics, lines = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "sell", quantity="8", price="150"),
            _log(3, D3, "buy", quantity="2", price="200"),
        ])

        assert [line.avg_price_after for line in lines] == [Decimal("100"), Decimal("100"), Decimal("150")]
        assert metrics.units == Decimal("4")
        assert metrics.avg_price == Decimal("150")
        assert metrics.realized_pl == Decimal("400.00")

    def test_movements_are_added_up_in_date_order(self):
        metrics, lines = calculate([
            _log(2, D2, "buy", quantity="10", price="120"),
            _log(1, D1, "buy", quantity="10", price="100"),
        ])

        assert metrics.units == Decimal("20")
        assert [line.units_after for line in lines] == [Decimal("10"), Decimal("20")]

    def test_deleted_rows_are_ignored(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "buy", quantity="50", price="100", deleted_at=D2),
        ])

        assert metrics.units == Decimal("10")

    def test_transfer_moves_units_without_cash(self):
        metrics, _ = calculate([
            _log(1, D1, "transfer", quantity="5", price="100"),
            _log(2, D2, "transfer", quantity="-2"),
        ])

        assert metrics.units == Decimal("3")
        assert metrics.avg_price == Decimal("100")
        assert metrics.cash_in == Decimal("0.00")
        assert metrics.net_contributed == Decimal("0.00")

    def test_unsupported_actions_are_ignored(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "split", quantity="10"),
        ])

        assert metrics.units == Decimal("10")
        assert metrics.movement_count == 1


class TestProfitAndLoss:
    def test_unrealized_pl(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "buy", quantity="10", price="120"),
        ])

        assert metrics.unrealized_pl(Decimal("2500")) == Decimal("300.00")
        assert metrics.total_pl(Decimal("2500")) == Decimal("300.00")
        assert metrics.pl_pct(Decimal("2500")) == Decimal("13.64")

    def test_without_valuation_there_is_no_pl(self):
        metrics, _ = calculate([_log(1, D1, "buy", quantity="10", price="100")])

        assert metrics.total_pl(None) is None
        assert metrics.pl_pct(None) is None

    def test_partial_sale_is_realized_at_the_average_price(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "buy", quantity="10", price="120"),
            _log(3, D3, "sell", quantity="5", price="150"),
        ])

        assert metrics.cash_out == Decimal("750.00")
        assert metrics.realized_pl == Decimal("200.00")  # 750 - 5 x 110
        assert metrics.unrealized_pl(Decimal("1500")) == Decimal("-150.00")
        assert metrics.total_pl(Decimal("1500")) == Decimal("50.00")

    def test_total_equals_cash_identity_with_commissions(self):
        """total = value + sells + dividends - buys - standalone fees."""
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100", fees="2"),
            _log(2, D2, "buy", quantity="10", price="120"),
            _log(3, D3, "sell", quantity="5", price="150", fees="5"),
        ])
        value = Decimal("1500")

        # buys 2202 (2200 + 2 commission), sells 755 (750 + 5 commission)
        cash_identity = value + Decimal("755") + Decimal("0") - Decimal("2202") - Decimal("0")
        assert metrics.total_pl(value) == cash_identity == Decimal("53.00")
        # every commission is listed; none is deducted a second time
        assert metrics.fees == Decimal("7.00")
        assert metrics.standalone_fees == Decimal("0.00")
        assert metrics.unrealized_pl(value) == cash_identity - Decimal("205.00")

    def test_dividends_and_standalone_fees(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "dividend", amount="50"),
            _log(3, D3, "fee", amount="10"),
        ])

        assert metrics.dividends == Decimal("50.00")
        assert metrics.fees == Decimal("10.00")
        assert metrics.total_pl(Decimal("1000")) == Decimal("40.00")
        assert metrics.net_contributed == Decimal("1000.00")

    def test_closed_position_has_only_realized_pl(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "sell", quantity="10", price="120"),
        ])

        assert metrics.units == Decimal("0")
        assert metrics.total_pl(Decimal("0")) == Decimal("200.00")

    def test_bank_snapshot_is_recorded_and_changes_nothing(self):
        metrics, _ = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "hold", current_value="1100", quantity="10", price="110"),
            _log(3, D3, "hold", current_value="1200", quantity="10", price="120"),
        ])

        assert metrics.bank_value == Decimal("1200")  # the latest one
        assert metrics.bank_units == Decimal("10")
        assert metrics.bank_date == D3
        assert metrics.units == Decimal("10")
        assert metrics.cash_in == Decimal("1000.00")
        assert metrics.total_pl(Decimal("1200")) == Decimal("200.00")

    def test_incomplete_movement_is_counted(self):
        """A buy without units still takes money out."""
        metrics, _ = calculate([_log(1, D1, "buy", amount="1000")])

        assert metrics.incomplete_count == 1
        assert metrics.units is None
        assert metrics.cash_in == Decimal("1000.00")


class TestMovementLines:
    def test_running_state_per_movement(self):
        _, lines = calculate([
            _log(1, D1, "buy", quantity="10", price="100"),
            _log(2, D2, "sell", quantity="4", price="150", fees="5"),
        ])

        assert lines[0].amount == Decimal("1000")
        assert lines[0].units_after == Decimal("10")
        assert lines[1].amount == Decimal("605")  # 600 + 5
        assert lines[1].units_after == Decimal("6")
        assert lines[1].avg_price_after == Decimal("100")


class TestMovementAmount:
    def test_buy_and_sell_add_fees(self):
        assert movement_amount("buy", Decimal("2"), Decimal("10"), Decimal("1"), None) == Decimal("21")
        assert movement_amount("sell", Decimal("2"), Decimal("10"), Decimal("1"), None) == Decimal("21")

    def test_historical_net_sale_amount_keeps_its_positive_fee(self):
        metrics, _ = calculate([_log(1, D1, "sell", quantity="2", price="10", fees="1", amount="19")])
        assert metrics.cash_out == Decimal("19")
        assert metrics.fees == Decimal("1")

    def test_given_amount_is_returned_untouched(self):
        assert movement_amount("buy", Decimal("2"), Decimal("10"), None, Decimal("25")) == Decimal("25")

    def test_a_calculated_total_keeps_three_decimals(self):
        assert trade_amount("buy", Decimal("3"), Decimal("0.335"), None, None, MILLI) == Decimal("1.005")
        total = trade_amount("buy", Decimal("36.55114187"), Decimal("36.124"), None, None, MILLI)
        assert total == Decimal("1320.373")

    def test_a_three_decimal_total_is_recognized_as_calculated(self):
        # 3 x 0.335 = 1.005: the new total, the cent rounding and a manual one.
        for stored, expected in (("1.005", True), ("1.01", True), ("1.02", False)):
            calculated = is_calculated_trade_amount(
                "buy", Decimal("3"), Decimal("0.335"), None, Decimal(stored),
            )
            assert calculated is expected, stored

    def test_dividend_and_fee_use_the_amount(self):
        assert movement_amount("dividend", None, None, None, Decimal("50")) == Decimal("50")
        assert movement_amount("dividend", None, None, None, None) is None


class TestValidateMovement:
    def _movement(self, action, **kwargs):
        values = {
            "id": 1, "date": D1, "action": action, "quantity": None,
            "price_per_unit": None, "fees": None, "amount": None, "current_value": None,
        }
        values.update(kwargs)
        return Movement(**values)

    def _holds(self, quantity="10"):
        metrics, _ = calculate([_log(1, D1, "buy", quantity=quantity, price="100")])
        return metrics

    def test_buy_needs_units_and_price(self):
        validate_movement(self._movement("buy", quantity="5", price_per_unit="100"), self._holds())
        with pytest.raises(ValueError, match="UNITS_AND_PRICE_REQUIRED"):
            validate_movement(self._movement("buy", price_per_unit="100"), self._holds())
        with pytest.raises(ValueError, match="UNITS_AND_PRICE_REQUIRED"):
            validate_movement(self._movement("buy", quantity="0", price_per_unit="100"), self._holds())

    def test_cannot_sell_more_units_than_held(self):
        validate_movement(self._movement("sell", quantity="10", price_per_unit="100"), self._holds())
        with pytest.raises(ValueError, match="INSUFFICIENT_UNITS"):
            validate_movement(self._movement("sell", quantity="11", price_per_unit="100"), self._holds())

    def test_dividend_and_fee_need_an_amount(self):
        validate_movement(self._movement("dividend", amount="50"), self._holds())
        with pytest.raises(ValueError, match="AMOUNT_REQUIRED"):
            validate_movement(self._movement("fee"), self._holds())

    def test_transfer_needs_non_zero_units(self):
        validate_movement(self._movement("transfer", quantity="5"), self._holds())
        with pytest.raises(ValueError, match="UNITS_REQUIRED"):
            validate_movement(self._movement("transfer", quantity="0"), self._holds())
        with pytest.raises(ValueError, match="INSUFFICIENT_UNITS"):
            validate_movement(self._movement("transfer", quantity="-11"), self._holds())

    def test_bank_snapshot_needs_a_value_or_units(self):
        validate_movement(self._movement("hold", current_value="1000"), self._holds())
        validate_movement(self._movement("hold", quantity="10"), self._holds())
        with pytest.raises(ValueError, match="BANK_VALUE_REQUIRED"):
            validate_movement(self._movement("hold"), self._holds())

    def test_unknown_action_is_rejected(self):
        with pytest.raises(ValueError, match="UNSUPPORTED_ACTION"):
            validate_movement(self._movement("split", quantity="2"), self._holds())
