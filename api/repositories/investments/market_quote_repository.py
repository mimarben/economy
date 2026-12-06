"""Repository for the market-quote cache and append-only history."""
from datetime import date as DateType, datetime
from decimal import Decimal
from typing import Iterable, List, Optional

from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from models import MarketQuote, MarketQuoteHistory
from models.investments.market_quote_history_model import MarketDailyClose
from repositories.core.base_repository import BaseRepository


class MarketQuoteRepository(BaseRepository[MarketQuote]):
    def __init__(self, db):
        super().__init__(db, MarketQuote)

    def get_daily_closes(
        self, instrument_id: int, listing: str, start: DateType, end: DateType,
    ) -> List[MarketDailyClose]:
        return list(self.db.scalars(
            select(MarketDailyClose).where(
                MarketDailyClose.instrument_id == instrument_id,
                MarketDailyClose.listing == listing,
                MarketDailyClose.day.between(start, end),
            ).order_by(MarketDailyClose.day)
        ))

    def get_closes_for_series(
        self, series: set[tuple[int, str]], start: DateType, end: DateType,
    ) -> list[MarketDailyClose]:
        if not series:
            return []
        stmt = select(MarketDailyClose).where(
            tuple_(MarketDailyClose.instrument_id, MarketDailyClose.listing).in_(series),
            MarketDailyClose.day.between(start, end),
        )
        return list(self.db.scalars(stmt))

    def upsert_daily_closes(self, rows: list[MarketDailyClose]) -> None:
        if not rows:
            return
        insert = sqlite_insert if self.db.get_bind().dialect.name == "sqlite" else pg_insert
        statement = insert(MarketDailyClose).values([
            dict(instrument_id=row.instrument_id, listing=row.listing, day=row.day,
                 quoted_at=row.quoted_at, price=row.price, currency=row.currency)
            for row in rows
        ])
        self.db.execute(statement.on_conflict_do_update(
            index_elements=[MarketDailyClose.instrument_id, MarketDailyClose.listing, MarketDailyClose.day],
            set_=dict(quoted_at=statement.excluded.quoted_at, price=statement.excluded.price,
                      currency=statement.excluded.currency),
            where=statement.excluded.quoted_at >= MarketDailyClose.quoted_at,
        ))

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

    def get_existing_by_instrument_id(self, instrument_id: int) -> Optional[MarketQuote]:
        if instrument_id is None:
            return None
        return self.db.execute(
            select(MarketQuote).where(MarketQuote.instrument_id == instrument_id)
        ).scalars().first()

    def get_existing_by_isin(self, isin: str | None) -> Optional[MarketQuote]:
        if not isin:
            return None
        return self.db.execute(
            select(MarketQuote).where(MarketQuote.isin == isin)
        ).scalars().first()

    def upsert(self, quote: MarketQuote) -> MarketQuote:
        """Insert or update by instrument, falling back to legacy ISIN rows."""
        existing = (
            self.get_existing_by_instrument_id(quote.instrument_id)
            if quote.instrument_id is not None
            else self.get_existing_by_isin(quote.isin)
        )
        if existing is None and quote.instrument_id is not None and quote.isin:
            existing = self.get_existing_by_isin(quote.isin)

        if existing is None:
            existing = self.create(quote)
        else:
            existing.deleted_at = None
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
        if quote.instrument_id is None or (quote.price_type == "NAV" and quote.quoted_at is None):
            return
        self.add_history_point(
            instrument_id=quote.instrument_id,
            price=quote.last_price,
            quoted_at=quote.quoted_at or datetime.utcnow(),
            price_type=quote.price_type,
            source=quote.source,
            currency=quote.currency,
        )

    def add_history_point(
        self,
        *,
        instrument_id: int,
        price: Optional[Decimal],
        quoted_at: datetime,
        price_type: Optional[str] = None,
        source: Optional[str] = None,
        currency: Optional[str] = None,
        investment_log_id: Optional[int] = None,
    ) -> Optional[MarketQuoteHistory]:
        """Insert one history point, deduplicating the same quote.

        The NULL-safe unique index lives in the migration; this check keeps
        SQLite tests and concurrent-friendly code paths consistent.
        """
        if price is None:
            return None
        duplicate = self.db.execute(
            select(MarketQuoteHistory).where(
                MarketQuoteHistory.instrument_id == instrument_id,
                MarketQuoteHistory.quoted_at == quoted_at,
                MarketQuoteHistory.source == source,
                MarketQuoteHistory.price_type == price_type,
                MarketQuoteHistory.currency == currency,
            )
        ).scalars().one_or_none()
        if duplicate is not None:
            if investment_log_id is not None and duplicate.investment_log_id is None:
                duplicate.investment_log_id = investment_log_id
                self.db.flush()
            return duplicate
        row = MarketQuoteHistory(
            instrument_id=instrument_id,
            investment_log_id=investment_log_id,
            price=price,
            quoted_at=quoted_at,
            price_type=price_type,
            source=source,
            currency=currency,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def get_history_for_instruments(
        self,
        instrument_ids: Iterable[int],
        start: DateType,
        end: DateType,
    ) -> List[MarketQuoteHistory]:
        values = list(instrument_ids)
        if not values:
            return []
        return list(self.db.execute(
            select(MarketQuoteHistory)
            .where(
                MarketQuoteHistory.instrument_id.in_(values),
                MarketQuoteHistory.quoted_at >= datetime.combine(start, datetime.min.time()),
                MarketQuoteHistory.quoted_at <= datetime.combine(end, datetime.max.time()),
                MarketQuoteHistory.deleted_at.is_(None),
            )
            .order_by(
                MarketQuoteHistory.instrument_id,
                MarketQuoteHistory.quoted_at,
                MarketQuoteHistory.id,
            )
        ).scalars())

    def delete_history_for_log(self, investment_log_id: int) -> int:
        """Soft-delete every snapshot captured for one investment log."""
        rows = self.db.execute(
            select(MarketQuoteHistory).where(
                MarketQuoteHistory.investment_log_id == investment_log_id,
                MarketQuoteHistory.deleted_at.is_(None),
            )
        ).scalars().all()
        now = datetime.utcnow()
        for row in rows:
            row.deleted_at = now
        if rows:
            self.db.flush()
        return len(rows)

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
