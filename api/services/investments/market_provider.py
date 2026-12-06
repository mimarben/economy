"""Market data provider contract.

Providers fetch quotes (last price, previous close, ...) and historical
series for a security from an external service. They are tried in order by
MarketQuoteService until one returns data, so a second free API can be added
later by implementing this interface and appending it to the providers list.
"""
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date as DateType, datetime
from decimal import Decimal
from threading import Lock
from typing import Dict, List, Optional


class RequestThrottle:
    """Space request starts across threads without locking the network call."""

    def __init__(self, interval: float):
        self._interval = interval
        self._lock = Lock()
        self._last_started = 0.0

    def wait(self) -> None:
        with self._lock:
            delay = self._last_started + self._interval - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._last_started = time.monotonic()


@dataclass(frozen=True)
class ProviderQuote:
    """Quote returned by a provider for one instrument."""

    isin: Optional[str]
    symbol: Optional[str]
    name: Optional[str]
    instrument_type: Optional[str]
    currency: Optional[str]
    last_price: Optional[Decimal]
    previous_close: Optional[Decimal]
    quoted_at: Optional[datetime] = None  # when the quote itself was valid (EOD/NAV time)
    price_type: Optional[str] = None  # EOD | DELAYED | REAL_TIME | NAV
    source: str = ""
    is_daily_close: bool = False


@dataclass(frozen=True)
class HistoryPoint:
    """One point of a historical quote series."""

    quoted_at: datetime
    price: Decimal
    price_type: Optional[str] = None
    currency: Optional[str] = None


@dataclass(frozen=True)
class InstrumentSearchResult:
    """Instrument search result from provider search endpoint."""

    isin: str
    symbol: Optional[str]
    name: Optional[str]
    instrument_type: Optional[str]
    currency: Optional[str]
    exchange: Optional[str]
    country: Optional[str]
    provider: str


class SearchProvider(ABC):
    """Interface for instrument search providers."""

    @abstractmethod
    def search_instruments(self, query: str, limit: int = 10) -> List[InstrumentSearchResult]:
        """Search instruments by name, ticker, or ISIN.

        Returns normalized results without exposing raw JSON to clients.
        """


# Market (MIC code) -> suffix the quote providers append to a ticker to name
# one listing (8PSG on XETR -> 8PSG.DE). NASDAQ needs no suffix.
EXCHANGE_SUFFIXES: Dict[str, str] = {
    "XETR": "DE", "XETRA": "DE", "XFRA": "F", "XSWX": "SW", "XVTX": "SW",
    "XLON": "L", "XMIL": "MI", "XMAD": "MC", "XPAR": "PA", "XAMS": "AS",
    "XBRU": "BR", "XLIS": "LS", "XSTO": "ST", "XHEL": "HE", "XCSE": "CO",
    "XOSL": "OL", "XWBO": "VI", "XPRA": "PR", "XWAR": "WA", "XTKS": "T",
    "XTSE": "TO", "XASX": "AX", "XKRX": "KS", "XHKG": "HK", "XSHG": "SS",
    "XSHE": "SZ", "XNSE": "NS", "XBOM": "BO", "XNYS": "ARCX", "ARCX": "ARCX",
    "XNAS": "",
}


def listing_symbol(ticker: Optional[str], exchange: Optional[str]) -> Optional[str]:
    """Provider symbol of one listing: 'TICKER.SUFFIX' (or the bare ticker
    when the market takes no suffix). None when it cannot be built."""
    if not ticker:
        return None
    ticker = ticker.strip().upper()
    if not ticker:
        return None
    if not exchange:
        return ticker
    suffix = EXCHANGE_SUFFIXES.get(exchange.strip().upper())
    if suffix is None:
        return None
    _, dot, supplied_suffix = ticker.rpartition(".")
    if dot and supplied_suffix in EXCHANGE_SUFFIXES.values():
        return ticker if supplied_suffix == suffix else None
    return f"{ticker}.{suffix}" if suffix else ticker


def crypto_pair_symbol(identifier: Optional[str], ticker: Optional[str]) -> Optional[str]:
    """Resolve an explicit crypto pair, including the legacy double dash."""
    identifier = (identifier or "").strip().upper().replace("--", "-")
    pair = (ticker or identifier).strip().upper().replace("--", "-")
    if not re.fullmatch(r"[A-Z0-9]+-[A-Z]{3}", pair):
        return None
    return pair if identifier in {"", pair, pair.split("-")[0]} else None


class MarketDataProvider(ABC):
    """Interface for market data sources (Eulerpool, Yahoo Finance, ...)."""

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Short identifier stored in market_quotes.source."""

    @abstractmethod
    def fetch_quote(
        self,
        isin: str,
        known_symbol: Optional[str] = None,
        asset_class: Optional[str] = None,
        ticker: Optional[str] = None,
        exchange: Optional[str] = None,
    ) -> Optional[ProviderQuote]:
        """Fetch the current quote for an instrument.

        `known_symbol` is the provider symbol cached from a previous
        fetch: providers should use it to skip their ISIN->symbol
        resolution step when possible (fewer requests, less throttling).

        `ticker` and `exchange` (MIC code) name the exact listing the user
        holds. A provider able to quote that listing must quote it and
        nothing else, returning None when it fails: the same ISIN trades in
        several currencies and a quote of another listing is worse than none.

        Returns None when the provider cannot resolve the instrument or the
        request fails — never raises, so one bad ISIN does not break the
        whole dashboard refresh.
        """

    def fetch_history(
        self,
        identifier: str,
        start: DateType,
        end: DateType,
        asset_class: Optional[str] = None,
        ticker: Optional[str] = None,
        exchange: Optional[str] = None,
    ) -> Optional[List[HistoryPoint]]:
        """Fetch the historical quote series for an identifier.

        Optional capability: providers without history support keep this
        default and the orchestrator skips them for history requests.
        """
        return None
