#!/usr/bin/env python3
"""Refresh the market_quotes cache for every active catalog instrument.

Optional. The app never calls the market data provider on its own: quotes are
fetched when the user presses "update". Run this only if a warm cache is
wanted before opening the app, and keep the provider's monthly quota in mind
(each instrument costs 1 request by ticker or 2 by ISIN):

    # crontab -e  (every day at 06:30, Europe/Madrid)
    30 6 * * * cd /srv/economy/api && uv run python scripts/refresh_market_quotes.py

Runs outside FastAPI on purpose: no server needed, one process, one pass.
"""
import sys
from pathlib import Path

# Allow `uv run python scripts/refresh_market_quotes.py` from api/
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from db.database import SessionFactory  # noqa: E402
from services.investments.market_quote_service import MarketQuoteService  # noqa: E402
from services.logs.logger_service import setup_logger  # noqa: E402

logger = setup_logger("refresh_market_quotes")


def main() -> int:
    db = SessionFactory()
    try:
        quotes = MarketQuoteService(db).sync_all(force_refresh=True)
        if not quotes:
            logger.info("No instruments to refresh")
            return 0

        ok = sum(1 for q in quotes if q.status == "ok")
        stale = sum(1 for q in quotes if q.status == "stale")
        unavailable = sum(1 for q in quotes if q.status == "unavailable")
        logger.info(
            "Done: %d ok, %d stale, %d unavailable (of %d)",
            ok, stale, unavailable, len(quotes),
        )
        for quote in quotes:
            if quote.status != "ok":
                logger.warning("  instrument %s -> %s", quote.instrument_id, quote.status)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
