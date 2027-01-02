"""MarketQuoteService: cache TTL, provider fallback and dashboard grouping.

All tests run against the in-memory SQLite session from conftest and a
fake provider, so no network access is involved.
"""
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from threading import Event
from unittest.mock import patch

import pytest
from sqlalchemy import select

from models import Instrument, Investment, InvestmentLog, MarketQuote
from position_helpers import make_instrument
from services.investments.eulerpool_market_provider import EulerpoolMarketProvider
from services.investments.market_provider import HistoryPoint, MarketDataProvider, ProviderQuote
from services.investments.market_quote_service import MarketQuoteService, _build_value_series
from services.investments.position_calculator import Movement, MovementLine
from services.investments.yahoo_market_provider import YahooMarketProvider

ISIN_A = "IE00B83YJG36"   # iShares Developed Real Estate
ISIN_B = "LU0996175948"   # Amundi Index MSCI Emerging Markets
ISIN_C = "IE0032126645"   # Vanguard U.S. 500


def test_normalizes_mutual_fund_quote_with_decimal_scale_error():
    assert MarketQuoteService._normalize_quote_price(
        Decimal("115.655"), Decimal("11.19")
    ) == Decimal("11.5655")


def test_interest_is_subtracted_from_net_contributions_in_history():
    day = date(2026, 3, 10)
    investment = type("InvestmentRef", (), {"date": day})()
    lines = [
        MovementLine(Movement(date=day, action="buy"), amount=Decimal("100")),
        MovementLine(Movement(date=day, action="interest"), amount=Decimal("5")),
    ]

    points = _build_value_series(investment, lines, [], day, day)

    assert points[-1].contributed == Decimal("95")


class FakeProvider(MarketDataProvider):
    """Scripted provider: returns canned quotes and counts calls."""

    def __init__(self, quotes: dict[str, ProviderQuote | None]):
        self.quotes = quotes
        self.calls: list[str] = []

    @property
    def source_name(self) -> str:
        return "fake"

    def fetch_quote(self, isin: str, known_symbol: str | None = None):
        self.calls.append(isin)
        return self.quotes.get(isin)


def _quote(isin: str, last: str = "110.0", prev: str = "100.0") -> ProviderQuote:
    return ProviderQuote(
        isin=isin,
        symbol=f"SYM-{isin[:4]}",
        name=f"Fund {isin}",
        instrument_type="MUTUALFUND",
        currency="EUR",
        last_price=Decimal(last),
        previous_close=Decimal(prev),
        source="fake",
    )


def _service(db_session, quotes: dict | None = None) -> tuple[MarketQuoteService, FakeProvider]:
    provider = FakeProvider(quotes or {})
    return MarketQuoteService(db_session, providers=[provider]), provider


def test_market_refresh_keeps_completed_quotes_when_a_provider_is_slow(db_session, monkeypatch):
    fast = make_instrument(db_session, "Fast fund", ISIN_A)
    slow = make_instrument(db_session, "Slow fund", ISIN_B)
    service, provider = _service(db_session)
    release = Event()

    def fetch(isin, known_symbol=None):
        if isin == ISIN_B:
            release.wait(timeout=5)
        return _quote(isin)

    provider.fetch_quote = fetch
    monkeypatch.setattr("services.investments.market_quote_service._REFRESH_DEADLINE_SECONDS", 0.5)
    try:
        refreshed = service.get_quotes_for_instruments([slow, fast], refresh=True)
        assert refreshed[slow.id].status == "unavailable"
        assert refreshed[fast.id].last_price == Decimal("110")
        assert service.get_quote_for_instrument(fast).last_price == Decimal("110")
        assert service.get_quote_for_instrument(slow).last_price is None
    finally:
        release.set()


def test_fund_refresh_uses_isin_despite_catalog_ticker_and_keeps_converted_cache(db_session):
    instrument = make_instrument(
        db_session, "Fund", ISIN_C, ticker="VANUIEI", exchange="XNAV", quote_currency="EUR",
    )
    yahoo = YahooMarketProvider()
    nav = replace(_quote(ISIN_C, "10", "9"), currency="USD", price_type="NAV", source="yahoo")
    fx = _quote("USDEUR=X", "0.9")
    service = MarketQuoteService(db_session, providers=[yahoo])
    with patch.object(yahoo, "fetch_quote", autospec=True, side_effect=[nav, fx]) as fetch:
        result = service.get_quote_for_instrument(instrument, force_refresh=True)
        assert fetch.call_args_list[0].args == (ISIN_C,)
        assert fetch.call_args_list[0].kwargs["ticker"] is None
        assert fetch.call_args_list[0].kwargs["exchange"] is None
        assert fetch.call_args_list[1].args == ("USDEUR=X",)
        assert (result.currency, result.last_price, result.previous_close) == ("EUR", Decimal("9"), None)
        assert service.get_quote_for_instrument(instrument) == result
        assert fetch.call_count == 2


def test_bitcoin_refresh_caches_eur_pair_with_legacy_ticker_and_exchange(db_session):
    instrument = make_instrument(
        db_session, "Bitcoin", "BTC", "CRYPTO", ticker="BTC--EUR", exchange="XETR", quote_currency="EUR",
    )
    eulerpool = EulerpoolMarketProvider()
    yahoo = YahooMarketProvider()
    service = MarketQuoteService(db_session, providers=[eulerpool, yahoo])
    chart = {"chart": {"result": [{"meta": {
        "symbol": "BTC-EUR", "instrumentType": "CRYPTOCURRENCY", "currency": "EUR",
        "regularMarketPrice": 40722.81, "regularMarketTime": 1796540000,
    }}]}}

    with patch.object(eulerpool, "_get_json", return_value=None), patch.object(yahoo, "_get_json", return_value=chart) as fetch:
        result = service.get_quote_for_instrument(instrument, force_refresh=True)
        assert (result.symbol, result.currency, result.last_price) == ("BTC-EUR", "EUR", Decimal("40722.81"))
        assert "/chart/BTC-EUR?" in fetch.call_args.args[0]
        assert service.get_quote_for_instrument(instrument) == result
        assert fetch.call_count == 1


def test_fund_nav_requires_matching_isin_and_real_date_to_enter_history(db_session):
    instrument = make_instrument(db_session, "Fund", ISIN_C)
    provider = EulerpoolMarketProvider()
    service = MarketQuoteService(db_session, providers=[provider])
    day = date(2026, 3, 10)
    profile = {"isin": ISIN_C, "name": "Fund", "currency": "EUR", "nav": "74.22"}

    with patch.object(provider, "_get_json", side_effect=[
        {**profile, "isin": ISIN_B, "navDate": day.isoformat()},
        {**profile, "updated_at": day.isoformat()},
        {**profile, "navDate": day.isoformat(), "latestQuotes": "1.25"},
    ]):
        assert service.sync_instrument(instrument.id).last_price is None
        undated = service.sync_instrument(instrument.id)
        assert undated.last_price == Decimal("74.22")
        assert undated.quoted_at is None
        assert service.repository.get_history_for_instruments([instrument.id], day, date.today()) == []
        assert service.sync_instrument(instrument.id).quoted_at == datetime(2026, 3, 10)

    rows = service.daily_closes(instrument.id, day, day)
    assert [(row.price, row.currency) for row in rows] == [(Decimal("74.22"), "EUR")]
    with pytest.raises(ValueError, match="MARKET_LISTING_REQUIRED"):
        service.daily_closes(instrument.id, day, day, refresh=True)


def test_daily_closes_keep_latest_per_utc_day_and_fill_gaps(db_session):
    instrument = make_instrument(
        db_session, "ETF", ISIN_A, "ETF", ticker="ABC", exchange="XETR", quote_currency="EUR",
    )
    provider = EulerpoolMarketProvider()
    service = MarketQuoteService(db_session, providers=[provider])
    start, end = date(2026, 3, 1), date(2026, 3, 3)

    def close(at, price, currency="EUR"):
        return HistoryPoint(datetime.fromisoformat(at), Decimal(price), "EOD", currency)

    latest = close("2026-03-02T00:30:00+02:00", "110")
    earlier = close("2026-03-01T10:00:00", "101")
    with patch.object(provider, "fetch_history", side_effect=[
        [latest, earlier, close("2026-03-02", "900", "USD"), close("2026-04-01", "900")],
        [earlier, close("2026-03-03", "120")],
        None,
    ]) as fetch:
        assert service.daily_closes(instrument.id, start, end) == []
        fetch.assert_not_called()
        rows = service.daily_closes(instrument.id, start, end, refresh=True)
        assert [(row.day, row.price, row.currency) for row in rows] == [(start, Decimal("110"), "EUR")]
        fetch.assert_called_once_with(ISIN_A, start, end, asset_class="ETF", ticker="ABC", exchange="XETR")
        rows = service.daily_closes(instrument.id, start, end, refresh=True)
        assert [(row.day, row.price) for row in rows] == [(start, Decimal("110")), (end, Decimal("120"))]
        with pytest.raises(ValueError, match="MARKET_DATA_ERROR"):
            service.daily_closes(instrument.id, start, end, refresh=True)
        assert len(service.daily_closes(instrument.id, start, end)) == 2
        instrument.exchange = "XLON"
        db_session.commit()
        assert service.daily_closes(instrument.id, start, end) == []
        assert fetch.call_count == 3


def test_quote_refresh_stores_only_verified_series_closes(db_session):
    instrument = make_instrument(
        db_session, "ETF", ISIN_A, "ETF", ticker="ABC", exchange="XETR",
    )
    provider = EulerpoolMarketProvider()
    service = MarketQuoteService(db_session, providers=[provider])
    day = date(2026, 3, 3)
    instant = datetime(2026, 3, 3, 17, tzinfo=timezone.utc)
    quote = dict(
        isin=ISIN_A, symbol="ABC.DE", name="ETF", instrument_type="ETF",
        currency="EUR", last_price=Decimal("100"), previous_close=None,
        quoted_at=instant, price_type="EOD", source="eulerpool",
    )
    with patch.object(provider, "fetch_quote", return_value=ProviderQuote(**quote)):
        service.sync_instrument(instrument.id)
    assert service.daily_closes(instrument.id, day, day) == []

    with patch.object(provider, "fetch_quote", return_value=ProviderQuote(**quote, is_daily_close=True)):
        service.sync_instrument(instrument.id)
        service.sync_instrument(instrument.id)
    rows = service.daily_closes(instrument.id, day, day)
    assert [(row.day, row.price, row.currency) for row in rows] == [(day, Decimal("100"), "EUR")]


@pytest.mark.parametrize(("isin", "ticker", "exchange"), [
    (ISIN_A, None, None),
    ("BTC", "BTC", "XETR"),
    (ISIN_A, ISIN_A, "XETR"),
])
def test_daily_closes_require_listing_and_bounded_interval(db_session, isin, ticker, exchange):
    instrument = make_instrument(db_session, "ETF", isin, "ETF", ticker=ticker, exchange=exchange)
    service, _ = _service(db_session)
    start = date(2026, 3, 1)
    with pytest.raises(ValueError, match="INVALID_DATE_RANGE"):
        service.daily_closes(instrument.id, start, start + timedelta(days=367))
    with pytest.raises(ValueError, match="MARKET_LISTING_REQUIRED"):
        service.daily_closes(instrument.id, start, start)


def _seed_market_quote(db_session, isin: str, last_price: str = "110.0",
                        prev_close: str = "100.0", source: str = "fake") -> MarketQuote:
    """Insert a cached quote directly (no provider call)."""
    row = MarketQuote(
        isin=isin,
        symbol=f"SYM-{isin[:4]}",
        name=f"Fund {isin}",
        instrument_type="ETF",
        currency="EUR",
        last_price=Decimal(last_price),
        previous_close=Decimal(prev_close),
        source=source,
        fetched_at=datetime.utcnow(),
        quoted_at=datetime.utcnow(),
        price_type="EOD",
    )
    db_session.add(row)
    db_session.commit()
    return row


def _instrument(db_session, isin: str | None) -> Instrument:
    """The catalog instrument with that ISIN (created once: the ISIN is unique)."""
    if isin is not None:
        existing = db_session.execute(
            select(Instrument).where(Instrument.isin == isin)
        ).scalars().first()
        if existing is not None:
            return existing
    instrument = Instrument(
        name=f"Fund {isin or 'cash'}",
        asset_class="FUND",
        currency="EUR",
        isin=isin,
    )
    db_session.add(instrument)
    db_session.commit()
    return instrument


def _investment(db_session, isin: str | None, when: date, name: str | None = None) -> Investment:
    """A position of the instrument with that ISIN."""
    from position_helpers import make_position

    return make_position(db_session, _instrument(db_session, isin), when=when, description=name)


def _log(
    db_session,
    investment: Investment,
    when: date,
    quantity: str,
    price: str | None = None,
    action: str = "buy",
) -> None:
    """A movement of the position."""
    from position_helpers import add_movement

    add_movement(db_session, investment, action, when, quantity=quantity, price=price)


class TestGetQuotesCache:
    def test_first_call_returns_unavailable_without_fetch(self, db_session):
        """Without force_refresh the service NEVER calls the provider,
        returning stale/unavailable data instead."""
        service, provider = _service(db_session, {ISIN_A: _quote(ISIN_A)})

        quotes = service.get_quotes([ISIN_A])

        assert provider.calls == [], "no force_refresh → no provider call"
        assert quotes[0].isin == ISIN_A
        assert quotes[0].last_price is None
        assert quotes[0].status == "unavailable"

    def test_force_refresh_fetches_and_caches(self, db_session):
        service, provider = _service(db_session, {ISIN_A: _quote(ISIN_A)})

        quotes = service.get_quotes([ISIN_A], force_refresh=True)

        assert provider.calls == [ISIN_A]
        assert quotes[0].isin == ISIN_A
        assert quotes[0].last_price == Decimal("110.0")
        assert quotes[0].change_abs == Decimal("10.0000")
        assert quotes[0].change_pct == Decimal("10.00")
        assert quotes[0].status == "ok"

        stored = db_session.execute(select(MarketQuote)).scalars().all()
        assert len(stored) == 1
        assert stored[0].isin == ISIN_A
        assert stored[0].source == "fake"

    def test_second_call_within_ttl_uses_cache(self, db_session):
        service, provider = _service(db_session, {ISIN_A: _quote(ISIN_A)})
        service.get_quotes([ISIN_A], force_refresh=True)
        provider.calls.clear()

        service.get_quotes([ISIN_A])

        assert provider.calls == [], "cached data must not hit the provider"

    def test_force_refresh_bypasses_cache(self, db_session):
        service, provider = _service(db_session, {ISIN_A: _quote(ISIN_A)})
        service.get_quotes([ISIN_A], force_refresh=True)
        provider.calls.clear()

        service.get_quotes([ISIN_A], force_refresh=True)

        assert provider.calls == [ISIN_A]

    def test_expired_cache_stays_cached_without_force_refresh(self, db_session):
        """Even stale cached data is NOT refetched without force_refresh."""
        service, provider = _service(db_session, {ISIN_A: _quote(ISIN_A)})
        service.get_quotes([ISIN_A], force_refresh=True)
        provider.calls.clear()
        # Age the cached row beyond the TTL
        row = service.repository.get_by_isin(ISIN_A)
        row.fetched_at = datetime.utcnow() - timedelta(hours=2)
        db_session.commit()

        service.get_quotes([ISIN_A])

        assert provider.calls == [], "stale cache must NOT trigger a fetch"

    def test_isin_normalized_and_deduplicated(self, db_session):
        service, provider = _service(db_session, {ISIN_A: _quote(ISIN_A)})

        quotes = service.get_quotes([ISIN_A.lower(), ISIN_A, f" {ISIN_B} "])

        assert [q.isin for q in quotes] == [ISIN_A, ISIN_B]
        # Without force_refresh no provider calls happen
        assert provider.calls == []

    def test_provider_failure_reports_unavailable(self, db_session):
        service, provider = _service(db_session, {})  # nothing resolvable

        quotes = service.get_quotes([ISIN_A])

        assert quotes[0].status == "unavailable"
        assert quotes[0].last_price is None

    def test_provider_failure_keeps_stale_cache(self, db_session):
        service, provider = _service(db_session, {ISIN_A: _quote(ISIN_A)})
        service.get_quotes([ISIN_A], force_refresh=True)
        provider.quotes = {}  # provider goes dark
        provider.calls.clear()
        row = service.repository.get_by_isin(ISIN_A)
        row.fetched_at = datetime.utcnow() - timedelta(hours=2)
        db_session.commit()

        quotes = service.get_quotes([ISIN_A], force_refresh=True)

        assert provider.calls == [ISIN_A]
        assert quotes[0].status == "stale"
        assert quotes[0].last_price == Decimal("110.0"), "stale data still served"

    def test_second_provider_used_when_first_fails(self, db_session):
        dead = FakeProvider({})
        alive = FakeProvider({ISIN_A: _quote(ISIN_A, last="55.0", prev="50.0")})
        service = MarketQuoteService(db_session, providers=[dead, alive])

        quotes = service.get_quotes([ISIN_A], force_refresh=True)

        assert dead.calls == [ISIN_A]
        assert alive.calls == [ISIN_A]
        assert quotes[0].last_price == Decimal("55.0")


def _instrument_quote(db_session, isin: str, last_price: str, prev_close: str = "100.0") -> None:
    """Cached quote attached to the instrument (what the dashboard reads)."""
    from position_helpers import seed_quote

    instrument = db_session.execute(
        select(Instrument).where(Instrument.isin == isin)
    ).scalars().one()
    seed_quote(db_session, instrument, last_price, prev_close)


class TestDashboard:
    def test_one_entry_per_position_with_totals(self, db_session):
        first = _investment(db_session, ISIN_A, date(2026, 11, 1), name="TR: Real Estate")
        second = _investment(db_session, ISIN_A, date(2026, 11, 10), name="MyI: Real Estate")
        third = _investment(db_session, ISIN_B, date(2026, 11, 15), name="TR: Emerging")
        _log(db_session, first, date(2026, 11, 1), "10", price="100")
        _log(db_session, second, date(2026, 11, 10), "5", price="100")
        _log(db_session, third, date(2026, 11, 15), "1.25", price="200")
        _instrument_quote(db_session, ISIN_A, "107.5", "105.0")
        _instrument_quote(db_session, ISIN_B, "200.0", "200.0")
        service, provider = _service(db_session, {})

        dashboard = service.get_dashboard()

        assert provider.calls == [], "no provider calls on normal dashboard load"
        assert len(dashboard.entries) == 3
        same_isin = [entry for entry in dashboard.entries if entry.isin == ISIN_A]
        assert len(same_isin) == 2, "two positions of the same product stay separate"
        assert sum(entry.total_contributed for entry in same_isin) == Decimal("1500.00")
        assert same_isin[0].change_pct == Decimal("2.38")

        other = next(entry for entry in dashboard.entries if entry.isin == ISIN_B)
        assert other.total_contributed == Decimal("250.00")
        assert other.change_abs == Decimal("0.00000000")

        assert dashboard.total_contributed == Decimal("1750.00")
        assert dashboard.total_market_value == Decimal("1862.50")  # 15 x 107.5 + 250
        assert dashboard.without_isin_count == 0

    def test_soft_deleted_excluded(self, db_session):
        keep = _investment(db_session, ISIN_A, date(2026, 11, 1))
        gone = _investment(db_session, ISIN_B, date(2026, 11, 2))
        gone.deleted_at = datetime.utcnow()
        db_session.commit()
        service, _ = _service(db_session, {})

        dashboard = service.get_dashboard()

        assert [e.investment_id for e in dashboard.entries] == [keep.id]
        assert dashboard.without_isin_count == 0

    def test_unresolvable_instrument_flagged(self, db_session):
        _investment(db_session, ISIN_C, date(2026, 11, 1))
        service, _ = _service(db_session, {})  # provider knows nothing

        dashboard = service.get_dashboard()

        assert dashboard.entries[0].isin == ISIN_C
        assert dashboard.entries[0].quote_status == "unavailable"


class TestDashboardPositions:
    """Units and P/L are the sum of the movements."""

    def test_units_are_the_sum_of_purchases(self, db_session):
        investment = _investment(db_session, ISIN_A, date(2026, 11, 1))
        _log(db_session, investment, date(2026, 11, 1), "10", price="100")
        _log(db_session, investment, date(2026, 11, 10), "2", price="120")
        _log(db_session, investment, date(2026, 11, 11), "3", price="130")
        _instrument_quote(db_session, ISIN_A, "110.0")
        service, _ = _service(db_session, {})

        entry = service.get_dashboard().entries[0]

        assert entry.units == Decimal("15")
        assert entry.contributions == 3
        assert entry.avg_price.quantize(Decimal("0.01")) == Decimal("108.67")
        assert entry.market_value == Decimal("1650.00")  # 15 x 110
        assert entry.valuation_source == "market"
        assert entry.total_contributed == Decimal("1630.00")
        assert entry.total_pl == Decimal("20.00")

    def test_never_moved_is_unknown_not_zero(self, db_session):
        _investment(db_session, ISIN_A, date(2026, 11, 1))
        _instrument_quote(db_session, ISIN_A, "110.0")
        service, _ = _service(db_session, {})

        dashboard = service.get_dashboard()

        entry = dashboard.entries[0]
        assert entry.units is None, "no movements -> unknown position, NOT 0 units"
        assert entry.market_value is None
        assert entry.unrealized_pl is None
        assert dashboard.total_market_value is None
        assert dashboard.total_unrealized_pl is None

    def test_bank_valuation_without_quote(self, db_session):
        investment = _investment(db_session, ISIN_B, date(2026, 11, 1))
        _log(db_session, investment, date(2026, 11, 1), "3", price="80")
        from position_helpers import add_movement

        add_movement(
            db_session, investment, "hold", date(2026, 11, 20),
            quantity="3", price="86.6667", current_value="260.00",
        )
        service, _ = _service(db_session, {})  # no market data at all

        entry = service.get_dashboard().entries[0]

        assert entry.units == Decimal("3")
        assert entry.reported_value == Decimal("260.00")
        assert entry.valuation_source == "bank"
        assert entry.quote_status == "unavailable"

    def test_deleted_movement_ignored(self, db_session):
        investment = _investment(db_session, ISIN_A, date(2026, 11, 1))
        _log(db_session, investment, date(2026, 11, 1), "8", price="100")
        _log(db_session, investment, date(2026, 11, 10), "4", price="100")
        log = db_session.execute(
            select(InvestmentLog).where(InvestmentLog.quantity == Decimal("4"))
        ).scalars().one()
        log.deleted_at = datetime.utcnow()
        db_session.commit()
        service, _ = _service(db_session, {})

        assert service.get_dashboard().entries[0].units == Decimal("8")
