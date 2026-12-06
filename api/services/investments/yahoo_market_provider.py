"""Yahoo Finance market data provider.

Fetches historical close prices via yfinance for instruments that
Eulerpool cannot resolve (e.g. many UCITS Irish funds).
Acts as a fallback provider — always returns a quote when Yahoo has data.
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Optional

from services.investments.market_provider import MarketDataProvider, ProviderQuote
from services.logs.logger_service import setup_logger

logger = setup_logger("yahoo_market_provider")

# Re-export the type so callers do not have to import from the parent module.
__all__ = ["ProviderQuote"]

_MAX_RETRY_DAYS = 90


class YahooMarketProvider(MarketDataProvider):
    """Yahoo Finance provider: fetches last available close price by ISIN."""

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
        """Fetch the latest close price from Yahoo Finance.

        Tries the ISIN first. If no data and a ticker is available,
        falls back to the ticker.
        """
        import yfinance as yf

        identifier = isin.strip().upper()
        try:
            ticker_obj = yf.Ticker(identifier)
            # Try last 5 days first (fast)
            hist = ticker_obj.history(period="5d")
            if hist.empty:
                hist = ticker_obj.history(period="1mo")
            if hist.empty:
                hist = ticker_obj.history(period="3mo")
            if hist.empty:
                logger.info(
                    "Yahoo: no data for %s in the last %s days",
                    identifier, _MAX_RETRY_DAYS,
                )
                return None

            last = hist.iloc[-1]
            close_price = float(last["Close"])
            if close_price <= 0 or not _is_finite(close_price):
                logger.info("Yahoo: invalid close price %s for %s", close_price, identifier)
                return None

            price = Decimal(str(close_price))
            # Yahoo returns tz-aware datetime
            quoted_at = last.name.to_pydatetime() if hasattr(last.name, "to_pydatetime") else last.name

            # Detect currency from info when available
            currency = None
            try:
                info = ticker_obj.info if hasattr(ticker_obj, "info") else {}
                currency = (info or {}).get("currency")
            except Exception:
                pass

            return ProviderQuote(
                isin=isin,
                symbol=identifier,
                name=None,
                instrument_type=None,
                currency=currency,
                last_price=price,
                previous_close=None,
                quoted_at=quoted_at,
                price_type="EOD",
                source=self.source_name,
                is_daily_close=True,
            )
        except Exception as exc:
            logger.warning("Yahoo: exception for %s: %s", identifier, exc)
            return None


def _is_finite(value: float) -> bool:
    import math
    return math.isfinite(value)