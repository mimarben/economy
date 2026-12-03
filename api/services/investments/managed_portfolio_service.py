from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from db.database import atomic
from models import Instrument, Investment, ManagedPortfolioFundEntry, ManagedPortfolioOpening
from models.investments.instrument_model import AssetClassEnum
from repositories.investments.instrument_repository import InstrumentRepository
from repositories.investments.investment_repository import InvestmentRepository
from repositories.investments.managed_portfolio_repository import ManagedPortfolioRepository
from repositories.investments.market_quote_repository import MarketQuoteRepository
from schemas.investments.managed_portfolio_schema import (
    FundTradeCreate, FundTradeOut, ManagedPortfolioOut, PortfolioOpeningCreate, TrackedFund,
)
from services.investments.market_quote_service import _currency_code, verified_close_key
from services.investments.position_calculator import (
    BUY, DEPOSIT, DIVIDEND, FEE, SELL, WITHDRAW, ZERO, Movement, MovementLine, PositionMetrics,
    calculate, is_calculated_trade_amount, money, trade_amount,
)

OPENING = "opening"


class ManagedPortfolioService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = ManagedPortfolioRepository(db)
        self.instruments = InstrumentRepository(db)
        self.prices = MarketQuoteRepository(db)

    def _lock(self, investment_id: int, user_id: int | None) -> Investment:
        investment = self.repository.lock_investment(investment_id, user_id)
        if investment is None:
            raise ValueError("INVESTMENT_NOT_FOUND")
        if (investment.instrument is None or investment.instrument.deleted_at is not None
                or investment.instrument.asset_class != AssetClassEnum.MANAGED_PORTFOLIO):
            raise ValueError("DEPOSIT_MANAGED_ONLY")
        if InvestmentRepository(self.db).has_group_members(investment_id):
            raise ValueError("PORTFOLIO_RECORD_TRADE_BY_FUND")
        return investment

    @staticmethod
    def _validate_fund(fund: Instrument | None, investment: Investment) -> Instrument:
        if fund is None or fund.asset_class != AssetClassEnum.FUND:
            raise ValueError("PORTFOLIO_FUND_NOT_FOUND")
        if _currency_code(fund.quote_currency or fund.currency) != _currency_code(investment.currency):
            raise ValueError("PORTFOLIO_FUND_CURRENCY")
        return fund

    def create_opening(self, investment_id: int, data: PortfolioOpeningCreate, user_id: int | None) -> None:
        with atomic(self.db):
            investment = self._lock(investment_id, user_id)
            if self.repository.get_openings([investment_id]):
                raise ValueError("PORTFOLIO_OPENING_EXISTS")
            if not data.nav_date <= data.date <= date.today():
                raise ValueError("PORTFOLIO_INVALID_DATE")
            isins = [row.isin for row in data.funds]
            if len(set(isins)) != len(isins):
                raise ValueError("PORTFOLIO_DUPLICATE_ISIN")
            funds = self.instruments.get_by_isins(isins)
            self.repository.add_opening(
                ManagedPortfolioOpening(investment_id=investment_id, date=data.date, nav_date=data.nav_date, cash=data.cash),
                [ManagedPortfolioFundEntry(
                    investment_id=investment_id, instrument_id=self._validate_fund(funds.get(row.isin), investment).id,
                    date=data.date, action=OPENING, quantity=row.quantity, price_per_unit=row.nav,
                    reported_cost=row.reported_cost,
                ) for row in data.funds],
            )

    def set_opening_cash(self, investment_id: int, cash: Decimal, user_id: int | None) -> None:
        with atomic(self.db):
            self._lock(investment_id, user_id)
            openings = self.repository.get_openings([investment_id])
            if not openings:
                raise ValueError("PORTFOLIO_OPENING_REQUIRED")
            openings[0].cash = cash

    def save_trade(self, investment_id: int, data: FundTradeCreate, user_id: int | None,
                   trade_id: int | None = None) -> int:
        with atomic(self.db):
            investment = self._lock(investment_id, user_id)
            openings = self.repository.get_openings([investment_id])
            if not openings:
                raise ValueError("PORTFOLIO_OPENING_REQUIRED")
            if not openings[0].date < data.date <= date.today():
                raise ValueError("PORTFOLIO_INVALID_DATE")
            instrument = self._validate_fund(self.instruments.get_by_isin(data.isin), investment)
            entries = [entry for entry, _ in self.repository.get_entries([investment_id])]
            current = next((entry for entry in entries if entry.id == trade_id and entry.action != OPENING), None)
            if trade_id is not None and current is None:
                raise ValueError("PORTFOLIO_TRADE_NOT_FOUND")
            given_amount = data.amount
            if (
                current is not None and given_amount == current.amount
                and (data.action, data.quantity, data.price_per_unit, data.fees)
                != (current.action, current.quantity, current.price_per_unit, current.fees)
                and (data.fees != current.fees or is_calculated_trade_amount(
                    current.action, current.quantity, current.price_per_unit, current.fees, current.amount,
                ))
            ):
                given_amount = None
            amount = trade_amount(data.action, data.quantity, data.price_per_unit, data.fees, given_amount)
            values = data.model_dump(exclude={"isin", "amount"})
            if current is None:
                updated_id = self.repository.add_entry(ManagedPortfolioFundEntry(
                    investment_id=investment_id, instrument_id=instrument.id, amount=amount, **values,
                ))
                entries = [entry for entry, _ in self.repository.get_entries([investment_id])]
            else:
                current.instrument_id = instrument.id
                current.amount = amount
                for key, value in values.items():
                    setattr(current, key, value)
                updated_id = current.id
            _validate_units(entries)
            return updated_id

    def delete_trade(self, investment_id: int, trade_id: int, user_id: int | None) -> None:
        with atomic(self.db):
            self._lock(investment_id, user_id)
            entries = [entry for entry, _ in self.repository.get_entries([investment_id])]
            current = next((entry for entry in entries if entry.id == trade_id and entry.action != OPENING), None)
            if current is None:
                raise ValueError("PORTFOLIO_TRADE_NOT_FOUND")
            _validate_units([entry for entry in entries if entry.id != trade_id])
            current.deleted_at = datetime.now(timezone.utc).replace(tzinfo=None)

    def build(self, currencies: dict[int, str],
              lines: dict[int, list[MovementLine]],
              refresh_extra: Callable[[Instrument], object] | None = None) -> dict[int, ManagedPortfolioOut]:
        if not currencies:
            return {}
        openings = self.repository.get_openings(list(currencies))
        if not openings:
            return {}
        entries_by_id: dict[int, list[tuple[ManagedPortfolioFundEntry, Instrument]]] = defaultdict(list)
        series: set[tuple[int, str]] = set()
        for entry, instrument in self.repository.get_entries([row.investment_id for row in openings]):
            entries_by_id[entry.investment_id].append((entry, instrument))
            if listing := verified_close_key(instrument):
                key = (instrument.id, listing)
                if key not in series and refresh_extra is not None:
                    refresh_extra(instrument)
                series.add(key)
        prices: dict[tuple[int, str], dict[date, Decimal]] = defaultdict(dict)
        for close in self.prices.get_closes_for_series(series, min(row.date for row in openings), date.today()):
            if close.price.is_finite() and close.price > 0:
                prices[close.instrument_id, close.currency][close.day] = close.price
        return {
            row.investment_id: _calculate_book(
                row, entries_by_id[row.investment_id], lines[row.investment_id], prices, currencies[row.investment_id],
            ) for row in openings
        }


def _validate_units(entries: list[ManagedPortfolioFundEntry]) -> None:
    units: dict[int, Decimal] = defaultdict(Decimal)
    for entry in sorted(entries, key=lambda row: (row.date, row.id)):
        units[entry.instrument_id] += -entry.quantity if entry.action == SELL else entry.quantity
        if units[entry.instrument_id] < 0:
            raise ValueError("INSUFFICIENT_UNITS")


def _fund_metrics(rows: list[ManagedPortfolioFundEntry], use_reported_cost: bool = False) -> PositionMetrics:
    moves = []
    for entry in rows:
        if entry.action == OPENING:
            amount = entry.reported_cost if use_reported_cost else money(entry.quantity * entry.price_per_unit)
            moves.append(Movement(id=entry.id, date=entry.date, action=BUY, quantity=entry.quantity,
                                  price_per_unit=amount / entry.quantity if use_reported_cost else entry.price_per_unit,
                                  amount=amount))
        else:
            moves.append(Movement(id=entry.id, date=entry.date, action=entry.action, quantity=entry.quantity,
                                  price_per_unit=entry.price_per_unit, fees=entry.fees, amount=entry.amount))
    return calculate(moves)[0]


def _calculate_book(
    opening: ManagedPortfolioOpening, entries: list[tuple[ManagedPortfolioFundEntry, Instrument]],
    lines: list[MovementLine], prices: dict[tuple[int, str], dict[date, Decimal]], currency: str,
) -> ManagedPortfolioOut:
    movements = [
        line for line in lines if line.amount is not None and line.movement.date is not None
        and line.movement.date > opening.date and line.movement.action in (DEPOSIT, WITHDRAW, DIVIDEND, FEE)
    ]
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for line in movements:
        totals[line.movement.action] += line.amount
    last_event = max([opening.date, *(entry.date for entry, _ in entries),
                      *(line.movement.date for line in movements)])
    grouped: dict[int, list[ManagedPortfolioFundEntry]] = defaultdict(list)
    instruments = {}
    for entry, instrument in entries:
        grouped[instrument.id].append(entry)
        instruments[instrument.id] = instrument
    ledgers = {instrument_id: _fund_metrics(rows) for instrument_id, rows in grouped.items()}
    active = [instrument_id for instrument_id, ledger in ledgers.items() if ledger.units and ledger.units > 0]
    dates = [
        {day for day in prices.get((instrument_id, currency), {}) if day >= last_event and day > opening.nav_date}
        for instrument_id in active
    ]
    common_date = max(set.intersection(*dates), default=None) if dates else last_event
    initial = common_date is None and last_event == opening.date
    fund_cash_change = ZERO
    funds = []
    for instrument_id, rows in grouped.items():
        instrument = instruments[instrument_id]
        ledger = ledgers[instrument_id]
        quantity = ledger.units or ZERO
        start = next((entry for entry in rows if entry.action == OPENING), None)
        opening_value = money(start.quantity * start.price_per_unit) if start else ZERO
        fund_cash_change += ledger.cash_out - (ledger.cash_in - opening_value)
        navs = prices.get((instrument_id, currency), {})
        latest = max((day for day in navs if day >= rows[-1].date and day > opening.nav_date), default=None)
        nav_date = (common_date or latest) if quantity else None
        nav = navs.get(nav_date)
        if nav is None and start is not None and (initial or len(rows) == 1):
            nav_date, nav = opening.nav_date, start.price_per_unit
        value = ZERO if quantity == 0 else money(quantity * nav) if nav is not None else None
        buys = [entry for entry in rows if entry.action == BUY]
        bought_units = sum((entry.quantity for entry in buys), ZERO)
        purchase_average = (
            sum((entry.quantity * entry.price_per_unit for entry in buys), ZERO) / bought_units
            if bought_units > 0 else None
        )
        comparable = _fund_metrics(rows, use_reported_cost=True) if start is None or start.reported_cost is not None else None
        funds.append(TrackedFund(
            instrument_id=instrument.id, isin=instrument.isin, name=instrument.name,
            opening_quantity=start.quantity if start else ZERO,
            opening_nav=start.price_per_unit if start else None, opening_value=opening_value,
            reported_cost=start.reported_cost if start else None, quantity=quantity, average_price=ledger.avg_price,
            purchase_average=purchase_average, comparable_average=comparable.avg_price if comparable else None,
            comparable_gain=money(comparable.total_pl(value)) if comparable else None,
            comparable_gain_pct=comparable.pl_pct(value) if comparable else None,
            nav=nav, nav_date=nav_date, value=value, gain=money(ledger.total_pl(value)),
            realized_gain=money(ledger.realized_pl),
            trades=[FundTradeOut(
                id=entry.id, isin=instrument.isin, date=entry.date, action=entry.action, quantity=entry.quantity,
                price_per_unit=entry.price_per_unit, fees=entry.fees or ZERO, amount=entry.amount,
            ) for entry in rows if entry.action != OPENING],
        ))

    cash_change = totals[DEPOSIT] - totals[WITHDRAW] + totals[DIVIDEND] - totals[FEE] + fund_cash_change
    cash = opening.cash + cash_change if opening.cash is not None else None
    funds_value = sum((fund.value for fund in funds if fund.value is not None), ZERO) if initial or common_date else None
    if funds_value is not None and funds_value > ZERO:
        for fund in funds:
            if fund.value is not None:
                fund.weight_pct = fund.value * 100 / funds_value
    opening_value = sum((fund.opening_value for fund in funds), ZERO)
    return ManagedPortfolioOut(
        date=opening.date, opening_nav_date=opening.nav_date, opening_funds_value=opening_value,
        opening_cash=opening.cash, cash_change=cash_change, cash=cash, contributions=totals[DEPOSIT],
        withdrawals=totals[WITHDRAW], valuation_date=opening.nav_date if initial else common_date,
        funds_value=funds_value, value=funds_value + cash if funds_value is not None and cash is not None else None,
        gain=(funds_value - opening_value + fund_cash_change + totals[DIVIDEND] - totals[FEE]
              if funds_value is not None else None),
        realized_gain=sum((fund.realized_gain for fund in funds), ZERO) + totals[DIVIDEND] - totals[FEE],
        funds=funds,
    )
