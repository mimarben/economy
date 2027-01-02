"""Position arithmetic: everything a position is worth comes from its movements.

Pure functions, no database: the caller passes the position's log rows
(oldest first or not, deleted rows are skipped) and gets the units held, the
average purchase price, the cash in and out, the realized and unrealized P/L.

Per action, a movement means:

- ``buy``      units in;  amount = units x price + fees (or an explicitly entered amount)
- ``sell``     units out; amount = units x price + fees (or an explicitly entered amount)
- ``deposit``  capital contributed to a managed portfolio (no units)
- ``transfer`` units in/out with no cash (signed quantity); with a price it
               enters the average like a buy
- ``dividend`` / ``interest`` cash in (no units)
- ``fee``      cash out (no units)
- ``hold``     nothing moves: the bank's valuation snapshot (value, units, price)

Average price is the unit-weighted acquisition price, excluding commissions.
Selling reduces the cost basis at the current average without changing that
average for the remaining units. A new purchase is weighted against the units
that are still held.

The total P/L is counted as cash, so it holds even when the units of some
movement are unknown::

    total = value + sells + dividends + interest - buys - deposits - standalone fees
    unrealized = total - realized

which, when every purchase is priced, is the same as valuing the units
still held at the average price when the amounts represent actual cash flows.
Calculated trade totals add fees on both buys and sells; a sale total is
therefore not necessarily net proceeds. ``fees`` lists every commission.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Sequence, Tuple

from models.core.enums import ActionEnum

ZERO = Decimal("0")
CENT = Decimal("0.01")
# A movement total is units x fund NAV, so it keeps three decimals, not cents.
MILLI = Decimal("0.001")

BUY = ActionEnum.BUY.value
SELL = ActionEnum.SELL.value
DEPOSIT = ActionEnum.DEPOSIT.value
WITHDRAW = ActionEnum.WITHDRAW.value
TRANSFER = ActionEnum.TRANSFER.value
DIVIDEND = ActionEnum.DIVIDEND.value
INTEREST = ActionEnum.INTEREST.value
FEE = ActionEnum.FEE.value
HOLD = ActionEnum.HOLD.value
SUPPORTED_ACTIONS = {
    BUY, SELL, DEPOSIT, WITHDRAW, TRANSFER, DIVIDEND, INTEREST, FEE, HOLD
}
CONTRIBUTION_ACTIONS = (BUY, DEPOSIT)


def to_decimal(value) -> Optional[Decimal]:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def action_key(value) -> str:
    """Lower-case action name from an ActionEnum member or a plain string."""
    raw = getattr(value, "value", value)
    return str(raw).lower() if raw is not None else ""


def money(value: Optional[Decimal]) -> Optional[Decimal]:
    return value.quantize(CENT) if value is not None else None


def pl_pct(total_pl: Optional[Decimal], cash_in: Optional[Decimal]) -> Optional[Decimal]:
    """Total P/L relative to the money put in.

    The only definition of the percentage used by positions, groups and
    totals: it is always derived from the same ``total_pl`` that the UI shows
    in euros, so the two figures can never diverge.
    """
    if total_pl is None or cash_in is None or cash_in <= ZERO:
        return None
    return (total_pl / cash_in * 100).quantize(CENT)


@dataclass(frozen=True)
class Movement:
    """One log row, normalized."""

    id: Optional[int] = None
    date: Optional[date] = None
    action: str = ""
    quantity: Optional[Decimal] = None
    price_per_unit: Optional[Decimal] = None
    fees: Optional[Decimal] = None
    amount: Optional[Decimal] = None  # invested_amount column
    current_value: Optional[Decimal] = None
    consolidated_opening: bool = False

    @classmethod
    def from_log(cls, log) -> "Movement":
        return cls(
            id=log.id,
            date=log.date,
            action=action_key(log.action),
            quantity=to_decimal(log.quantity),
            price_per_unit=to_decimal(log.price_per_unit),
            fees=to_decimal(log.fees),
            amount=to_decimal(log.invested_amount),
            current_value=to_decimal(log.current_value),
            consolidated_opening=(getattr(log, "external_ref", None) or "").startswith("portfolio-opening:"),
        )


@dataclass
class MovementLine:
    """A movement plus the position state right after it."""

    movement: Movement
    amount: Optional[Decimal] = None  # resolved trade amount
    units_after: Optional[Decimal] = None
    avg_price_after: Optional[Decimal] = None


@dataclass
class PositionMetrics:
    units: Optional[Decimal] = None  # None: no unit movement ever recorded
    avg_price: Optional[Decimal] = None  # mean purchase price, None when unknown
    cash_in: Decimal = ZERO  # purchases (fees included) and deposits
    cash_out: Decimal = ZERO  # sales and withdrawals
    dividends: Decimal = ZERO
    interest: Decimal = ZERO
    fees: Decimal = ZERO  # every commission: buy, sell, retention, standalone
    standalone_fees: Decimal = ZERO  # fees that moved cash on their own (not inside a buy/sell)
    realized_pl: Decimal = ZERO
    first_movement_date: Optional[date] = None
    last_movement_date: Optional[date] = None
    movement_count: int = 0
    incomplete_count: int = 0  # movements that could not be fully accounted
    # Latest bank valuation snapshot (action 'hold')
    bank_value: Optional[Decimal] = None
    bank_units: Optional[Decimal] = None
    bank_price: Optional[Decimal] = None
    bank_date: Optional[date] = None

    @property
    def net_contributed(self) -> Decimal:
        return self.cash_in - self.cash_out

    def unrealized_pl(self, value: Optional[Decimal]) -> Optional[Decimal]:
        """P/L of everything still held: the total minus what was already
        realized by selling."""
        total = self.total_pl(value)
        return None if total is None else total - self.realized_pl

    def total_pl(self, value: Optional[Decimal]) -> Optional[Decimal]:
        """Everything the position has earned or lost so far.

        Counted as cash, so it holds whether or not the units are known:
        what it is worth plus sale amounts, dividends and interest, minus
        purchase amounts, deposits and standalone fees. A calculated sale
        amount adds its commission, and therefore may differ from actual net
        proceeds.
        """
        if value is None or self.movement_count == 0:
            return None
        return (
            value + self.cash_out + self.dividends + self.interest
            - self.cash_in - self.standalone_fees
        )

    def pl_pct(self, value: Optional[Decimal]) -> Optional[Decimal]:
        """Total P/L relative to the money put in."""
        return pl_pct(self.total_pl(value), self.cash_in)


def movement_amount(
    action: str,
    quantity: Optional[Decimal],
    price_per_unit: Optional[Decimal],
    fees: Optional[Decimal],
    amount: Optional[Decimal],
) -> Optional[Decimal]:
    """Use the given trade amount, otherwise add the commission to units x price."""
    if amount is not None:
        return amount
    if quantity is None or price_per_unit is None:
        return None
    gross = quantity * price_per_unit
    if action in (BUY, SELL):
        return gross + (fees or ZERO)
    return None


def is_calculated_trade_amount(action, quantity, price, fees, amount) -> bool:
    """Recognize calculated totals and the legacy cent-rounded or sale-net ones."""
    calculated = movement_amount(action, quantity, price, fees, None)
    if calculated is None or amount is None:
        return False
    candidates = [calculated]
    if action == SELL:
        candidates.append(quantity * price - (fees or ZERO))
    return any(
        amount in (
            value,
            value.quantize(MILLI, rounding=ROUND_HALF_UP),
            value.quantize(CENT, rounding=ROUND_HALF_UP),
        )
        for value in candidates
    )


def validate_movement(movement: Movement, before: PositionMetrics) -> None:
    """Business rules for saving a movement. Raises ValueError('<CODE>')."""
    action = movement.action
    quantity = to_decimal(movement.quantity)
    if action == BUY:
        if quantity is None or quantity <= ZERO or movement.price_per_unit is None:
            raise ValueError("UNITS_AND_PRICE_REQUIRED")
    elif action == SELL:
        if quantity is None or quantity <= ZERO or movement.price_per_unit is None:
            raise ValueError("UNITS_AND_PRICE_REQUIRED")
        if before.units is not None and before.units < quantity:
            raise ValueError("INSUFFICIENT_UNITS")
    elif action == TRANSFER:
        if quantity is None or quantity == ZERO:
            raise ValueError("UNITS_REQUIRED")
        if quantity < ZERO and before.units is not None and before.units < -quantity:
            raise ValueError("INSUFFICIENT_UNITS")
    elif action in (DEPOSIT, WITHDRAW):
        if movement.amount is None or movement.amount <= ZERO:
            raise ValueError("AMOUNT_REQUIRED")
        if quantity is not None or movement.price_per_unit is not None or movement.fees or movement.current_value is not None:
            raise ValueError("DEPOSIT_AMOUNT_ONLY")
    elif action in (DIVIDEND, INTEREST, FEE):
        if movement_amount(action, quantity, movement.price_per_unit, movement.fees, movement.amount) is None:
            raise ValueError("AMOUNT_REQUIRED")
    elif action == HOLD:
        if movement.current_value is None and quantity is None:
            raise ValueError("BANK_VALUE_REQUIRED")
    else:
        raise ValueError("UNSUPPORTED_ACTION")


def trade_amount(action: str, quantity: Decimal, price: Decimal, fees: Optional[Decimal],
                 given_amount: Optional[Decimal], decimals: Decimal = CENT) -> Decimal:
    """Total of a trade; a calculated one is rounded to ``decimals``."""
    amount = movement_amount(action, quantity, price, fees, given_amount)
    if amount is None:
        raise ValueError("INVALID_TRADE_AMOUNT")
    if given_amount is None:
        amount = amount.quantize(decimals, rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise ValueError("INVALID_TRADE_AMOUNT")
    return amount


def calculate(logs: Sequence) -> Tuple[PositionMetrics, List[MovementLine]]:
    """Add up the movements of one position.

    Returns the metrics and the per-movement running state (chronological).
    Actions outside SUPPORTED_ACTIONS are ignored; rows are skipped when soft
    deleted.
    """
    movements = sorted(
        (
            log if isinstance(log, Movement) else Movement.from_log(log)
            for log in logs
            if getattr(log, "deleted_at", None) is None
        ),
        key=lambda item: (item.date or date.min, item.id or 0),
    )

    metrics = PositionMetrics()
    lines: List[MovementLine] = []
    units: Optional[Decimal] = None
    priced_units = ZERO
    priced_cost = ZERO
    buy_fees = ZERO
    sell_fees = ZERO
    other_fees = ZERO

    for movement in movements:
        action = movement.action
        quantity = movement.quantity
        price = movement.price_per_unit
        fees = movement.fees or ZERO
        amount = movement_amount(action, quantity, price, movement.fees, movement.amount)
        gross = quantity * price if quantity is not None and price is not None else None
        complete = True

        if action == BUY:
            if quantity is None or price is None:
                complete = False
            else:
                units = (units or ZERO) + quantity
                priced_units += quantity
                cost = amount if movement.consolidated_opening and amount is not None else gross
                priced_cost += cost
                if amount is not None:
                    buy_fees += amount - cost
            if amount is not None:
                metrics.cash_in += amount
            else:
                complete = False

        elif action == SELL:
            sold_cost = ZERO
            if quantity is None:
                complete = False
            else:
                units = (units or ZERO) - quantity
                if priced_units > ZERO:
                    priced_sold = min(quantity, priced_units)
                    sold_cost = priced_cost * priced_sold / priced_units
                    priced_cost -= sold_cost
                    priced_units -= priced_sold
                    complete = priced_sold == quantity
                else:
                    complete = False
            if amount is not None:
                metrics.cash_out += amount
                if gross is not None:
                    sell_fees += abs(gross - amount)
                if quantity is not None:
                    metrics.realized_pl += amount - sold_cost
            else:
                complete = False

        elif action == TRANSFER:
            if quantity is None:
                complete = False
            else:
                units = (units or ZERO) + quantity
                if quantity > ZERO and price is not None:
                    priced_units += quantity
                    priced_cost += quantity * price
                elif quantity < ZERO and priced_units > ZERO:
                    priced_transferred = min(-quantity, priced_units)
                    priced_cost -= priced_cost * priced_transferred / priced_units
                    priced_units -= priced_transferred

        elif action == DEPOSIT:
            if amount is None:
                complete = False
            else:
                metrics.cash_in += amount

        elif action == WITHDRAW:
            if amount is None:
                complete = False
            else:
                metrics.cash_out += amount

        elif action == DIVIDEND:
            if amount is None:
                complete = False
            else:
                metrics.dividends += amount
                other_fees += fees

        elif action == INTEREST:
            if amount is None:
                complete = False
            else:
                metrics.interest += amount

        elif action == FEE:
            if amount is None:
                complete = False
            else:
                other_fees += amount

        elif action == HOLD:
            if movement.current_value is not None or quantity is not None:
                metrics.bank_value = movement.current_value
                metrics.bank_units = quantity
                metrics.bank_price = price
                metrics.bank_date = movement.date

        else:
            continue

        metrics.movement_count += 1
        if metrics.movement_count == 1:
            metrics.first_movement_date = movement.date
        metrics.last_movement_date = movement.date
        if not complete:
            metrics.incomplete_count += 1

        lines.append(MovementLine(
            movement=movement,
            amount=amount,
            units_after=units,
            avg_price_after=priced_cost / priced_units if priced_units > ZERO else None,
        ))

    avg_price = priced_cost / priced_units if priced_units > ZERO else None
    metrics.units = units
    metrics.avg_price = avg_price
    metrics.cash_in = money(metrics.cash_in)
    metrics.cash_out = money(metrics.cash_out)
    metrics.dividends = money(metrics.dividends)
    metrics.interest = money(metrics.interest)
    metrics.fees = money(buy_fees + sell_fees + other_fees)
    metrics.standalone_fees = money(other_fees)
    metrics.realized_pl = money(metrics.realized_pl)
    return metrics, lines
