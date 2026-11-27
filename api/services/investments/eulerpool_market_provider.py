"""Eulerpool market data provider.

Endpoint shapes verified against the official docs (2026-11-21):
- Base URL from EULERPOOL_API_URL (default https://api.eulerpool.com), version 1.
- Auth: `Authorization: Bearer <key>` header (or ?token=; we use the header so
  the key never lands in URLs or logs).
- Identifiers go in the PATH: /api/1/equity/profile/{identifier},
  /api/1/etf/quotes/{identifier}, ... where identifier may be an ISIN,
  ticker, CUSIP, SEDOL or WKN.
- Profiles (/equity/profile, /etf/profile) carry NO price: prices come from
  the quotes endpoints (/equity/quotes, /etf/quotes, /crypto/quotes return a
  time series with startdate/enddate in ms since epoch) or the latest-quote
  endpoints (/market/quotes/latest by tickers, /market/quotes/bulk by ISINs).

Quote series parsing is tolerant because the exact item shape may vary per
endpoint; if Phase-0 live probes pin the exact JSON, narrow the parsers then.
"""
import json
import logging
import time
from dataclasses import dataclass
from datetime import date as DateType, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, List, Optional, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from config import Config

from services.investments.market_provider import (
    HistoryPoint,
    InstrumentSearchResult,
    MarketDataProvider,
    ProviderQuote,
    SearchProvider,
)
from services.logs.logger_service import setup_logger

logger = setup_logger("eulerpool_market_provider")

_BASE_URL = "https://api.eulerpool.com"
_API_VERSION = "1"
_EQUITY_PROFILE_ENDPOINT = "/api/{version}/equity/profile/{identifier}"
_EQUITY_QUOTES_ENDPOINT = "/api/{version}/equity/quotes/{identifier}"
_ETF_QUOTES_ENDPOINT = "/api/{version}/etf/quotes/{identifier}"
_ETF_PROFILE_ENDPOINT = "/api/{version}/etf/profile/{identifier}"
_CRYPTO_QUOTES_ENDPOINT = "/api/{version}/crypto/quotes/{identifier}"
_CRYPTO_PROFILE_ENDPOINT = "/api/{version}/crypto/profile/{identifier}"
_FUND_PROFILE_ENDPOINT = "/api/{version}/mutual-fund/profile/{identifier}"
_SEARCH_ENDPOINT = "/api/{version}/equity/search"

# Throttle: Eulerpool free tier allows ~3.8 req/s (100k/month).
_MIN_REQUEST_INTERVAL_SECONDS = 0.3


@dataclass(frozen=True)
class _Profile:
    """Normalized profile fields."""
    isin: Optional[str]
    ticker: Optional[str]
    name: Optional[str]
    currency: Optional[str]
    instrument_type: Optional[str]
    last_price: Optional[Decimal] = None


class EulerpoolMarketProvider(MarketDataProvider, SearchProvider):
    """Primary market data provider (Yahoo Finance stays as fallback)."""

    def __init__(self):
        self._api_url = Config.EULERPOOL_API_URL.rstrip("/")
        self._api_key = Config.EULERPOOL_API_KEY
        self._last_request_at = 0.0

    @property
    def source_name(self) -> str:
        return "eulerpool"

    # ======================
    # MarketDataProvider
    # ======================

    def fetch_quote(
        self,
        isin: str,
        known_symbol: Optional[str] = None,
        asset_class: Optional[str] = None,
    ) -> Optional[ProviderQuote]:
        """Fetch the latest documented price for one instrument identifier."""
        # For BTC, ETH etc. we need the EUR pair so the dashboard prices in EUR
        isin_upper = isin.upper()
        currency_pair = self._currency_for_identifier(isin_upper)
        identifier = currency_pair or isin_upper

        endpoints = self._quote_endpoints(asset_class)
        if not endpoints:
            logger.info(
                "Eulerpool has no documented price endpoint for asset class %s",
                asset_class,
            )
        for endpoint in endpoints:
            window_start = _to_epoch_ms(datetime.now(timezone.utc) - timedelta(days=10))
            window_end = _to_epoch_ms(datetime.now(timezone.utc))
            url = self._append_params(
                self._build_url(endpoint, identifier=identifier),
                {"startdate": str(window_start), "enddate": str(window_end)},
            )
            payload = self._get_json(url)
            points = parse_quote_series(payload)
            if len(points) >= 1:
                last = points[-1]
                previous = points[-2].price if len(points) >= 2 else None
                profile = self._resolve_profile(identifier, asset_class)
                return ProviderQuote(
                    isin=isin,
                    symbol=profile.ticker if profile else known_symbol,
                    name=profile.name if profile else None,
                    instrument_type=profile.instrument_type if profile else None,
                    currency=profile.currency if profile else None,
                    last_price=last.price,
                    previous_close=previous,
                    quoted_at=last.quoted_at,
                    price_type=last.price_type or "EOD",
                    source=self.source_name,
                )
            inline_quote = parse_inline_quote(payload)
            if inline_quote is not None:
                return inline_quote

        profile = self._resolve_profile(identifier, asset_class)
        if profile is not None:
            profile_quote = self._quote_from_profile(profile)
            if profile_quote is not None:
                return profile_quote
        logger.info("Eulerpool could not resolve identifier %s", _mask_isin(isin))
        return None

    def fetch_history(
        self,
        identifier: str,
        start: DateType,
        end: DateType,
        asset_class: Optional[str] = None,
    ) -> Optional[List[HistoryPoint]]:
        """Historical quote series for an identifier (ISIN or ticker)."""
        endpoints = self._quote_endpoints(asset_class)
        if not endpoints:
            return None
        params = {
            "startdate": str(_to_epoch_ms(datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc))),
            "enddate": str(_to_epoch_ms(datetime.combine(end, datetime.max.time(), tzinfo=timezone.utc))),
        }
        for endpoint in endpoints:
            payload = self._get_json(
                self._append_params(
                    self._build_url(endpoint, identifier=identifier), params
                )
            )
            points = parse_quote_series(payload)
            if points:
                return points
        return None

    # ======================
    # SearchProvider
    # ======================

    def search_instruments(self, query: str, limit: int = 10) -> List[InstrumentSearchResult]:
        if not query or not query.strip():
            return []
        url = self._append_params(
            self._build_url(_SEARCH_ENDPOINT),
            {"q": query.strip()[:100], "limit": str(limit)},
        )
        payload = self._get_json(url)
        items: Sequence[Any]
        if isinstance(payload, dict):
            items = payload.get("results") or payload.get("data") or []
        elif isinstance(payload, list):
            items = payload
        else:
            return []
        if isinstance(items, dict):
            items = [items]
        results = []
        for item in items:
            if not isinstance(item, dict):
                continue
            identifier = item.get("isin") or item.get("ticker") or item.get("symbol")
            if not identifier:
                continue
            results.append(InstrumentSearchResult(
                isin=item.get("isin") or "",
                symbol=item.get("ticker") or item.get("symbol"),
                name=item.get("name"),
                instrument_type=normalize_instrument_type(item.get("type") or item.get("quoteType")),
                currency=item.get("currency"),
                exchange=item.get("exchange") or item.get("exchangeName"),
                country=item.get("country"),
                provider=self.source_name,
            ))
        return results[:limit]

    # ======================
    # INTERNALS
    # ======================

    def _resolve_profile(
        self, identifier: str, asset_class: Optional[str]
    ) -> Optional[_Profile]:
        """Best-effort profile lookup for display metadata."""
        endpoint = self._profile_endpoint(asset_class)
        if endpoint is None:
            return None
        payload = self._get_json(
            self._build_url(endpoint, identifier=identifier.upper())
        )
        if not isinstance(payload, dict):
            return None
        name = payload.get("name")
        if not name:
            return None
        return _Profile(
            isin=payload.get("isin"),
            ticker=(
                payload.get("ticker")
                or payload.get("symbol")
                or payload.get("identifier")
            ),
            name=name,
            currency=payload.get("currency"),
            instrument_type=normalize_instrument_type(
                payload.get("type") or payload.get("quoteType") or asset_class
            ),
            last_price=_to_decimal(
                payload.get("latestQuotes")
                or payload.get("nav")
                or payload.get("currentQuote")
            ),
        )

    @staticmethod
    def _quote_endpoints(asset_class: Optional[str]) -> tuple[str, ...]:
        normalized = (asset_class or "").upper()
        if normalized == "ETF":
            return (_ETF_QUOTES_ENDPOINT,)
        if normalized in {"STOCK", "EQUITY"}:
            return (_EQUITY_QUOTES_ENDPOINT,)
        if normalized == "CRYPTO":
            return (_CRYPTO_QUOTES_ENDPOINT,)
        if normalized in {"BOND"}:
            return ()
        if normalized in {"FUND", "MUTUALFUND"}:
            return ()
        if not normalized:
            return (
                _EQUITY_QUOTES_ENDPOINT,
                _ETF_QUOTES_ENDPOINT,
                _CRYPTO_QUOTES_ENDPOINT,
            )
        return ()

    @staticmethod
    def _currency_for_identifier(identifier: str) -> Optional[str]:
        """Return the target currency override for known identifiers.
        
        Crypto identifiers like 'BTC' return prices in USD from the equity
        endpoint but the dashboard expects EUR. For crypto assets we look up
        the EUR pair when available.
        """
        crypto_eur_pairs = {
            "BTC": "BTC-EUR",
            "ETH": "ETH-EUR",
        }
        return crypto_eur_pairs.get(identifier.upper())

    @staticmethod
    def _profile_endpoint(asset_class: Optional[str]) -> Optional[str]:
        endpoints = {
            "ETF": _ETF_PROFILE_ENDPOINT,
            "STOCK": _EQUITY_PROFILE_ENDPOINT,
            "EQUITY": _EQUITY_PROFILE_ENDPOINT,
            "CRYPTO": _CRYPTO_PROFILE_ENDPOINT,
            "FUND": _FUND_PROFILE_ENDPOINT,
            "MUTUALFUND": _FUND_PROFILE_ENDPOINT,
        }
        return endpoints.get((asset_class or "").upper())

    @staticmethod
    def _quote_from_profile(profile: _Profile) -> Optional[ProviderQuote]:
        if profile.last_price is None:
            return None
        return ProviderQuote(
            isin=profile.isin or profile.ticker or "",
            symbol=profile.ticker,
            name=profile.name,
            instrument_type=profile.instrument_type,
            currency=profile.currency,
            last_price=profile.last_price,
            previous_close=None,
            quoted_at=datetime.utcnow(),
            price_type="EOD",
            source="eulerpool",
        )

    def _build_url(self, endpoint_template: str, identifier: Optional[str] = None) -> str:
        endpoint = endpoint_template.format(
            version=_API_VERSION,
            identifier=identifier or "",
        )
        return f"{self._api_url}{endpoint}"

    def _get_json(self, url: str, params: Optional[dict[str, Any]] = None) -> Optional[Any]:
        """GET a JSON document; returns None on any transport/parse error."""
        if params:
            url = f"{url}?{urlencode(params)}"
        timeout = getattr(Config, "MARKET_DATA_TIMEOUT_SECONDS", 10)
        try:
            return self._open_json(url, timeout)
        except HTTPError as error:
            if error.code == 404:
                logger.info("Eulerpool 404 for %s", _mask_url(url))
            else:
                logger.warning("Eulerpool HTTP error for %s: status=%d", _mask_url(url), error.code)
            return None
        except (URLError, TimeoutError, json.JSONDecodeError, ValueError) as error:
            logger.warning("Eulerpool request failed for %s: %s", _mask_url(url), error)
            return None

    @staticmethod
    def _append_params(url: str, params: dict[str, Any]) -> str:
        return f"{url}?{urlencode(params)}"

    def _open_json(self, url: str, timeout: Optional[float] = None) -> Any:
        """Single throttled GET that raises transport errors to the caller."""
        self._throttle()
        request = Request(
            url,
            headers={
                "User-Agent": "EconomyApp/1.0",
                "Accept": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
        )
        timeout = timeout or getattr(Config, "MARKET_DATA_TIMEOUT_SECONDS", 10)
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    @staticmethod
    def _normalize_instrument_type(raw_type: Optional[str], _source: str) -> Optional[str]:
        return normalize_instrument_type(raw_type)

    def _throttle(self) -> None:
        now = time.monotonic()
        wait = self._last_request_at + _MIN_REQUEST_INTERVAL_SECONDS - now
        if wait > 0:
            time.sleep(wait)
        self._last_request_at = time.monotonic()


# ======================
# Parsing helpers (module-level so tests can exercise them directly)
# ======================

def normalize_instrument_type(raw_type: Optional[str]) -> Optional[str]:
    if not raw_type:
        return None
    raw = raw_type.upper()
    type_map = {
        "EQUITY": "STOCK",
        "ETF": "ETF",
        "MUTUALFUND": "FUND",
        "MUTUAL_FUND": "FUND",
        "FUND": "FUND",
        "CRYPTOCURRENCY": "CRYPTO",
        "CRYPTO": "CRYPTO",
        "BOND": "BOND",
        "INDEX": "OTHER",
    }
    return type_map.get(raw, raw)


def parse_inline_quote(payload: Any) -> Optional[ProviderQuote]:
    """Parse profile-like legacy responses that already include a quote."""
    if not isinstance(payload, dict):
        return None
    price = _to_decimal(
        payload.get("latestQuotes")
        or payload.get("currentQuote")
        or payload.get("lastQuote")
        or payload.get("price")
        or payload.get("nav")
    )
    if price is None:
        return None
    return ProviderQuote(
        isin=payload.get("isin"),
        symbol=payload.get("ticker") or payload.get("symbol"),
        name=payload.get("name"),
        instrument_type=normalize_instrument_type(
            payload.get("type") or payload.get("quoteType")
        ),
        currency=payload.get("currency"),
        last_price=price,
        previous_close=_to_decimal(
            payload.get("previousClose") or payload.get("previousDayQuote")
        ),
        quoted_at=_parse_timestamp(payload.get("timestamp") or payload.get("updated_at")),
        price_type="EOD",
        source="eulerpool",
    )


def parse_quote_series(payload: Any) -> List[HistoryPoint]:
    """Tolerant parser for Eulerpool quote series.

    Accepted shapes (narrows once live probes pin the exact JSON):
    - list of [ts_ms, close] pairs (or [ts, open, high, low, close, volume])
    - list of dicts with any of: date/ts/timestamp/time + close/price/nav/adjClose
    - {"quotes": [...]} / {"data": [...]} wrappers
    """
    if isinstance(payload, dict):
        for key in ("quotes", "data", "results", "items"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
        else:
            return []
    if not isinstance(payload, list):
        return []

    points: List[HistoryPoint] = []
    for item in payload:
        point = _parse_point(item)
        if point is not None:
            points.append(point)
    points.sort(key=lambda p: p.quoted_at)
    return points


def _parse_point(item: Any) -> Optional[HistoryPoint]:
    if isinstance(item, (list, tuple)):
        if len(item) < 2:
            return None
        quoted_at = _parse_timestamp(item[0])
        price = _to_decimal(item[1] if len(item) == 2 else item[-2])
        if quoted_at is None or price is None:
            return None
        return HistoryPoint(quoted_at=quoted_at, price=price, price_type="EOD")
    if isinstance(item, dict):
        quoted_at = None
        for key in ("date", "ts", "timestamp", "time", "quotedAt"):
            quoted_at = _parse_timestamp(item.get(key))
            if quoted_at is not None:
                break
        price = None
        for key in ("close", "price", "nav", "adjClose", "adj_close", "last"):
            price = _to_decimal(item.get(key))
            if price is not None:
                break
        if quoted_at is None or price is None:
            return None
        return HistoryPoint(quoted_at=quoted_at, price=price, price_type="EOD")
    return None


def _parse_timestamp(raw: Any) -> Optional[datetime]:
    if raw is None:
        return None
    try:
        if isinstance(raw, (int, float)):
            value = float(raw)
            # ms vs seconds heuristic
            if value > 1e12:
                value /= 1000.0
            return datetime.fromtimestamp(value, tz=timezone.utc).replace(tzinfo=None)
        if isinstance(raw, str):
            text = raw.strip()
            if text.isdigit():
                return _parse_timestamp(int(text))
            for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
                try:
                    return datetime.strptime(text[:26], fmt).replace(tzinfo=None)
                except ValueError:
                    continue
    except (ValueError, OSError, OverflowError):
        return None
    return None


def _to_epoch_ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def _to_decimal(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError):
        return None


def _mask_isin(isin: str) -> str:
    if not isin or len(isin) < 8:
        return "****"
    return f"{isin[:4]}****{isin[-4:]}"


def _mask_url(url: str) -> str:
    return _mask_api_key(url)


def _mask_api_key(url: str) -> str:
    parsed = urlsplit(url)
    params = [
        (name, "****" if name.lower() == "token" else value)
        for name, value in parse_qsl(parsed.query, keep_blank_values=True)
    ]
    query = urlencode(params)
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, query, parsed.fragment))
