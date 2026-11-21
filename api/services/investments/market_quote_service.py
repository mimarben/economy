"""Market-data orchestration, quote persistence and investment dashboard."""
from datetime import date as DateType, datetime, timedelta
from decimal import Decimal, InvalidOperation
import inspect
from typing import Dict, List, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from config import Config
from models import Instrument, InvestmentLog, MarketQuote, MarketQuoteHistory
from repositories.investments.investment_composition_repository import (
    InvestmentCompositionRepository,
)
from repositories.investments.instrument_repository import InstrumentRepository
from repositories.investments.investment_repository import InvestmentRepository
from repositories.investments.market_quote_repository import MarketQuoteRepository
from schemas.investments.market_quote_schema import (
    CompositionItem,
    DashboardEntry,
    DashboardResponse,
    MarketQuoteOut,
)
from services.investments.eulerpool_market_provider import EulerpoolMarketProvider
from services.investments.market_provider import MarketDataProvider, ProviderQuote
from services.investments.yahoo_market_provider import YahooMarketProvider
from services.logs.logger_service import setup_logger


logger = setup_logger("market_quote_service")
STATUS_OK = "ok"
STATUS_STALE = "stale"
STATUS_UNAVAILABLE = "unavailable"
IDENTIFIER_PRIORITY = {
    "ISIN": 0,
    "TICKER": 1,
    "SYMBOL": 2,
    "EULERPOOL_ID": 3,
    "PROVIDER": 4,
    "CUSIP": 5,
    "SEDOL": 6,
    "WKN": 7,
    "INTERNAL": 8,
}


class MarketQuoteService:
    def __init__(self, db: Session, providers: Optional[Sequence[MarketDataProvider]] = None):
        self.db = db
        self.repository = MarketQuoteRepository(db)
        self.investment_repository = InvestmentRepository(db)
        self.instrument_repository = InstrumentRepository(db)
        self.composition_repository = InvestmentCompositionRepository(db)
        self.providers: List[MarketDataProvider] = (
            list(providers)
            if providers is not None
            else [EulerpoolMarketProvider(), YahooMarketProvider()]
        )

    def get_quotes(
        self, isins: Sequence[str], force_refresh: bool = False
    ) -> List[MarketQuoteOut]:
        """Backward-compatible ISIN endpoint."""
        normalized = _dedupe_preserving_order(isins)
        cached = {
            quote.isin: quote
            for quote in self.repository.get_by_isins(normalized)
        }
        now = datetime.utcnow()
        dirty = False
        for isin in normalized:
            row = cached.get(isin)
            if not force_refresh and self._is_fresh(row):
                continue
            instrument = self.instrument_repository.get_by_isin(isin)
            if instrument is not None:
                quote = self.get_quote_for_instrument(instrument, force_refresh=True)
                row = (
                    self.repository.get_by_instrument_id(instrument.id)
                    if quote.status != STATUS_UNAVAILABLE
                    else row
                )
                if row is not None:
                    cached[isin] = row
                continue
            provider_quote = self._fetch_from_providers(
                isin, row.symbol if row else None, None
            )
            if provider_quote is None:
                continue
            row = self.repository.upsert(MarketQuote(
                isin=isin,
                symbol=provider_quote.symbol,
                name=provider_quote.name,
                instrument_type=provider_quote.instrument_type,
                currency=provider_quote.currency,
                last_price=provider_quote.last_price,
                previous_close=provider_quote.previous_close,
                source=provider_quote.source,
                fetched_at=now,
                quoted_at=provider_quote.quoted_at,
            ))
            cached[isin] = row
            dirty = True
        if dirty:
            self.db.commit()
        return [self._to_out(cached.get(isin), isin=isin) for isin in normalized]

    def get_quote_for_instrument(
        self, instrument: Instrument, force_refresh: bool = False
    ) -> MarketQuoteOut:
        cached = self.repository.get_by_instrument_id(instrument.id)
        if not force_refresh and self._is_fresh(cached):
            return self._to_out(cached, instrument=instrument)

        identifiers = sorted(
            (identifier for identifier in instrument.identifiers if identifier.deleted_at is None),
            key=lambda identifier: (
                IDENTIFIER_PRIORITY.get(_enum_value(identifier.identifier_type), 99),
                not identifier.is_primary,
            ),
        )
        provider_quote: Optional[ProviderQuote] = None
        for identifier in identifiers:
            provider_quote = self._fetch_from_providers(
                identifier.value,
                cached.symbol if cached else None,
                _enum_value(instrument.asset_class),
            )
            if provider_quote is not None:
                break

        if provider_quote is None:
            logger.warning("No provider returned a quote for instrument %s", instrument.id)
            return self._to_out(cached, instrument=instrument)

        isin = self._instrument_isin(instrument)
        cached = self.repository.upsert(MarketQuote(
            instrument_id=instrument.id,
            isin=isin,
            symbol=provider_quote.symbol,
            name=provider_quote.name or instrument.name,
            instrument_type=provider_quote.instrument_type or instrument.instrument_type,
            currency=provider_quote.currency or _currency_code(instrument.currency),
            last_price=provider_quote.last_price,
            previous_close=provider_quote.previous_close,
            source=provider_quote.source,
            fetched_at=datetime.utcnow(),
            quoted_at=provider_quote.quoted_at,
            price_type="EOD",
        ))
        self.db.commit()
        return self._to_out(cached, instrument=instrument)

    def sync_instrument(self, instrument_id: int, force_refresh: bool = True) -> MarketQuoteOut:
        instrument = self.instrument_repository.get_by_id(instrument_id)
        if instrument is None:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        return self.get_quote_for_instrument(instrument, force_refresh=force_refresh)

    def sync_all(self, force_refresh: bool = False) -> List[MarketQuoteOut]:
        """Synchronize every active catalog instrument once."""
        instruments = self.instrument_repository.get_all_unpaginated()
        unique: dict[int, Instrument] = {instrument.id: instrument for instrument in instruments}
        return [
            self.get_quote_for_instrument(instrument, force_refresh=force_refresh)
            for instrument in unique.values()
        ]

    def get_dashboard(
        self, force_refresh: bool = False, user_id: Optional[int] = None
    ) -> DashboardResponse:
        rows = self.investment_repository.get_dashboard_positions_for_user(user_id)
        if not rows:
            return DashboardResponse(entries=[], generated_at=datetime.utcnow())

        legacy_instruments = self.instrument_repository.get_by_isins(
            [row.isin for row in rows if row.instrument_id is None and row.isin]
        )
        instrument_ids = {
            row.instrument_id or (legacy_instruments[row.isin].id if row.isin in legacy_instruments else None)
            for row in rows
        }
        composition_rows = self.composition_repository.get_current_rows_for_parents(
            [row.id for row in rows]
        )
        instrument_ids.update(row.component_instrument_id for row in composition_rows)
        instruments = self.instrument_repository.get_by_ids_with_identifiers(
            [instrument_id for instrument_id in instrument_ids if instrument_id is not None]
        )

        quotes = {
            instrument_id: self.get_quote_for_instrument(
                instrument, force_refresh=force_refresh
            )
            for instrument_id, instrument in instruments.items()
        }
        legacy_quotes = self.get_quotes(
            [row.isin for row in rows if row.instrument_id is None and row.isin not in legacy_instruments],
            force_refresh=force_refresh,
        )
        legacy_quote_map = {quote.isin: quote for quote in legacy_quotes}

        compositions: dict[int, List[CompositionItem]] = {}
        for row in composition_rows:
            component_quote = quotes.get(row.component_instrument_id)
            compositions.setdefault(row.parent_investment_id, []).append(CompositionItem(
                instrument_id=row.component_instrument_id,
                name=row.name,
                isin=row.isin,
                asset_class=_enum_value(row.asset_class),
                currency=_currency_code(row.currency),
                weight=float(row.weight),
                note=row.note,
                last_price=component_quote.last_price if component_quote else None,
                change_pct=component_quote.change_pct if component_quote else None,
                quote_status=component_quote.status if component_quote else STATUS_UNAVAILABLE,
                fetched_at=component_quote.fetched_at if component_quote else None,
            ))

        entries: List[DashboardEntry] = []
        totals_by_currency: Dict[str, dict[str, Decimal]] = {}
        without_isin_count = 0
        without_isin_amount = Decimal("0")
        for row in rows:
            instrument = instruments.get(row.instrument_id)
            if instrument is None and row.isin in legacy_instruments:
                instrument = legacy_instruments[row.isin]
            quote = quotes.get(instrument.id) if instrument is not None else legacy_quote_map.get(row.isin)
            units = _to_decimal(row.units)
            reported_value = _to_decimal(row.reported_value)
            market_value = _market_value(units, quote.last_price if quote else None)
            total_invested = _to_decimal(row.total_invested) or Decimal("0")
            current_value = reported_value if reported_value is not None else market_value
            unrealized_pl = (
                current_value - total_invested if current_value is not None else None
            )
            currency = _currency_code(row.currency) or "EUR"
            item_composition = compositions.get(row.id, [])
            isin = self._instrument_isin(instrument) if instrument else row.isin
            if not isin:
                without_isin_count += 1
                without_isin_amount += total_invested

            entry = DashboardEntry(
                investment_id=row.id,
                name=row.description,
                category_name=row.category_name,
                category_id=row.category_id,
                currency=currency,
                total_invested=total_invested,
                total_contributed=total_invested,
                contributions=int(row.contributions or 1),
                last_contribution_date=row.last_contribution_date,
                units=units,
                reported_value=reported_value,
                last_log_date=row.last_log_date,
                current_value=current_value,
                market_value=market_value,
                value=current_value,
                valuation_source=(
                    "manual" if reported_value is not None
                    else "market" if market_value is not None
                    else "none"
                ),
                unrealized_pl=unrealized_pl,
                unrealized_pl_pct=_change_pct(unrealized_pl, total_invested),
                instrument_id=instrument.id if instrument else None,
                isin=isin,
                asset_class=_enum_value(instrument.asset_class) if instrument else None,
                last_price=quote.last_price if quote else None,
                previous_close=quote.previous_close if quote else None,
                change_abs=quote.change_abs if quote else None,
                change_pct=quote.change_pct if quote else None,
                quote_source=quote.source if quote else None,
                fetched_at=quote.fetched_at if quote else None,
                quote_status=quote.status if quote else STATUS_UNAVAILABLE,
                has_composition=bool(item_composition),
                composition=item_composition,
                position_status="CLOSED" if units is not None and units <= 0 else "ACTIVE",
            )
            entries.append(entry)
            totals = totals_by_currency.setdefault(currency, {
                "total_invested": Decimal("0"),
                "current_value": Decimal("0"),
                "unrealized_pl": Decimal("0"),
                "valued_count": Decimal("0"),
            })
            totals["total_invested"] += total_invested
            if current_value is not None:
                totals["current_value"] += current_value
                totals["unrealized_pl"] += unrealized_pl or Decimal("0")
                totals["valued_count"] += 1

        aggregate_currency = list(totals_by_currency)[0] if len(totals_by_currency) == 1 else "EUR"
        single_currency = totals_by_currency.get(aggregate_currency)
        return DashboardResponse(
            entries=entries,
            unquoted_entries=[entry for entry in entries if not entry.isin],
            total_invested=(
                single_currency["total_invested"]
                if len(totals_by_currency) == 1
                else Decimal("0")
            ),
            total_contributed=(
                single_currency["total_invested"]
                if len(totals_by_currency) == 1
                else Decimal("0")
            ),
            total_market_value=(
                single_currency["current_value"]
                if len(totals_by_currency) == 1
                and single_currency["valued_count"] > 0
                else None
            ),
            total_unrealized_pl=(
                single_currency["unrealized_pl"]
                if len(totals_by_currency) == 1
                and single_currency["valued_count"] > 0
                else None
            ),
            total_reported_value=_sum_or_none(
                [entry.value for entry in entries if not entry.isin]
            ),
            total_reported_pl=_sum_or_none(
                [entry.unrealized_pl for entry in entries if not entry.isin]
            ),
            totals_by_currency=totals_by_currency,
            without_isin_count=without_isin_count,
            without_isin_amount=without_isin_amount,
            generated_at=datetime.utcnow(),
        )

    def sync_investment_log(self, investment_id: int) -> InvestmentLog:
        """Append a provider-originated valuation without overwriting history."""
        position = next(
            (
                row
                for row in self.investment_repository.get_dashboard_positions_for_user(None)
                if row.id == investment_id
            ),
            None,
        )
        if position is None:
            raise ValueError("INVESTMENT_NOT_FOUND")
        if position.units is None:
            raise ValueError("POSITION_QUANTITY_UNKNOWN")
        instrument = (
            self.instrument_repository.get_by_id(position.instrument_id)
            if position.instrument_id is not None
            else None
        )
        if instrument is None:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        quote = self.get_quote_for_instrument(instrument, force_refresh=False)
        if quote.last_price is None:
            raise ValueError("MARKET_QUOTE_UNAVAILABLE")
        log_date = quote.fetched_at.date() if quote.fetched_at else DateType.today()
        duplicate = self.db.execute(
            select(InvestmentLog).where(
                InvestmentLog.investment_id == investment_id,
                InvestmentLog.date == log_date,
                InvestmentLog.origin == "provider",
                InvestmentLog.deleted_at.is_(None),
            )
        ).scalars().first()
        if duplicate is not None:
            return duplicate
        log = InvestmentLog(
            investment_id=investment_id,
            date=log_date,
            current_value=(position.units * quote.last_price).quantize(Decimal("0.01")),
            quantity=position.units,
            action="HOLD",
            origin="provider",
            currency=quote.currency or _currency_code(position.currency),
            note=f"market valuation from {quote.source or 'provider'}",
        )
        self.db.add(log)
        self.db.commit()
        return log

    def history(
        self, instrument_id: int, start: DateType, end: DateType
    ) -> List[MarketQuoteHistory]:
        if self.instrument_repository.get_by_id(instrument_id) is None:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        return list(self.db.execute(
            select(MarketQuoteHistory)
            .where(
                MarketQuoteHistory.instrument_id == instrument_id,
                MarketQuoteHistory.quoted_at >= datetime.combine(start, datetime.min.time()),
                MarketQuoteHistory.quoted_at <= datetime.combine(end, datetime.max.time()),
                MarketQuoteHistory.deleted_at.is_(None),
            )
            .order_by(MarketQuoteHistory.quoted_at)
        ).scalars())

    def sync_history(
        self, instrument_id: int, start: DateType, end: DateType
    ) -> int:
        instrument = self.instrument_repository.get_by_id(instrument_id)
        if instrument is None:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        inserted = 0
        for identifier in sorted(
            instrument.identifiers,
            key=lambda item: IDENTIFIER_PRIORITY.get(_enum_value(item.identifier_type), 99),
        ):
            for provider in self.providers:
                parameters = inspect.signature(provider.fetch_history).parameters
                if "asset_class" in parameters:
                    points = provider.fetch_history(
                        identifier.value,
                        start,
                        end,
                        asset_class=_enum_value(instrument.asset_class),
                    )
                else:
                    points = provider.fetch_history(identifier.value, start, end)
                if not points:
                    continue
                for point in points:
                    quote = MarketQuote(
                        instrument_id=instrument.id,
                        isin=self._instrument_isin(instrument),
                        last_price=point.price,
                        currency=_currency_code(instrument.currency),
                        source=provider.source_name,
                        fetched_at=datetime.utcnow(),
                        quoted_at=point.quoted_at,
                        price_type=point.price_type or "EOD",
                    )
                    self.repository.upsert(quote)
                    inserted += 1
                self.db.commit()
                return inserted
        return 0

    def _fetch_from_providers(
        self,
        identifier: str,
        known_symbol: Optional[str],
        asset_class: Optional[str],
    ) -> Optional[ProviderQuote]:
        for provider in self.providers:
            try:
                parameters = inspect.signature(provider.fetch_quote).parameters
                if "asset_class" in parameters:
                    quote = provider.fetch_quote(
                        identifier,
                        known_symbol=known_symbol,
                        asset_class=asset_class,
                    )
                else:
                    quote = provider.fetch_quote(identifier, known_symbol=known_symbol)
            except Exception as error:
                logger.warning(
                    "Provider %s failed for identifier: %s",
                    provider.source_name,
                    error,
                )
                continue
            if quote is not None:
                return quote
        return None

    @staticmethod
    def _instrument_isin(instrument: Optional[Instrument]) -> Optional[str]:
        if instrument is None:
            return None
        identifiers = [
            identifier
            for identifier in instrument.identifiers
            if _enum_value(identifier.identifier_type) == "ISIN"
            and identifier.deleted_at is None
        ]
        if not identifiers:
            return None
        primary = sorted(identifiers, key=lambda item: not item.is_primary)[0]
        return primary.value

    @staticmethod
    def _is_fresh(row: Optional[MarketQuote]) -> bool:
        return bool(
            row
            and row.fetched_at
            and datetime.utcnow() - row.fetched_at
            <= timedelta(minutes=Config.MARKET_DATA_TTL_MINUTES)
        )

    def _to_out(
        self,
        row: Optional[MarketQuote],
        isin: Optional[str] = None,
        instrument: Optional[Instrument] = None,
    ) -> MarketQuoteOut:
        if row is None:
            return MarketQuoteOut(
                instrument_id=instrument.id if instrument else None,
                isin=isin or self._instrument_isin(instrument),
                status=STATUS_UNAVAILABLE,
            )
        change_abs = _change_abs(row.last_price, row.previous_close)
        return MarketQuoteOut(
            instrument_id=row.instrument_id,
            isin=row.isin or isin,
            symbol=row.symbol,
            name=row.name or (instrument.name if instrument else None),
            instrument_type=row.instrument_type,
            currency=row.currency,
            last_price=row.last_price,
            previous_close=row.previous_close,
            change_abs=change_abs,
            change_pct=_change_pct(change_abs, row.previous_close),
            source=row.source,
            fetched_at=row.fetched_at,
            status=STATUS_OK if self._is_fresh(row) else STATUS_STALE,
        )


def _enum_value(value) -> Optional[str]:
    if value is None:
        return None
    return str(getattr(value, "value", value))


def _dedupe_preserving_order(values: Sequence[str]) -> List[str]:
    seen: set[str] = set()
    result = []
    for value in values:
        normalized = value.strip().upper() if isinstance(value, str) else value
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


def _to_decimal(value) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _currency_code(value) -> Optional[str]:
    if value is None:
        return None
    raw = getattr(value, "value", value)
    if isinstance(raw, tuple):
        raw = raw[0] if raw else None
    return str(raw) if raw else None


def _market_value(units: Optional[Decimal], price: Optional[Decimal]) -> Optional[Decimal]:
    if units is None or price is None:
        return None
    return (units * price).quantize(Decimal("0.01"))


def _change_abs(last: Optional[Decimal], previous: Optional[Decimal]) -> Optional[Decimal]:
    if last is None or previous is None:
        return None
    return (last - previous).quantize(Decimal("0.0001"))


def _change_pct(change: Optional[Decimal], previous: Optional[Decimal]) -> Optional[Decimal]:
    if change is None or previous is None or previous == 0:
        return None
    return ((change / previous) * 100).quantize(Decimal("0.01"))


def _sum_or_none(values: Sequence[Optional[Decimal]]) -> Optional[Decimal]:
    present = [value for value in values if value is not None]
    return sum(present, Decimal("0")) if present else None
