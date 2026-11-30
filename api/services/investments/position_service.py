"""Positions: an investment with its movements added up and valued."""
from datetime import date as DateType, datetime
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

from sqlalchemy.orm import Session

from models import Instrument
from models.investments.instrument_model import AssetClassEnum
from repositories.investments.investment_composition_repository import (
    InvestmentCompositionRepository,
)
from repositories.investments.instrument_repository import InstrumentRepository
from repositories.investments.investment_log_repository import InvestmentLogRepository
from repositories.investments.investment_repository import InvestmentRepository
from schemas.investments.market_quote_schema import MarketQuoteOut
from schemas.investments.managed_portfolio_schema import ManagedPortfolioOut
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
    money,
)
from services.logs.logger_service import setup_logger

logger = setup_logger("position_service")

ZERO = Decimal("0")
CENT = Decimal("0.01")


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
        self.composition_repository = InvestmentCompositionRepository(db)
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
        position_instrument_ids = [
            row.instrument_id for row in rows if row.instrument_id is not None
        ]
        composition_rows = self.composition_repository.get_current_rows_for_instruments(
            position_instrument_ids
        )
        compositions: Dict[int, list] = {}
        for composition_row in composition_rows:
            compositions.setdefault(composition_row.instrument_id, []).append(composition_row)

        instrument_ids = set(position_instrument_ids) | {
            composition_row.component_instrument_id for composition_row in composition_rows
        }
        instruments = self.instrument_repository.get_by_ids_with_identifiers(
            list(instrument_ids)
        )

        quotes = {
            instrument_id: self.market.get_quote_for_instrument(instrument, force_refresh=refresh)
            for instrument_id, instrument in instruments.items()
        }
        ledgers = {row.id: calculate(logs_by_investment.get(row.id, [])) for row in rows}
        group_ids = {row.parent_investment_id for row in rows if row.parent_investment_id is not None}
        managed_rows = [
            row for row in rows
            if row.id not in group_ids and row.instrument_id in instruments
            and instruments[row.instrument_id].asset_class == AssetClassEnum.MANAGED_PORTFOLIO
        ]
        tracked = self.managed.build(
            {row.id: _currency_code(row.currency) or "EUR" for row in managed_rows},
            {row.id: ledgers[row.id][1] for row in managed_rows},
            (lambda instrument: self.market.get_quote_for_instrument(instrument, force_refresh=True)
             if instrument.id not in quotes else None) if refresh else None,
        )
        managed_rows = [row for row in managed_rows if row.id not in tracked and ledgers[row.id][0].bank_date is not None]
        series = {
            (component_id, key)
            for row in managed_rows
            for part in compositions.get(row.instrument_id, [])
            if (component_id := part.component_instrument_id) in instruments
            and (key := verified_close_key(instruments[component_id])) is not None
        }
        close_prices: dict[tuple[int, str], dict[DateType, Decimal]] = {}
        if series:
            start = min(
                bank_date for row in managed_rows
                if (bank_date := ledgers[row.id][0].bank_date) is not None
            )
            for close in self.market.repository.get_closes_for_series(series, start, DateType.today()):
                if close.price.is_finite() and close.price > ZERO:
                    close_prices.setdefault((close.instrument_id, close.currency), {})[close.day] = close.price

        positions = [
            self._build(
                row,
                logs_by_investment.get(row.id, []),
                *ledgers[row.id],
                instruments,
                quotes,
                compositions.get(row.instrument_id, []) if row.instrument_id else [],
                close_prices,
                tracked.get(row.id),
            )
            for row in rows
        ]
        if group_ids:
            members: dict[int, list[PositionDetailOut]] = {}
            for position in positions:
                if position.parent_investment_id is not None:
                    members.setdefault(position.parent_investment_id, []).append(position)
            for position in positions:
                if position.investment_id in members:
                    _summarize_group(position, members[position.investment_id])
        return positions

    def _build(
        self,
        row,
        logs: Sequence,
        metrics: PositionMetrics,
        lines: List[MovementLine],
        instruments: Dict[int, Instrument],
        quotes: Dict[int, MarketQuoteOut],
        composition_rows: Sequence,
        close_prices: dict[tuple[int, str], dict[DateType, Decimal]],
        tracked: ManagedPortfolioOut | None,
    ) -> PositionDetailOut:
        currency = _currency_code(row.currency) or "EUR"
        instrument = instruments.get(row.instrument_id) if row.instrument_id else None
        quote = quotes.get(row.instrument_id) if row.instrument_id else None
        value, valuation_source = _valuation(metrics, quote, currency)
        if (row.parent_investment_id is not None and metrics.bank_price is not None
                and metrics.bank_date is not None and metrics.units is not None and metrics.units > ZERO
                and (valuation_source != "market" or quote is None or quote.quoted_at is None
                     or quote.quoted_at.date() < metrics.bank_date)):
            value, valuation_source = _market_value(metrics.units, metrics.bank_price), "bank"
        managed = instrument is not None and instrument.asset_class == AssetClassEnum.MANAGED_PORTFOLIO
        bank_outdated = managed and metrics.bank_date is not None and any(
            line.amount is not None and line.movement.date is not None
            and line.movement.date > metrics.bank_date
            for line in lines
        )
        performance_value = (
            None if managed and (metrics.cash_in <= ZERO or (valuation_source == "bank" and bank_outdated))
            else value
        )
        estimate_date, estimate_values = (
            _estimate_market(composition_rows, close_prices, currency, metrics.bank_date, metrics.bank_value)
            if managed and tracked is None and not bank_outdated
            and metrics.bank_date is not None and metrics.bank_value is not None else (None, {})
        )

        parts: List[CompositionPart] = []
        for composition_row in composition_rows:
            component_quote = quotes.get(composition_row.component_instrument_id)
            parts.append(CompositionPart(
                instrument_id=composition_row.component_instrument_id,
                name=composition_row.name,
                isin=composition_row.isin,
                asset_class=_enum_value(composition_row.asset_class),
                currency=_currency_code(composition_row.currency),
                weight=composition_row.weight,
                note=composition_row.note,
                estimated_value=money(metrics.bank_value * composition_row.weight / 100)
                if managed and tracked is None and metrics.bank_value is not None else None,
                estimated_market_value=money(estimate_values.get(composition_row.component_instrument_id)),
                last_price=component_quote.last_price if component_quote else None,
                quote_currency=component_quote.currency if component_quote else None,
                quoted_at=component_quote.quoted_at if component_quote else None,
                quote_status=component_quote.status if component_quote else STATUS_UNAVAILABLE,
            ))

        buys = [line for line in lines if line.movement.action == BUY]
        contributions = [
            line for line in lines if line.movement.action in CONTRIBUTION_ACTIONS and line.amount is not None
        ]
        units = metrics.units
        if tracked is not None and tracked.value is not None:
            value, valuation_source = tracked.value, "market"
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
            position_status="CLOSED" if units is not None and units <= 0 else "ACTIVE",
            instrument_id=instrument.id if instrument else None,
            instrument_name=instrument.name if instrument else None,
            isin=instrument.isin if instrument else None,
            ticker=instrument.ticker if instrument else None,
            exchange=instrument.exchange if instrument else None,
            asset_class=_enum_value(instrument.asset_class) if instrument else None,
            units=units,
            avg_price=metrics.avg_price,
            cash_in=metrics.cash_in,
            cash_out=metrics.cash_out,
            net_contributed=metrics.net_contributed,
            dividends=metrics.dividends,
            fees=metrics.fees,
            realized_pl=tracked.realized_gain if tracked is not None else metrics.realized_pl,
            movement_count=metrics.movement_count,
            buy_count=len(buys),
            contribution_count=len(contributions),
            first_movement_date=metrics.first_movement_date,
            last_movement_date=metrics.last_movement_date,
            last_buy_date=buys[-1].movement.date if buys else None,
            last_contribution_date=contributions[-1].movement.date if contributions else None,
            incomplete_count=metrics.incomplete_count,
            value=value,
            valuation_source=valuation_source,
            unrealized_pl=money(tracked.gain - tracked.realized_gain) if tracked is not None and tracked.gain is not None
            else metrics.unrealized_pl(performance_value) if tracked is None else None,
            total_pl=tracked.gain if tracked is not None else metrics.total_pl(performance_value),
            pl_pct=metrics.pl_pct(performance_value) if tracked is None else None,
            bank_value=metrics.bank_value,
            bank_units=metrics.bank_units,
            bank_price=metrics.bank_price,
            bank_date=metrics.bank_date,
            estimated_market_date=estimate_date,
            estimated_market_value=money(sum(estimate_values.values(), ZERO)) if estimate_date else None,
            last_price=quote.last_price if quote else None,
            quote_currency=quote.currency if quote else None,
            quote_symbol=quote.symbol if quote else None,
            previous_close=quote.previous_close if quote else None,
            change_abs=quote.change_abs if quote else None,
            change_pct=quote.change_pct if quote else None,
            quote_source=quote.source if quote else None,
            fetched_at=quote.fetched_at if quote else None,
            quoted_at=quote.quoted_at if quote else None,
            price_type=quote.price_type if quote else None,
            quote_status=_quote_status(quote, currency),
            has_composition=bool(parts) or tracked is not None,
            composition=parts,
            managed_portfolio=tracked,
            movements=[
                MovementOut(
                    id=line.movement.id,
                    date=line.movement.date,
                    action=line.movement.action,
                    quantity=line.movement.quantity,
                    price_per_unit=line.movement.price_per_unit,
                    fees=line.movement.fees,
                    currency=_currency_code(log.currency),
                    amount=line.amount,
                    current_value=line.movement.current_value,
                    note=getattr(log, "note", None),
                    origin=_enum_value(getattr(log, "origin", None)),
                    units_after=line.units_after,
                    avg_price_after=line.avg_price_after,
                )
                for line, log in zip(lines, _ordered_logs(logs))
            ],
        )


def _estimate_market(
    composition_rows: Sequence,
    close_prices: dict[tuple[int, str], dict[DateType, Decimal]],
    currency: str,
    bank_date: DateType,
    bank_value: Decimal,
) -> tuple[Optional[DateType], dict[int, Decimal]]:
    if (
        sum((part.weight for part in composition_rows), ZERO) != 100
        or any(part.valid_from > bank_date for part in composition_rows)
    ):
        return None, {}
    series = {
        part.component_instrument_id: close_prices.get((part.component_instrument_id, currency), {})
        for part in composition_rows
    }
    if any(bank_date not in prices for prices in series.values()):
        return None, {}

    common_days = set.intersection(*(set(prices) for prices in series.values()))
    day = max(common_days)
    if day <= bank_date:
        return None, {}

    return day, {
        part.component_instrument_id: (
            bank_value * part.weight / 100
            * series[part.component_instrument_id][day] / series[part.component_instrument_id][bank_date]
        )
        for part in composition_rows
    }


def _ordered_logs(logs: Sequence) -> Sequence:
    """The logs the calculator turned into lines, in the same order."""
    ordered = sorted(
        (log for log in logs if getattr(log, "deleted_at", None) is None),
        key=lambda log: (log.date or DateType.min, log.id or 0),
    )
    return [
        log for log in ordered
        if _enum_value(log.action) in SUPPORTED_ACTIONS
    ]


def _quote_status(quote: Optional[MarketQuoteOut], currency: str) -> str:
    if quote is None or quote.last_price is None or quote.status == STATUS_UNAVAILABLE:
        return STATUS_UNAVAILABLE
    if quote.currency != currency:
        return STATUS_CURRENCY_MISMATCH
    return quote.status


def _valuation(
    metrics: PositionMetrics, quote: Optional[MarketQuoteOut], currency: str
):
    """Value of the position and where it comes from.

    Market (units x price) whenever a usable quote exists in the position's
    currency; otherwise the latest valuation recorded from the bank.
    """
    units = metrics.units
    if units is not None and units == 0:
        return ZERO, "market"
    if (
        units is not None
        and units > 0
        and quote is not None
        and quote.last_price is not None
        and quote.status != STATUS_UNAVAILABLE
        and quote.currency == currency
    ):
        return _market_value(units, quote.last_price), "market"
    if metrics.bank_value is not None:
        return metrics.bank_value, "bank"
    return None, "none"


def _summarize_group(parent: PositionDetailOut, members: list[PositionDetailOut]) -> None:
    parent.has_members = True
    parent.has_composition = False
    parent.composition = []
    for field in ("cash_in", "cash_out", "net_contributed", "dividends", "fees", "realized_pl"):
        setattr(parent, field, sum((getattr(child, field) for child in members), ZERO))
    for field in ("value", "total_pl", "unrealized_pl"):
        values = [getattr(child, field) for child in members]
        setattr(parent, field, sum(values, ZERO) if all(value is not None for value in values) else None)
    if parent.value is None:
        parent.valuation_source = "none"
    else:
        parent.valuation_source = "bank" if any(child.valuation_source == "bank" for child in members) else "market"
    parent.pl_pct = money(parent.total_pl * 100 / parent.cash_in) if parent.total_pl is not None and parent.cash_in > ZERO else None
    parent.position_status = "CLOSED" if all(child.position_status == "CLOSED" for child in members) else "ACTIVE"


def _totals(positions: Sequence[PositionOut]) -> List[PositionTotals]:
    """Totals per currency. ``value`` and ``total_pl`` stay None when nothing
    is valued, so a missing quote never reads as a zero."""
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
            total.fees += position.fees
            total.realized_pl += position.realized_pl
            if position.value is not None:
                total.value = (total.value or ZERO) + position.value
                if position.valuation_source == "market":
                    total.market_value = (total.market_value or ZERO) + position.value
                if position.valuation_source == "bank":
                    total.bank_value = (total.bank_value or ZERO) + position.value
            elif position.units is None or position.units != 0:
                total.unvalued += 1
            if position.unrealized_pl is not None:
                total.unrealized_pl = (total.unrealized_pl or ZERO) + position.unrealized_pl
            if position.total_pl is not None:
                total.total_pl = (total.total_pl or ZERO) + position.total_pl
        total.net_contributed = total.cash_in - total.cash_out
        if total.total_pl is not None and total.cash_in > ZERO:
            total.pl_pct = (total.total_pl / total.cash_in * 100).quantize(CENT)
        totals.append(total)
    return totals


def _enum_value(value) -> Optional[str]:
    if value is None:
        return None
    return str(getattr(value, "value", value))
