"""Market-data orchestration, quote persistence and investment dashboard."""
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import replace
from datetime import date as DateType, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
import inspect
import re
from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from config import Config
from models import (
    ActionEnum,
    Instrument,
    Investment,
    InvestmentInstrument,
    InvestmentLog,
    MarketQuote,
    MarketQuoteHistory,
)
from models.investments.market_quote_history_model import MarketDailyClose
from repositories.investments.instrument_repository import InstrumentRepository
from repositories.investments.investment_log_repository import InvestmentLogRepository
from repositories.investments.investment_repository import InvestmentRepository
from repositories.investments.market_quote_repository import MarketQuoteRepository
from schemas.investments.investment_schema import ISIN_PATTERN
from schemas.investments.market_quote_schema import (
    CompositionItem,
    DashboardEntry,
    DashboardResponse,
    InvestmentChildHistory,
    InvestmentHistoryPoint,
    InvestmentHistoryResponse,
    MarketHistoryPointOut,
    MarketQuoteOut,
)
from schemas.investments.position_schema import PositionOut, PositionTotals
from services.investments.eulerpool_market_provider import EulerpoolMarketProvider
from services.investments.market_provider import (
    HistoryPoint,
    MarketDataProvider,
    ProviderQuote,
    crypto_pair_symbol,
    listing_symbol,
)
from services.investments.position_calculator import (
    CONTRIBUTION_ACTIONS,
    DIVIDEND,
    FEE,
    SELL,
    WITHDRAW,
    MovementLine,
    calculate,
)
from services.investments.yahoo_market_provider import YahooMarketProvider
from services.logs.logger_service import setup_logger


logger = setup_logger("market_quote_service")
STATUS_OK = "ok"
STATUS_STALE = "stale"
STATUS_UNAVAILABLE = "unavailable"
STATUS_CURRENCY_MISMATCH = "currency_mismatch"
_REFRESH_DEADLINE_SECONDS = 40  # Leave time to persist quotes before nginx's 60 s timeout.
_QUOTE_WORKERS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="market-quote")


class MarketQuoteService:
    def __init__(self, db: Session, providers: Optional[Sequence[MarketDataProvider]] = None):
        self.db = db
        self.repository = MarketQuoteRepository(db)
        self.investment_repository = InvestmentRepository(db)
        self.instrument_repository = InstrumentRepository(db)
        self.investment_log_repository = InvestmentLogRepository(db)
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
        # When NOT refreshing, return cached data even if stale — never call
        # the external API on a normal page load.
        if not force_refresh:
            return [self._to_out(cached.get(isin), isin=isin) for isin in normalized]

        now = datetime.utcnow()
        dirty = False
        for isin in normalized:
            row = cached.get(isin)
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
                price_type=provider_quote.price_type or "EOD",
            ))
            cached[isin] = row
            dirty = True
        if dirty:
            self.db.commit()
        return [self._to_out(cached.get(isin), isin=isin) for isin in normalized]

    def get_quote_for_instrument(
        self, instrument: Instrument, force_refresh: bool = False
    ) -> MarketQuoteOut:
        return self.get_quotes_for_instruments([instrument], refresh=force_refresh)[instrument.id]

    def get_quotes_for_instruments(
        self, instruments: Sequence[Instrument], refresh: bool = False
    ) -> Dict[int, MarketQuoteOut]:
        cached = {instrument.id: self._cached_instrument_quote(instrument) for instrument in instruments}
        if not refresh:
            return {
                instrument.id: self._to_out(cached[instrument.id], instrument=instrument)
                for instrument in instruments
            }

        futures = {
            instrument.id: self._submit_instrument_quote(instrument, identifier, cached[instrument.id])
            for instrument in instruments if (identifier := instrument.isin or instrument.ticker)
        }
        done, pending = wait(futures.values(), timeout=_REFRESH_DEADLINE_SECONDS)
        for future in pending:
            future.cancel()
        if pending:
            logger.warning("Position quote refresh reached its deadline; %d quotes not updated", len(pending))

        # Only provider I/O runs in workers. The request thread owns the ORM session.
        results = {}
        for instrument in instruments:
            future = futures.get(instrument.id)
            row = cached[instrument.id]
            results[instrument.id] = (
                self._save_instrument_quote(instrument, row, future.result())
                if future is not None and future in done
                else self._to_out(row, instrument=instrument)
            )
        return results

    def _cached_instrument_quote(self, instrument: Instrument) -> Optional[MarketQuote]:
        cached = self.repository.get_by_instrument_id(instrument.id)
        isin, ticker, exchange = instrument.isin, instrument.ticker, instrument.exchange
        expected_symbol = None
        if _enum_value(instrument.asset_class) == "CRYPTO":
            expected_symbol = crypto_pair_symbol(isin, ticker)
        if cached and (
            cached.isin != isin or (expected_symbol and cached.symbol != expected_symbol)
        ):
            return None
        return cached

    def _submit_instrument_quote(
        self, instrument: Instrument, identifier: str, cached: Optional[MarketQuote]
    ) -> Future[Optional[ProviderQuote]]:
        return _QUOTE_WORKERS.submit(
            self._retrieve_instrument_quote,
            identifier,
            cached.symbol if cached else None,
            _enum_value(instrument.asset_class),
            instrument.ticker,
            instrument.exchange,
            instrument.quote_currency or _currency_code(instrument.currency),
            _has_fund_isin(instrument),
        )

    def _retrieve_instrument_quote(
        self, identifier: str, known_symbol: Optional[str], asset_class: Optional[str],
        ticker: Optional[str], exchange: Optional[str], currency: Optional[str], is_fund: bool,
    ) -> Optional[ProviderQuote]:
        quote = self._fetch_from_providers(
            identifier, known_symbol, asset_class,
            ticker=None if is_fund else ticker, exchange=None if is_fund else exchange,
            prefer_yahoo=is_fund,
        )
        if quote and is_fund:
            return self._convert_provider_quote_currency(quote, currency)
        return quote

    @staticmethod
    def _normalize_quote_price(raw_price: Decimal, purchase_average: Optional[Decimal]) -> Decimal:
        if purchase_average is None or purchase_average <= 0 or raw_price <= 0:
            return raw_price

        candidates = [raw_price]
        scaled = raw_price
        for _ in range(-6, 7):
            candidate = scaled
            candidates.append(candidate)
            scaled = scaled / Decimal("10")
        scaled = raw_price
        for _ in range(-6, 7):
            scaled = scaled * Decimal("10")
            candidates.append(scaled)

        return min(
            candidates,
            key=lambda candidate: abs(candidate / purchase_average - Decimal("1")),
        )

    def _normalize_fund_quote_scale(
        self, instrument: Instrument, provider_quote: ProviderQuote
    ) -> ProviderQuote:
        if _enum_value(instrument.asset_class) not in {"FUND", "MUTUALFUND"}:
            return provider_quote
        if provider_quote.last_price is None:
            return provider_quote

        legs = self.db.execute(
            select(InvestmentInstrument).where(
                InvestmentInstrument.instrument_id == instrument.id
            )
        ).scalars().all()
        averages = []
        for leg in legs:
            logs = self.investment_log_repository.get_by_investment(leg.investment_id)
            leg_logs = [log for log in logs if log.investment_instrument_id == leg.id]
            metrics, _ = calculate(leg_logs)
            if metrics.avg_price is not None and metrics.avg_price > 0:
                averages.append(metrics.avg_price)

        if not averages:
            return provider_quote
        purchase_average = sum(averages, Decimal("0")) / Decimal(len(averages))
        normalized = self._normalize_quote_price(provider_quote.last_price, purchase_average)
        if normalized == provider_quote.last_price:
            return provider_quote

        previous_close = (
            self._normalize_quote_price(provider_quote.previous_close, purchase_average)
            if provider_quote.previous_close is not None else None
        )
        logger.info(
            "Normalized fund quote scale for instrument %s: %s -> %s (purchase average %s)",
            instrument.id,
            provider_quote.last_price,
            normalized,
            purchase_average,
        )
        return replace(
            provider_quote,
            last_price=normalized,
            previous_close=previous_close,
        )

    def _save_instrument_quote(
        self, instrument: Instrument, cached: Optional[MarketQuote], provider_quote: Optional[ProviderQuote]
    ) -> MarketQuoteOut:
        if provider_quote is None or provider_quote.last_price is None:
            logger.warning("No provider returned a quote for instrument %s", instrument.id)
            return self._to_out(cached, instrument=instrument)

        if cached is not None and cached.source == "manual":
            return self._to_out(cached, instrument=instrument)

        provider_quote = self._normalize_fund_quote_scale(instrument, provider_quote)
        isin, ticker, exchange = instrument.isin, instrument.ticker, instrument.exchange
        currency = self._quote_currency(provider_quote, cached, instrument)
        cached = self.repository.upsert(MarketQuote(
            instrument_id=instrument.id,
            isin=isin,
            symbol=provider_quote.symbol,
            name=provider_quote.name or instrument.name,
            instrument_type=provider_quote.instrument_type or instrument.instrument_type,
            currency=currency,
            last_price=provider_quote.last_price,
            previous_close=provider_quote.previous_close,
            source=provider_quote.source,
            fetched_at=datetime.utcnow(),
            quoted_at=_utc_naive(provider_quote.quoted_at) if provider_quote.quoted_at else None,
            price_type=provider_quote.price_type or "EOD",
        ))
        listing = verified_close_key(instrument)
        matches_series = False
        if listing and listing.startswith("NAV:"):
            matches_series = (
                provider_quote.price_type == "NAV" and provider_quote.currency is not None
                and provider_quote.isin == instrument.isin
            )
        elif listing:
            matches_series = provider_quote.symbol == listing_symbol(ticker, exchange)
        if (
            listing and provider_quote.source == "eulerpool" and matches_series
            and provider_quote.quoted_at and provider_quote.is_daily_close
            and provider_quote.last_price.is_finite() and provider_quote.last_price > 0
            and currency and (not instrument.quote_currency or currency == instrument.quote_currency)
        ):
            instant = _utc_naive(provider_quote.quoted_at)
            self.repository.upsert_daily_closes([MarketDailyClose(
                instrument_id=instrument.id, listing=listing, day=instant.date(),
                price=provider_quote.last_price, currency=currency, quoted_at=instant,
            )])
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
        unique: dict[int, Instrument] = {
            instrument.id: instrument
            for instrument in instruments
            if instrument.is_active
        }
        return [
            self.get_quote_for_instrument(instrument, force_refresh=force_refresh)
            for instrument in unique.values()
        ]

    def get_dashboard(
        self, force_refresh: bool = False, user_id: Optional[int] = None
    ) -> DashboardResponse:
        """Positions with their movements added up (kept for the existing
        endpoint; the positions endpoints return the same data)."""
        from services.investments.position_service import PositionService

        listing = PositionService(self.db, providers=self.providers).list_positions(
            user_id=user_id, refresh=force_refresh
        )
        entries = [
            dashboard_entry_from_position(position) for position in listing.positions
            if position.parent_investment_id is None
        ]

        total = listing.totals[0] if len(listing.totals) == 1 else None
        return DashboardResponse(
            entries=entries,
            unquoted_entries=[entry for entry in entries if not entry.instrument_id],
            total_invested=total.net_contributed if total else Decimal("0"),
            total_contributed=total.net_contributed if total else Decimal("0"),
            total_market_value=total.value if total else None,
            total_unrealized_pl=total.unrealized_pl if total else None,
            total_reported_pl=_sum_or_none(
                [entry.total_pl for entry in entries if entry.valuation_source == "bank"]
            ),
            totals_by_currency=_totals_by_currency(listing.totals),
            without_isin_count=sum(1 for entry in entries if not entry.instrument_id),
            without_isin_amount=_sum_or_none(
                [entry.total_contributed for entry in entries if not entry.instrument_id]
            ) or Decimal("0"),
            generated_at=datetime.utcnow(),
        )

    def get_investment_history(
        self,
        investment_id: int,
        start: Optional[DateType] = None,
        end: Optional[DateType] = None,
    ) -> InvestmentHistoryResponse:
        """Evolution of a position: money in/out and value over time, plus the
        price series of each component of its instrument.

        The parent series comes from the movements (net money contributed)
        valued with the quote history (units x latest known price).
        """
        investment = self.db.get(Investment, investment_id)
        if investment is None or investment.deleted_at is not None:
            raise ValueError("INVESTMENT_NOT_FOUND")

        today = DateType.today()
        start = start or investment.date
        end = end or today

        lines = _movement_lines(
            self.investment_log_repository.get_by_investment(investment_id)
        )
        instrument = investment.instrument
        prices: List[MarketQuoteHistory] = []
        if instrument is not None and instrument.id is not None:
            prices = self.repository.get_history_for_instruments(
                [instrument.id], DateType(2000, 1, 1), end
            )
        parent_points = _build_value_series(investment, lines, prices, start, end)

        children: List[InvestmentChildHistory] = []
        # TODO: load children from investment_instruments when implementing history
        if instrument is not None and instrument.id is not None:
            pass

        return InvestmentHistoryResponse(
            investment_id=investment_id,
            name=investment.description,
            currency=_currency_code(investment.currency),
            parent_points=parent_points,
            children=children,
        )

    def daily_closes(
        self, instrument_id: int, start: DateType, end: DateType, refresh: bool = False,
    ) -> List[MarketDailyClose]:
        if start > end or (end - start).days > 366:
            raise ValueError("INVALID_DATE_RANGE")
        instrument = self.instrument_repository.get_by_id(instrument_id)
        if instrument is None:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        listing = _daily_listing(instrument) if refresh else verified_close_key(instrument)
        if listing is None:
            raise ValueError("MARKET_LISTING_REQUIRED")

        if refresh:
            self._backfill_daily_closes(instrument, listing, start, end)
        closes = self.repository.get_daily_closes(instrument_id, listing, start, end)
        return [row for row in closes if not instrument.quote_currency or row.currency == instrument.quote_currency]

    def _backfill_daily_closes(
        self, instrument: Instrument, listing: str, start: DateType, end: DateType,
    ) -> None:
        eulerpool = next((provider for provider in self.providers if provider.source_name == "eulerpool"), None)
        points = eulerpool.fetch_history(
            instrument.isin, start, end, asset_class=_enum_value(instrument.asset_class),
            ticker=instrument.ticker, exchange=instrument.exchange,
        ) if eulerpool else None
        by_day: dict[DateType, MarketDailyClose] = {}
        expected = instrument.quote_currency
        for point in points or []:
            instant = _utc_naive(point.quoted_at)
            day = instant.date()
            currency = point.currency or expected
            if (
                not start <= day <= end or point.price_type != "EOD" or not point.price.is_finite()
                or not currency or (expected and currency != expected)
            ):
                continue
            previous = by_day.get(day)
            if previous is None or instant >= previous.quoted_at:
                by_day[day] = MarketDailyClose(
                    instrument_id=instrument.id, listing=listing, day=day,
                    price=point.price, currency=currency, quoted_at=instant,
                )
        if not by_day:
            logger.warning("Eulerpool returned no daily closes for instrument %s", instrument.id)
            raise ValueError("MARKET_DATA_ERROR")
        self.repository.upsert_daily_closes(list(by_day.values()))
        self.db.commit()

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
        """Backfill the price history of an instrument. Only history rows are
        written: the cached current quote is left untouched."""
        instrument = self.instrument_repository.get_by_id(instrument_id)
        if instrument is None:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        ticker = getattr(instrument, "ticker", None)
        exchange = getattr(instrument, "exchange", None)
        identifier = instrument.isin or ticker
        if identifier is None:
            return 0
        currency = (
            getattr(instrument, "quote_currency", None)
            or _currency_code(instrument.currency)
        )
        for provider in self.providers:
            kwargs: dict = {}
            parameters = inspect.signature(provider.fetch_history).parameters
            if "asset_class" in parameters:
                kwargs["asset_class"] = _enum_value(instrument.asset_class)
            if "ticker" in parameters and "exchange" in parameters:
                kwargs["ticker"] = ticker
                kwargs["exchange"] = exchange
            points = provider.fetch_history(identifier, start, end, **kwargs)
            if not points:
                continue
            # Points already stored (same instant, source and type) are skipped
            existing = {
                (row.quoted_at, row.source, row.price_type, row.currency)
                for row in self.history(instrument.id, start, end)
            }
            inserted = 0
            for point in points:
                key = (point.quoted_at, provider.source_name, point.price_type or "EOD", currency)
                if key in existing:
                    continue
                self.repository.add_history_point(
                    instrument_id=instrument.id,
                    price=point.price,
                    quoted_at=point.quoted_at,
                    price_type=point.price_type or "EOD",
                    source=provider.source_name,
                    currency=currency,
                )
                inserted += 1
                existing.add(key)
            self.db.commit()
            return inserted
        return 0

    def _fetch_from_providers(
        self,
        identifier: str,
        known_symbol: Optional[str],
        asset_class: Optional[str],
        ticker: Optional[str] = None,
        exchange: Optional[str] = None,
        prefer_yahoo: bool = False,
    ) -> Optional[ProviderQuote]:
        providers = (
            sorted(self.providers, key=lambda provider: provider.source_name != "yahoo")
            if prefer_yahoo else self.providers
        )
        for provider in providers:
            try:
                parameters = inspect.signature(provider.fetch_quote).parameters
                kwargs: dict = {}
                if "asset_class" in parameters:
                    kwargs["asset_class"] = asset_class
                if "ticker" in parameters and "exchange" in parameters:
                    kwargs["ticker"] = ticker
                    kwargs["exchange"] = exchange
                quote = provider.fetch_quote(identifier, known_symbol=known_symbol, **kwargs)
            except Exception as error:
                logger.warning(
                    "Provider %s failed for identifier: %s",
                    provider.source_name,
                    error,
                )
                continue
            if quote is not None and quote.last_price is not None:
                return quote
        return None

    def _convert_provider_quote_currency(
        self, provider_quote: ProviderQuote, target_currency: Optional[str]
    ) -> ProviderQuote:
        source = (provider_quote.currency or "").upper()
        target = (target_currency or "").upper()
        if not source or not target or source == target:
            return provider_quote

        yahoo = next((provider for provider in self.providers if provider.source_name == "yahoo"), None)
        if yahoo is None:
            return provider_quote
        pair = f"{source}{target}=X"
        fx = yahoo.fetch_quote(pair, known_symbol=pair)
        if fx is None or fx.last_price is None or not fx.last_price.is_finite() or fx.last_price <= 0:
            logger.warning(
                "Could not convert quote for identifier %s from %s to %s",
                provider_quote.isin,
                source,
                target,
            )
            return provider_quote

        rate = fx.last_price
        return replace(
            provider_quote,
            currency=target,
            last_price=(provider_quote.last_price * rate).quantize(Decimal("0.00000001")),
            previous_close=None,
            is_daily_close=False,
        )

    @staticmethod
    def _quote_currency(
        provider_quote: ProviderQuote,
        cached: Optional[MarketQuote],
        instrument: Instrument,
    ) -> Optional[str]:
        """Currency of the quote: whatever the provider says; else the
        currency declared for the chosen listing; else the currency already
        cached for the same symbol; else the instrument's own currency."""
        if provider_quote.currency:
            return provider_quote.currency
        if getattr(instrument, "quote_currency", None):
            return instrument.quote_currency
        if (
            cached is not None
            and cached.currency
            and provider_quote.symbol
            and cached.symbol == provider_quote.symbol
        ):
            return cached.currency
        if getattr(instrument, "ticker", None):
            return None
        return _currency_code(instrument.currency)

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
                isin=isin or _instrument_isin(instrument),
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
            quoted_at=row.quoted_at,
            price_type=row.price_type,
            status=STATUS_OK if self._is_fresh(row) else STATUS_STALE,
        )


def dashboard_entry_from_position(position: PositionOut) -> DashboardEntry:
    """DashboardEntry (existing endpoint contract) built from a position."""
    pct = (
        (position.unrealized_pl / (position.units * position.avg_price) * 100).quantize(Decimal("0.01"))
        if position.unrealized_pl is not None
        and position.units and position.avg_price and position.units * position.avg_price != 0
        else None
    )
    return DashboardEntry(
        investment_id=position.investment_id,
        name=position.name,
        category_name=position.category_name,
        category_id=position.category_id,
        currency=position.currency,
        total_invested=position.net_contributed,
        total_contributed=position.net_contributed,
        contributions=position.contribution_count,
        last_contribution_date=position.last_contribution_date,
        units=position.units,
        reported_value=position.bank_value,
        last_log_date=position.last_movement_date,
        current_value=position.value,
        market_value=position.value if position.valuation_source == "market" else None,
        value=position.value,
        valuation_source=position.valuation_source,
        unrealized_pl=position.unrealized_pl,
        unrealized_pl_pct=pct,
        realized_pl=position.realized_pl,
        total_pl=position.total_pl,
        total_pl_pct=position.pl_pct,
        dividends=position.dividends,
        fees=position.fees,
        cash_in=position.cash_in,
        cash_out=position.cash_out,
        avg_price=position.avg_price,
        bank_value=position.bank_value,
        bank_date=position.bank_date,
        incomplete_count=position.incomplete_count,
        instrument_id=position.instrument_id,
        isin=position.isin,
        ticker=position.ticker,
        exchange=position.exchange,
        asset_class=position.asset_class,
        last_price=position.last_price,
        previous_close=position.previous_close,
        change_abs=position.change_abs,
        change_pct=position.change_pct,
        quote_source=position.quote_source,
        fetched_at=position.fetched_at,
        quoted_at=position.quoted_at,
        price_type=position.price_type,
        quote_status=position.quote_status,
        quote_currency=position.quote_currency,
        has_composition=position.has_composition,
        composition=[
            CompositionItem(
                instrument_id=part.instrument_id,
                name=part.name,
                isin=part.isin,
                asset_class=part.asset_class,
                currency=part.currency,
                weight=part.weight,
                note=part.note,
                last_price=part.last_price,
                quote_status=part.quote_status,
            )
            for part in position.composition
        ],
        position_status=position.position_status,
    )


def _movement_lines(logs: Sequence[InvestmentLog]) -> List[MovementLine]:
    from services.investments.position_calculator import calculate

    return calculate(logs)[1]


def _build_value_series(
    investment: Investment,
    lines: Sequence[MovementLine],
    prices: Sequence[MarketQuoteHistory],
    start: DateType,
    end: DateType,
) -> List[InvestmentHistoryPoint]:
    """Chronological series of a position: net money contributed and value.

    - ``contributed``: running cash in minus cash out (buys, sells,
      dividends, fees).
    - ``value``: the bank's valuation for a ``hold`` movement, otherwise the
      units held times the latest price known up to that date.
    - ``source``: ``bank`` | ``market`` | ``log`` (no price known).
    """
    points: List[InvestmentHistoryPoint] = []
    contributed = Decimal("0")
    known_price: Optional[Decimal] = None
    units: Optional[Decimal] = None
    price_index = 0
    ordered_prices = sorted(prices, key=lambda row: row.quoted_at)

    def price_known_up_to(day: DateType) -> Optional[Decimal]:
        nonlocal known_price, price_index
        while (
            price_index < len(ordered_prices)
            and ordered_prices[price_index].quoted_at.date() <= day
        ):
            known_price = ordered_prices[price_index].price
            price_index += 1
        return known_price

    def point_for(day: DateType, value: Optional[Decimal], source: str) -> None:
        if start <= day <= end:
            points.append(InvestmentHistoryPoint(
                date=day,
                value=value,
                contributed=contributed,
                contributed_value=contributed,
                source=source,
            ))

    if investment.date is not None:
        point_for(investment.date, None, "log")

    for line in lines:
        movement = line.movement
        day = movement.date
        action = movement.action
        amount = line.amount
        if amount is not None:
            if action in (*CONTRIBUTION_ACTIONS, FEE):
                contributed += amount
            elif action in (SELL, WITHDRAW, DIVIDEND):
                contributed -= amount
        units = line.units_after if line.units_after is not None else units
        if action == ActionEnum.HOLD.value and movement.current_value is not None:
            value, source = movement.current_value, "bank"
        else:
            price = price_known_up_to(day)
            if units is not None and price is not None:
                value, source = (units * price).quantize(Decimal("0.01")), "market"
            else:
                value, source = None, "log"
        if day is not None:
            point_for(day, value, source)

    today = DateType.today()
    if units is not None:
        price_known_up_to(today)
        if known_price is not None:
            point_for(today, (units * known_price).quantize(Decimal("0.01")), "market")
    return points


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


def _daily_listing(instrument: Instrument) -> Optional[str]:
    if not instrument.isin or not instrument.ticker or not instrument.exchange:
        return None
    isin = instrument.isin.strip().upper()
    if not re.fullmatch(ISIN_PATTERN, isin) or isin == instrument.ticker.strip().upper():
        return None
    symbol = listing_symbol(instrument.ticker, instrument.exchange)
    if not symbol:
        return None
    return f"{isin}:{symbol}@{instrument.exchange.strip().upper()}"


def _has_fund_isin(instrument: Instrument) -> bool:
    return (
        _enum_value(instrument.asset_class) == "FUND"
        and re.fullmatch(ISIN_PATTERN, instrument.isin or "") is not None
    )


def verified_close_key(instrument: Instrument) -> Optional[str]:
    if _has_fund_isin(instrument):
        return f"NAV:{instrument.isin}"
    return _daily_listing(instrument)


def _utc_naive(instant: datetime) -> datetime:
    return instant.astimezone(timezone.utc).replace(tzinfo=None) if instant.tzinfo else instant


def _market_value(units: Optional[Decimal], price: Optional[Decimal]) -> Optional[Decimal]:
    if units is None or price is None:
        return None
    return (units * price).quantize(Decimal("0.01"))


def _change_abs(last: Optional[Decimal], previous: Optional[Decimal]) -> Optional[Decimal]:
    if last is None or previous is None:
        return None
    return (last - previous).quantize(Decimal("0.00000001"))


def _change_pct(change: Optional[Decimal], previous: Optional[Decimal]) -> Optional[Decimal]:
    if change is None or previous is None or previous == 0:
        return None
    return ((change / previous) * 100).quantize(Decimal("0.01"))


def _sum_or_none(values: Sequence[Optional[Decimal]]) -> Optional[Decimal]:
    present = [value for value in values if value is not None]
    return sum(present, Decimal("0")) if present else None


def _totals_by_currency(totals: Sequence[PositionTotals]) -> Dict[str, Dict[str, Decimal]]:
    result: Dict[str, Dict[str, Decimal]] = {}
    for total in totals:
        result[total.currency] = {
            "total_invested": total.net_contributed,
            "current_value": total.value if total.value is not None else Decimal("0"),
            "unrealized_pl": (
                total.total_pl if total.total_pl is not None else Decimal("0")
            ),
            "valued_count": Decimal(total.positions - total.unvalued),
        }
    return result


def _instrument_isin(instrument: Optional[Instrument]) -> Optional[str]:
    if instrument is None:
        return None
    return instrument.isin
