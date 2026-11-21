"""Repository for the market-quote cache and append-only history."""
from datetime import datetime
from typing import Iterable, List, Optional

from sqlalchemy import select

from models import MarketQuote, MarketQuoteHistory
from repositories.core.base_repository import BaseRepository


class MarketQuoteRepository(BaseRepository[MarketQuote]):
    def __init__(self, db):
        super().__init__(db, MarketQuote)

    def get_by_isin(self, isin: str | None) -> Optional[MarketQuote]:
        if not isin:
            return None
        return self.db.execute(
            self._base_query().where(MarketQuote.isin == isin)
        ).scalars().one_or_none()

    def get_by_isins(self, isins: Iterable[str]) -> List[MarketQuote]:
        values = list(isins)
        if not values:
            return []
        return list(self.db.execute(
            self._base_query().where(MarketQuote.isin.in_(values))
        ).scalars())

    def get_by_instrument_id(self, instrument_id: int) -> Optional[MarketQuote]:
        return self.db.execute(
            self._base_query().where(MarketQuote.instrument_id == instrument_id)
        ).scalars().one_or_none()

    def upsert(self, quote: MarketQuote) -> MarketQuote:
        """Insert or update by instrument, falling back to legacy ISIN rows."""
        existing = (
            self.get_by_instrument_id(quote.instrument_id)
            if quote.instrument_id is not None
            else self.get_by_isin(quote.isin)
        )
        if existing is None and quote.instrument_id is not None and quote.isin:
            existing = self.get_by_isin(quote.isin)

        if existing is None:
            existing = self.create(quote)
        else:
            existing.instrument_id = quote.instrument_id
            existing.isin = quote.isin
            existing.symbol = quote.symbol
            existing.name = quote.name
            existing.instrument_type = quote.instrument_type
            existing.currency = quote.currency
            existing.last_price = quote.last_price
            existing.previous_close = quote.previous_close
            existing.source = quote.source
            existing.fetched_at = quote.fetched_at
            existing.quoted_at = quote.quoted_at
            existing.price_type = quote.price_type
            self.db.flush()

        if existing.last_price is not None:
            self._append_history(existing)
        return existing

    def _append_history(self, quote: MarketQuote) -> None:
        if quote.instrument_id is None:
            return
        quoted_at = quote.quoted_at or datetime.utcnow()
        duplicate = self.db.execute(
            select(MarketQuoteHistory).where(
                MarketQuoteHistory.instrument_id == quote.instrument_id,
                MarketQuoteHistory.quoted_at == quoted_at,
                MarketQuoteHistory.source == quote.source,
                MarketQuoteHistory.price_type == quote.price_type,
                MarketQuoteHistory.currency == quote.currency,
            )
        ).scalars().one_or_none()
        if duplicate is not None:
            return
        self.db.add(MarketQuoteHistory(
            instrument_id=quote.instrument_id,
            price=quote.last_price,
            quoted_at=quoted_at,
            price_type=quote.price_type,
            source=quote.source,
            currency=quote.currency,
        ))
        self.db.flush()

    @staticmethod
    def infer_asset_class(instrument_type: Optional[str]) -> str:
        if not instrument_type:
            return "OTHER"
        normalized = instrument_type.lower()
        if "etf" in normalized:
            return "ETF"
        if "fund" in normalized or "mutual" in normalized:
            return "FUND"
        if "stock" in normalized or "equity" in normalized:
            return "STOCK"
        if "crypto" in normalized:
            return "CRYPTO"
        if "bond" in normalized:
            return "BOND"
        return "OTHER"
