"""Market data provider contract.

Providers fetch quotes (last price, previous close, ...) and historical
series for a security from an external service. They are tried in order by
MarketQuoteService until one returns data, so a second free API can be added
later by implementing this interface and appending it to the providers list.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date as DateType, datetime
from decimal import Decimal
from typing import List, Optional


@dataclass(frozen=True)
class ProviderQuote:
    """Quote returned by a provider for one ISIN."""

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


@dataclass(frozen=True)
class HistoryPoint:
    """One point of a historical quote series."""

    quoted_at: datetime
    price: Decimal
    price_type: Optional[str] = None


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

        Returns normalized results without exposing raw JSON to models.
        """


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
    ) -> Optional[ProviderQuote]:
        """Fetch the current quote for an ISIN.

        `known_symbol` is the provider symbol cached from a previous
        fetch: providers should use it to skip their ISIN->symbol
        resolution step when possible (fewer requests, less throttling).

        Returns None when the provider cannot resolve the ISIN or the
        request fails — never raises, so one bad ISIN does not break the
        whole dashboard refresh.
        """

    def fetch_history(
        self,
        identifier: str,
        start: DateType,
        end: DateType,
        asset_class: Optional[str] = None,
    ) -> Optional[List[HistoryPoint]]:
        """Fetch the historical quote series for an identifier.

        Optional capability: providers without history support keep this
        default and the orchestrator skips them for history requests.
        """
        return None
