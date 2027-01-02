"""Positions: an investment with its instruments and movements added up and valued."""
from datetime import date as DateType, datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

from sqlalchemy.orm import Session

from models import Instrument
from models.investments.instrument_model import AssetClassEnum
from repositories.investments.investment_instrument_repository import (
    InvestmentInstrumentRepository,
)
from repositories.investments.instrument_repository import InstrumentRepository
from repositories.investments.investment_log_repository import InvestmentLogRepository
from repositories.investments.investment_repository import InvestmentRepository
from schemas.investments.market_quote_schema import MarketQuoteOut
from schemas.investments.position_schema import (
    CompositionPart,
    MovementOut,
    PositionDetailOut,
    PositionListOut,
    PositionOut,
    PositionTotals,
)
from services.investments.market_quote_service import (
    STATUS_CURRENCY_MISMATCH,
    STATUS_UNAVAILABLE,
    MarketQuoteService,
    _change_abs,
    _change_pct,
    _currency_code,
    _market_value,
    verified_close_key,
)
from services.investments.market_provider import MarketDataProvider
from services.investments.managed_portfolio_service import ManagedPortfolioService
from services.investments.position_calculator import (
    BUY,
    CONTRIBUTION_ACTIONS,
    MovementLine,
    SUPPORTED_ACTIONS,
    PositionMetrics,
    calculate,
    pl_pct,
)
from services.logs.logger_service import setup_logger

logger = setup_logger("position_service")

ZERO = Decimal("0")
CENT = Decimal("0.01")

# Where a position's value comes from. ``market`` is a quote, ``bank`` the
# latest snapshot recorded from a statement, ``cost`` the acquisition cost when
# neither exists (shown as an estimate, never as a market price).
VALUATION_MARKET = "market"
VALUATION_BANK = "bank"
VALUATION_COST = "cost"
VALUATION_NONE = "none"


class PositionService:
    """Builds the positions of the portfolio from their movements.

    Opening the page never calls an external API: quotes come from the
    cache. Only ``refresh=True`` (the user pressing "update") fetches them.
    """

    def __init__(
        self, db: Session, providers: Optional[Sequence[MarketDataProvider]] = None
    ):
        self.db = db
        self.investment_repository = InvestmentRepository(db)
        self.log_repository = InvestmentLogRepository(db)
        self.instrument_repository = InstrumentRepository(db)
        self.instrument_leg_repo = InvestmentInstrumentRepository(db)
        self.market = MarketQuoteService(db, providers=providers)
        self.managed = ManagedPortfolioService(db)

    def list_positions(
        self, user_id: Optional[int] = None, refresh: bool = False
    ) -> PositionListOut:
        rows = self.investment_repository.get_positions_for_user(user_id)
        positions = self._build_all(rows, refresh=refresh)
        return PositionListOut(
            positions=positions,
            totals=_totals(positions),
            generated_at=datetime.utcnow(),
        )

    def get_position(
        self,
        investment_id: int,
        user_id: Optional[int] = None,
        refresh: bool = False,
    ) -> PositionDetailOut:
        rows = self.investment_repository.get_positions_for_user(user_id)
        position = next((row for row in rows if row.id == investment_id), None)
        if position is None:
            raise ValueError("INVESTMENT_NOT_FOUND")
        members = [row for row in rows if row.parent_investment_id == investment_id]
        return self._build_all([position, *members], refresh=refresh)[0]

    # ======================
    # INTERNALS
    # ======================

    def _build_all(self, rows: Sequence, refresh: bool) -> List[PositionDetailOut]:
        if not rows:
            return []
        logs_by_investment = self.log_repository.get_logs_for_investments(
            [row.id for row in rows]
        )

        # Read instruments (legs) for all positions
        position_ids = [row.id for row in rows]
        legs_by_investment = self.instrument_leg_repo.get_by_investments(position_ids)
        all_legs = [leg for legs in legs_by_investment.values() for leg in legs]

        # Collect instrument ids from legs
        instrument_ids = {
            leg.instrument_id for leg in all_legs if leg.instrument_id is not None
        }
        instruments = self.instrument_repository.get_by_ids_with_identifiers(
            list(instrument_ids)
        )

        quotes = self.market.get_quotes_for_instruments(list(instruments.values()), refresh=refresh)
        ledgers = {
            row.id: _aggregate_ledgers(logs_by_investment.get(row.id, []))
            for row in rows
        }
        leg_ledgers = {
            leg.id: calculate([
                log for log in logs_by_investment.get(leg.investment_id, [])
                if log.investment_instrument_id == leg.id
            ])[0]
            for leg in all_legs
        }
        movement_lines = {
            row.id: _movement_lines_by_id(logs_by_investment.get(row.id, []))
            for row in rows
        }

        group_ids = {
            row.parent_investment_id
            for row in rows
            if row.parent_investment_id is not None
        }

        positions = [
            self._build(
                row,
                logs_by_investment.get(row.id, []),
                *ledgers[row.id],
                instruments,
                quotes,
                legs_by_investment.get(row.id, []),
                leg_ledgers,
                movement_lines[row.id],
            )
            for row in rows
        ]

        if group_ids:
            members: dict[int, list[PositionDetailOut]] = {}
            for pos in positions:
                if pos.parent_investment_id is not None:
                    members.setdefault(pos.parent_investment_id, []).append(pos)
            for pos in positions:
                if pos.investment_id in members:
                    _summarize_group(pos, members[pos.investment_id])
        return positions

    def _build(
        self,
        row,
        logs: Sequence,
        metrics: PositionMetrics,
        lines: List[MovementLine],
        instruments: Dict[int, Instrument],
        quotes: Dict[int, MarketQuoteOut],
        legs: Sequence,
        leg_ledgers: Dict[int, PositionMetrics],
        movement_lines: Dict[int, MovementLine],
    ) -> PositionDetailOut:
        currency = _currency_code(row.currency) or "EUR"

        # Composition parts come from the instrument legs (funds of a portfolio).
        parts: List[CompositionPart] = []
        leg_rows = [
            _value_leg(leg, leg_ledgers.get(leg.id), quotes, currency)
            for leg in legs
        ]
        total_cost = sum((row.cost for row in leg_rows), ZERO)

        for leg, leg_row in zip(legs, leg_rows):
            instrument = instruments.get(leg.instrument_id) if leg.instrument_id else None
            quote = quotes.get(leg.instrument_id) if leg.instrument_id else None
            pct = (leg_row.cost * 100 / total_cost).quantize(CENT) if total_cost > ZERO else ZERO
            market_value = leg_row.market_value
            gain_abs = (
                (market_value - leg_row.cost).quantize(CENT)
                if market_value is not None
                else None
            )
            gain_pct = (
                (gain_abs * 100 / leg_row.cost).quantize(CENT)
                if gain_abs is not None and leg_row.cost > ZERO
                else None
            )

            parts.append(CompositionPart(
                instrument_id=leg.instrument_id or 0,
                name=instrument.name if instrument else (leg.isin or leg.ticker or "—"),
                isin=instrument.isin if instrument and instrument.isin else leg.isin,
                asset_class=str(instrument.asset_class.value) if instrument and instrument.asset_class else None,
                currency=currency,
                weight=pct,
                note=instrument.ticker if instrument and instrument.ticker else leg.ticker,
                units=leg_row.units,
                avg_price=leg_row.avg_price,
                estimated_value=leg_row.cost,
                estimated_market_value=market_value,
                gain_abs=gain_abs,
                gain_pct=gain_pct,
                last_price=quote.last_price if quote else None,
                quote_currency=quote.currency if quote else None,
                quoted_at=quote.quoted_at if quote else None,
                quote_status=_quote_status(quote, currency),
            ))

        value, valuation_source = _resolve_valuation(leg_rows, metrics.bank_value)
        known_leg_units = [row.units for row in leg_rows if row.units is not None]
        if len(legs) > 1:
            position_units = None
            position_avg_price = None
            is_closed = bool(known_leg_units) and all(units <= ZERO for units in known_leg_units)
        elif legs and known_leg_units:
            position_units = known_leg_units[0]
            position_avg_price = leg_rows[0].avg_price
            is_closed = position_units <= ZERO
        else:
            position_units = metrics.units
            position_avg_price = metrics.avg_price
            is_closed = metrics.units is not None and metrics.units <= ZERO

        position_quote = (
            quotes.get(legs[0].instrument_id)
            if len(legs) == 1 and legs[0].instrument_id
            else None
        )
        position_instrument = (
            instruments.get(legs[0].instrument_id)
            if len(legs) == 1 and legs[0].instrument_id
            else None
        )
        position_quote_status = _quote_status(position_quote, currency)

        return PositionDetailOut(
            investment_id=row.id,
            name=row.description,
            open_date=row.date,
            account_id=row.account_id,
            account_name=row.account_name,
            category_id=row.category_id,
            category_name=row.category_name,
            parent_investment_id=row.parent_investment_id,
            currency=currency,
            position_status="CLOSED" if is_closed else "ACTIVE",
            instrument_id=legs[0].instrument_id if len(legs) == 1 else None,
            instrument_name=parts[0].name if len(parts) == 1 else None,
            isin=(
                position_instrument.isin
                if position_instrument and position_instrument.isin
                else legs[0].isin if len(legs) == 1 else None
            ),
            ticker=(
                position_instrument.ticker
                if position_instrument and position_instrument.ticker
                else legs[0].ticker if len(legs) == 1 else None
            ),
            exchange=(
                position_instrument.exchange
                if position_instrument and position_instrument.exchange
                else _enum_value(legs[0].market) if len(legs) == 1 and legs[0].market else None
            ),
            asset_class=(
                str(position_instrument.asset_class.value)
                if position_instrument and position_instrument.asset_class
                else None
            ),
            units=position_units,
            avg_price=position_avg_price,
            cash_in=metrics.cash_in,
            cash_out=metrics.cash_out,
            net_contributed=metrics.net_contributed,
            dividends=metrics.dividends,
            interest=metrics.interest,
            fees=metrics.fees,
            realized_pl=metrics.realized_pl,
            movement_count=metrics.movement_count,
            buy_count=sum(1 for l in lines if l.movement.action == BUY),
            contribution_count=sum(
                1 for l in lines if l.movement.action in CONTRIBUTION_ACTIONS and l.amount is not None
            ),
            first_movement_date=metrics.first_movement_date,
            last_movement_date=metrics.last_movement_date,
            value=value,
            valuation_source=valuation_source,
            market_value=value if valuation_source == VALUATION_MARKET else None,
            cost_value=value if valuation_source == VALUATION_COST else None,
            unrealized_pl=metrics.unrealized_pl(value),
            total_pl=metrics.total_pl(value),
            pl_pct=metrics.pl_pct(value),
            bank_value=metrics.bank_value,
            bank_units=metrics.bank_units,
            bank_price=metrics.bank_price,
            bank_date=metrics.bank_date,
            incomplete_count=metrics.incomplete_count,
            has_composition=len(parts) > 0,
            composition=parts,
            last_price=position_quote.last_price if position_quote else None,
            quote_currency=position_quote.currency if position_quote else None,
            quote_symbol=position_quote.symbol if position_quote else None,
            previous_close=position_quote.previous_close if position_quote else None,
            change_abs=position_quote.change_abs if position_quote else None,
            change_pct=position_quote.change_pct if position_quote else None,
            quote_source=position_quote.source if position_quote else None,
            fetched_at=position_quote.fetched_at if position_quote else None,
            quoted_at=position_quote.quoted_at if position_quote else None,
            price_type=position_quote.price_type if position_quote else None,
            quote_status=position_quote_status,
            movements=[
                MovementOut(
                    id=l.movement.id,
                    date=l.movement.date,
                    action=l.movement.action,
                    quantity=l.movement.quantity,
                    price_per_unit=l.movement.price_per_unit,
                    fees=l.movement.fees,
                    currency=_currency_code(log.currency),
                    amount=l.amount,
                    current_value=l.movement.current_value,
                    note=getattr(log, "note", None),
                    origin=_enum_value(getattr(log, "origin", None)),
                    investment_instrument_id=log.investment_instrument_id,
                    units_after=movement_lines[log.id].units_after,
                    avg_price_after=movement_lines[log.id].avg_price_after,
                )
                for log in _ordered_logs(logs)
                if (l := movement_lines.get(log.id)) is not None
            ],
        )


def _ordered_logs(logs: Sequence) -> Sequence:
    ordered = sorted(
        (log for log in logs if getattr(log, "deleted_at", None) is None),
        key=lambda log: (log.date or DateType.min, log.id or 0),
    )
    return [
        log for log in ordered
        if _enum_value(log.action) in SUPPORTED_ACTIONS
    ]


def _movement_lines_by_id(logs: Sequence) -> Dict[int, MovementLine]:
    groups: dict[Optional[int], list] = {}
    for log in logs:
        if getattr(log, "deleted_at", None) is not None:
            continue
        groups.setdefault(log.investment_instrument_id, []).append(log)
    result: Dict[int, MovementLine] = {}
    for group in groups.values():
        _, lines = calculate(group)
        result.update(
            (line.movement.id, line)
            for line in lines
            if line.movement.id is not None
        )
    return result


def _aggregate_ledgers(logs: Sequence) -> tuple[PositionMetrics, List[MovementLine]]:
    groups: dict[Optional[int], list] = {}
    for log in logs:
        if getattr(log, "deleted_at", None) is None:
            groups.setdefault(log.investment_instrument_id, []).append(log)
    if len(groups) <= 1:
        return calculate(logs)

    metrics = PositionMetrics()
    unit_ledgers: list[PositionMetrics] = []
    lines: List[MovementLine] = []
    for group in groups.values():
        ledger, group_lines = calculate(group)
        lines.extend(group_lines)
        metrics.cash_in += ledger.cash_in
        metrics.cash_out += ledger.cash_out
        metrics.dividends += ledger.dividends
        metrics.interest += ledger.interest
        metrics.fees += ledger.fees
        metrics.standalone_fees += ledger.standalone_fees
        metrics.realized_pl += ledger.realized_pl
        metrics.movement_count += ledger.movement_count
        metrics.incomplete_count += ledger.incomplete_count
        if ledger.first_movement_date is not None:
            metrics.first_movement_date = min(
                metrics.first_movement_date or ledger.first_movement_date,
                ledger.first_movement_date,
            )
        if ledger.last_movement_date is not None:
            metrics.last_movement_date = max(
                metrics.last_movement_date or ledger.last_movement_date,
                ledger.last_movement_date,
            )
        if ledger.units is not None:
            unit_ledgers.append(ledger)

    if len(unit_ledgers) == 1:
        metrics.units = unit_ledgers[0].units
        metrics.avg_price = unit_ledgers[0].avg_price

    latest_hold = max(
        (
            log for log in logs
            if getattr(log, "deleted_at", None) is None
            and _enum_value(log.action) == "hold"
        ),
        key=lambda log: (log.date or DateType.min, log.id or 0),
        default=None,
    )
    if latest_hold is not None:
        metrics.bank_value = latest_hold.current_value
        metrics.bank_units = latest_hold.quantity
        metrics.bank_price = latest_hold.price_per_unit
        metrics.bank_date = latest_hold.date

    return metrics, lines


@dataclass(frozen=True)
class _LegValuation:
    """One instrument of the position: units, acquisition cost and market value."""

    units: Optional[Decimal]
    avg_price: Optional[Decimal]
    cost: Decimal
    market_value: Optional[Decimal]


def _value_leg(leg, ledger, quotes: Dict[int, MarketQuoteOut], currency: str) -> _LegValuation:
    units = (
        ledger.units if ledger and ledger.units is not None
        else Decimal(str(leg.units)) if leg.units is not None
        else None
    )
    avg_price = (
        ledger.avg_price if ledger and ledger.avg_price is not None
        else Decimal(str(leg.price_per_unit)) if leg.price_per_unit is not None
        else None
    )
    cost = units * avg_price if units is not None and avg_price is not None else ZERO
    quote = quotes.get(leg.instrument_id) if leg.instrument_id else None
    market_value = (
        _market_value(units, quote.last_price)
        if quote
        and quote.last_price is not None
        and _quote_status(quote, currency) not in (STATUS_UNAVAILABLE, STATUS_CURRENCY_MISMATCH)
        else None
    )
    return _LegValuation(units=units, avg_price=avg_price, cost=cost, market_value=market_value)


def _resolve_valuation(
    leg_rows: Sequence[_LegValuation], bank_value: Optional[Decimal]
) -> tuple[Optional[Decimal], str]:
    """The position's value and where it comes from.

    A single-leg position may prefer the bank's snapshot; with several legs the
    value is only the sum when every leg has a quote (a partial sum would
    understate the position). Otherwise the bank snapshot wins, then the
    acquisition cost as an explicit estimate, and with neither the position
    stays unvalued.
    """
    if len(leg_rows) == 1 and bank_value is not None:
        return bank_value, VALUATION_BANK
    if leg_rows and all(row.market_value is not None for row in leg_rows):
        return sum((row.market_value for row in leg_rows), ZERO), VALUATION_MARKET
    if bank_value is not None:
        return bank_value, VALUATION_BANK
    total_cost = sum((row.cost for row in leg_rows), ZERO)
    if total_cost > ZERO:
        return total_cost, VALUATION_COST
    return None, VALUATION_NONE


def _quote_status(quote: Optional[MarketQuoteOut], currency: str) -> str:
    if quote is None or quote.last_price is None or quote.status == STATUS_UNAVAILABLE:
        return STATUS_UNAVAILABLE
    if quote.currency != currency:
        return STATUS_CURRENCY_MISMATCH
    return quote.status


def _sum_present(rows: Sequence, field: str) -> Optional[Decimal]:
    """Sum the values a collection actually has; None when none of them does."""
    values = [getattr(row, field) for row in rows if getattr(row, field) is not None]
    return sum(values, ZERO) if values else None


def _summarize_group(parent: PositionDetailOut, members: list[PositionDetailOut]) -> None:
    """Turn the parent of a fund portfolio into the sum of its funds.

    The parent has no movements of its own, so every figure is aggregated from
    the members. Market and bank valuations stay separate so the totals can
    still split them, and the P/L percentage is derived from the same
    ``total_pl`` shown in euros.
    """
    parent.has_members = True
    parent.has_composition = False
    parent.composition = []
    for field in (
        "cash_in", "cash_out", "net_contributed", "dividends", "interest",
        "fees", "realized_pl",
    ):
        setattr(parent, field, getattr(parent, field) + sum((getattr(child, field) for child in members), ZERO))
    for field in ("value", "unrealized_pl", "total_pl"):
        values = [getattr(child, field) for child in members]
        setattr(
            parent,
            field,
            sum(values, ZERO) if values and all(value is not None for value in values) else None,
        )

    if parent.value is None:
        parent.market_value = None
        parent.cost_value = None
        parent.valuation_source = VALUATION_NONE
    else:
        parent.market_value = _sum_present(members, "market_value")
        parent.cost_value = _sum_present(members, "cost_value")
        if parent.market_value == parent.value:
            parent.valuation_source = VALUATION_MARKET
        elif parent.cost_value == parent.value:
            parent.valuation_source = VALUATION_COST
        else:
            parent.valuation_source = VALUATION_BANK

    parent.bank_value = sum(
        (child.bank_value for child in members if child.bank_value is not None), ZERO
    ) or None
    parent.pl_pct = pl_pct(parent.total_pl, parent.cash_in)
    parent.position_status = "CLOSED" if all(child.position_status == "CLOSED" for child in members) else "ACTIVE"


def _totals(positions: Sequence[PositionOut]) -> List[PositionTotals]:
    grouped: Dict[str, List[PositionOut]] = {}
    for position in positions:
        if position.parent_investment_id is not None:
            continue
        grouped.setdefault(position.currency or "EUR", []).append(position)

    totals: List[PositionTotals] = []
    for currency, items in grouped.items():
        total = PositionTotals(currency=currency, positions=len(items))
        for position in items:
            total.cash_in += position.cash_in
            total.cash_out += position.cash_out
            total.dividends += position.dividends
            total.interest += position.interest
            total.fees += position.fees
            total.realized_pl += position.realized_pl
            if position.value is not None:
                total.value = (total.value or ZERO) + position.value
                if position.market_value is not None:
                    total.market_value = (total.market_value or ZERO) + position.market_value
                if position.cost_value is not None:
                    total.cost_value = (total.cost_value or ZERO) + position.cost_value
                bank_part = position.value - (position.market_value or ZERO) - (position.cost_value or ZERO)
                if bank_part > ZERO:
                    total.bank_value = (total.bank_value or ZERO) + bank_part
            elif position.units is None or position.units != 0:
                total.unvalued += 1
            if position.unrealized_pl is not None:
                total.unrealized_pl = (total.unrealized_pl or ZERO) + position.unrealized_pl
            if position.total_pl is not None:
                total.total_pl = (total.total_pl or ZERO) + position.total_pl
        total.net_contributed = total.cash_in - total.cash_out
        total.pl_pct = pl_pct(total.total_pl, total.cash_in)
        totals.append(total)
    return totals


def _enum_value(value) -> Optional[str]:
    if value is None:
        return None
    return str(getattr(value, "value", value))