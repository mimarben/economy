"""Yahoo Finance market data provider using public search and chart endpoints."""
import json
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from services.investments.market_provider import (
    HistoryPoint,
    MarketDataProvider,
    ProviderQuote,
    RequestThrottle,
    crypto_pair_symbol,
    listing_symbol,
)
from services.logs.logger_service import setup_logger

logger = setup_logger("yahoo_market_provider")
__all__ = ["ProviderQuote"]

_QUERY1 = "https://query1.finance.yahoo.com"
_THROTTLE = RequestThrottle(0.25)
_REQUEST_TIMEOUT_SECONDS = 5
_SUPPORTED_TYPES = {"ETF", "MUTUALFUND", "EQUITY", "STOCK", "CRYPTOCURRENCY", "CRYPTO"}


def _mirror_url(url: str) -> str:
    if "query2.finance.yahoo.com" in url:
        return url.replace("query2.finance.yahoo.com", "query1.finance.yahoo.com")
    if "query1.finance.yahoo.com" in url:
        return url.replace("query1.finance.yahoo.com", "query2.finance.yahoo.com")
    return url


def _decimal(value) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _listing_hint_matches(listing: str, candidate: str) -> bool:
    """Best-effort fallback for stale/abbreviated ticker metadata."""
    listing_base = listing.rsplit(".", 1)[0].lower()
    candidate_base = candidate.rsplit(".", 1)[0].lower()
    if listing_base == candidate_base:
        return True
    if listing_base in candidate_base or candidate_base in listing_base:
        return True
    listing_digits = "".join(character for character in listing_base if character.isdigit())
    candidate_digits = "".join(character for character in candidate_base if character.isdigit())
    return bool(listing_digits and listing_digits == candidate_digits)


class YahooMarketProvider(MarketDataProvider):
    """Resolves fund ISINs via Yahoo search, then reads chart data."""

    @property
    def source_name(self) -> str:
        return "yahoo"

    def fetch_quote(
        self,
        isin: str,
        known_symbol: Optional[str] = None,
        asset_class: Optional[str] = None,
        ticker: Optional[str] = None,
        exchange: Optional[str] = None,
    ) -> Optional[ProviderQuote]:
        isin_upper = (isin or "").strip().upper()
        if (asset_class or "").upper() == "CRYPTO" and (pair := crypto_pair_symbol(isin_upper, ticker)):
            quote = self._quote_chart(pair, isin_upper)
            if (
                quote and quote.currency == pair.rsplit("-", 1)[1]
                and quote.instrument_type in {"CRYPTO", "CRYPTOCURRENCY"}
            ):
                return quote
            return None
        is_fund = (asset_class or "").upper() in {"FUND", "MUTUALFUND"}
        listing = None
        if ticker and ticker.strip():
            listing = listing_symbol(ticker, exchange)
            if listing is None:
                logger.info("Yahoo: unknown market %s for ticker %s", exchange, ticker)
                return None

        if known_symbol:
            quote = self._quote_chart(known_symbol, isin_upper)
            if quote and (not is_fund or quote.instrument_type == "MUTUALFUND"):
                return quote

        # Yahoo can return only exchange listings for the same ISIN depending on the search locale.
        locales = (("US", "en-US"), ("GB", "en-GB")) if is_fund else ((None, None),)
        for region, language in locales:
            quote = self._resolve_quote(isin_upper, listing, is_fund, region, language)
            if quote is not None:
                return quote
        return None

    def _resolve_quote(
        self, isin: str, listing: Optional[str], is_fund: bool,
        region: Optional[str], language: Optional[str],
    ) -> Optional[ProviderQuote]:
        search_payload = self._search(isin, region, language)
        quotes = search_payload.get("quotes") if isinstance(search_payload, dict) else None
        if not isinstance(quotes, list):
            return None

        candidates = []
        for item in quotes:
            if not isinstance(item, dict):
                continue
            quote_type = str(item.get("quoteType") or item.get("type") or "").upper()
            if quote_type and quote_type not in _SUPPORTED_TYPES:
                continue
            if is_fund and quote_type != "MUTUALFUND":
                continue
            if not is_fund and listing is not None and quote_type == "MUTUALFUND":
                continue
            symbol = item.get("symbol")
            if not symbol:
                continue
            candidates.append((item, quote_type, symbol))

        exact_matches = []
        for item, quote_type, symbol in candidates:
            item_isin = str(item.get("isin") or "").upper()
            if item_isin and item_isin != isin:
                continue
            if listing:
                if symbol.upper() == listing.upper() and item_isin:
                    exact_matches.append((item, quote_type, symbol))
                continue
            exact_matches.append((item, quote_type, symbol))

        if listing and exact_matches:
            candidates = exact_matches
        elif listing:
            # A listing is required only when Yahoo finds multiple listings.
            if len(candidates) != 1:
                return None
            candidate_symbol = candidates[0][2]
            if not _listing_hint_matches(listing, candidate_symbol):
                return None
        else:
            candidates = exact_matches

        for item, quote_type, symbol in candidates:
            item_isin = str(item.get("isin") or "").upper()
            if item_isin and item_isin != isin:
                continue
            quote = self._quote_chart(symbol, isin)
            if quote and (not is_fund or quote.instrument_type == "MUTUALFUND"):
                return replace(
                    quote,
                    name=item.get("longname") or item.get("shortname") or quote.name,
                    instrument_type=item.get("quoteType") or quote.instrument_type,
                )
        return None

    def fetch_history(
        self,
        identifier: str,
        start,
        end,
        asset_class: Optional[str] = None,
        ticker: Optional[str] = None,
        exchange: Optional[str] = None,
    ):
        listing = listing_symbol(ticker, exchange) if ticker and exchange else None
        symbol = listing or (identifier.strip().upper() if identifier else "")
        if not symbol:
            return None
        url = f"{_QUERY1}/v8/finance/chart/{symbol}?period1={int(datetime.combine(start, datetime.min.time(), tzinfo=UTC).timestamp())}&period2={int(datetime.combine(end, datetime.max.time(), tzinfo=UTC).timestamp())}&interval=1d&events=history"
        payload = self._get_json(url)
        result = self._chart_result(payload)
        if result is None:
            return None
        timestamps = result.get("timestamp") or []
        quote = (result.get("indicators") or {}).get("quote") or []
        closes = (quote[0].get("close") or []) if quote else []
        currency = (result.get("meta") or {}).get("currency")
        points = []
        for timestamp, close in zip(timestamps, closes):
            price = _decimal(close)
            if price is None or price <= 0:
                continue
            points.append(HistoryPoint(
                quoted_at=datetime.fromtimestamp(timestamp, tz=UTC),
                price=price,
                price_type="EOD",
                currency=currency,
            ))
        return points or None

    def _search(self, query: str, region: Optional[str] = None, language: Optional[str] = None):
        params = {"q": query, "quotesCount": 10, "newsCount": 0, "enableFuzzyQuery": "false"}
        if region and language:
            params.update({"region": region, "lang": language})
        return self._get_json(f"{_QUERY1}/v1/finance/search?{urlencode(params)}")

    def _quote_chart(self, symbol: str, isin: str) -> Optional[ProviderQuote]:
        url = f"{_QUERY1}/v8/finance/chart/{symbol}?range=5d&interval=1d"
        payload = self._get_json(url)
        result = self._chart_result(payload)
        if result is None:
            return None
        meta = result.get("meta") or {}
        price = _decimal(meta.get("regularMarketPrice") or meta.get("previousClose"))
        if price is None or price <= 0:
            return None
        quoted_at = None
        market_time = meta.get("regularMarketTime")
        if market_time:
            try:
                quoted_at = datetime.fromtimestamp(int(market_time), tz=UTC)
            except (TypeError, ValueError, OverflowError):
                quoted_at = None
        return ProviderQuote(
            isin=isin,
            symbol=symbol,
            name=meta.get("longName") or meta.get("shortName"),
            instrument_type=meta.get("instrumentType"),
            currency=meta.get("currency"),
            last_price=price,
            previous_close=_decimal(meta.get("chartPreviousClose")),
            quoted_at=quoted_at,
            price_type="NAV" if meta.get("instrumentType") == "MUTUALFUND" else "EOD",
            source=self.source_name,
            is_daily_close=True,
        )

    @staticmethod
    def _chart_result(payload):
        if not isinstance(payload, dict):
            return None
        chart = payload.get("chart")
        if not isinstance(chart, dict):
            return None
        result = chart.get("result")
        if not isinstance(result, list) or not result:
            return None
        return result[0] if isinstance(result[0], dict) else None

    def _get_json(self, url: str, timeout: float = _REQUEST_TIMEOUT_SECONDS):
        for endpoint in (url, _mirror_url(url)):
            try:
                return self._open_json(endpoint, timeout)
            except HTTPError as error:
                logger.warning("Yahoo HTTP error: status=%d", error.code)
                if error.code != 429 and not 500 <= error.code < 600:
                    break
            except (URLError, TimeoutError) as error:
                logger.warning("Yahoo transport failed: %s", error)
            except (json.JSONDecodeError, ValueError) as error:
                logger.warning("Yahoo returned an invalid response: %s", error)
                break
        return None

    def _open_json(self, url: str, timeout: float = _REQUEST_TIMEOUT_SECONDS):
        _THROTTLE.wait()
        request = Request(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
        )
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
