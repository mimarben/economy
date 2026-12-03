from decimal import Decimal
from typing import Sequence

from sqlalchemy.orm import Session

from models import InvestmentInstrument, InvestmentLog
from repositories.investments.investment_instrument_repository import InvestmentInstrumentRepository
from repositories.investments.investment_log_repository import InvestmentLogRepository
from repositories.investments.investment_repository import InvestmentRepository
from schemas.investments.investment_instrument_schema import (
    InvestmentInstrumentCreate,
    InvestmentInstrumentUpdate,
    InvestmentInstrumentWithPct,
)
from services.investments.market_quote_service import MarketQuoteService, _currency_code
from services.investments.position_calculator import calculate


class InvestmentInstrumentService:
    """Service for managing instruments within an investment."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = InvestmentInstrumentRepository(db)
        self.log_repo = InvestmentLogRepository(db)
        self.investment_repo = InvestmentRepository(db)
        self.market = MarketQuoteService(db)

    def get_by_investment(self, investment_id: int) -> list[InvestmentInstrumentWithPct]:
        """Return instruments with holdings derived from their linked movements."""
        return self.get_by_investments([investment_id]).get(investment_id, [])

    def get_by_investments(self, investment_ids: list[int]) -> dict[int, list[InvestmentInstrumentWithPct]]:
        members = self.investment_repo.get_group_members(investment_ids)
        all_ids = list(set(investment_ids) | {member.id for member in members})
        by_id = self.repo.get_by_investments(all_ids)
        logs_by_id = self.log_repo.get_logs_for_investments(all_ids)
        members_by_parent: dict[int, list] = {}
        for member in members:
            members_by_parent.setdefault(member.parent_investment_id, []).append(member)
        return {
            inv_id: self._enrich_with_pct(
                by_id.get(inv_id, []),
                logs_by_id.get(inv_id, []),
                members_by_parent.get(inv_id, []),
                by_id,
                logs_by_id,
            )
            for inv_id in investment_ids
            if inv_id in by_id
        }

    def create(self, data: InvestmentInstrumentCreate) -> InvestmentInstrument:
        obj = InvestmentInstrument(**data.model_dump())
        obj = self.repo.create(obj)
        self.db.commit()
        return obj

    def update(self, id: int, data: InvestmentInstrumentUpdate) -> InvestmentInstrument | None:
        kwargs = {k: v for k, v in data.model_dump().items() if v is not None}
        current = self.repo.lock_by_ids([id]).get(id)
        if current and "instrument_id" in kwargs and kwargs["instrument_id"] != current.instrument_id:
            self._ensure_no_movements(current)
        obj = self.repo.update(id, **kwargs)
        if obj:
            self.db.commit()
        return obj

    def delete(self, id: int) -> bool:
        current = self.repo.lock_by_ids([id]).get(id)
        if current:
            self._ensure_no_movements(current)
        success = self.repo.delete(id)
        if success:
            self.db.commit()
        return success

    def _ensure_no_movements(self, row: InvestmentInstrument) -> None:
        if any(
            log.investment_instrument_id == row.id
            for log in self.log_repo.get_by_investment(row.investment_id)
        ):
            raise ValueError("INSTRUMENT_HAS_MOVEMENTS")

    def _enrich_with_pct(
        self, rows: list[InvestmentInstrument], logs: Sequence[InvestmentLog],
        members: list, legs_by_id: dict, logs_by_id: dict,
    ) -> list[InvestmentInstrumentWithPct]:
        holdings: dict[int, tuple[Decimal, Decimal | None]] = {}
        market_prices: dict[int, Decimal | None] = {}
        investment = self.investment_repo.get_by_id(rows[0].investment_id) if rows else None
        currency = _currency_code(investment.currency) if investment else None
        for row in rows:
            leg_logs = [
                log for log in logs
                if log.investment_instrument_id == row.id
            ]
            for member in members:
                matching_ids = {
                    leg.id for leg in legs_by_id.get(member.id, [])
                    if row.instrument_id is not None and leg.instrument_id == row.instrument_id
                }
                leg_logs.extend(
                    log for log in logs_by_id.get(member.id, [])
                    if log.investment_instrument_id in matching_ids
                )
            metrics, _ = calculate(leg_logs)
            units = metrics.units if metrics.units is not None else Decimal(str(row.units))
            price = metrics.avg_price
            if price is None and row.price_per_unit is not None:
                price = Decimal(str(row.price_per_unit))
            holdings[row.id] = (units, price)
            quote = self.market.get_quote_for_instrument(row.instrument) if row.instrument else None
            market_prices[row.id] = (
                quote.last_price
                if quote and quote.currency == currency and quote.last_price is not None
                and quote.last_price > 0 else None
            )

        values = {
            row.id: units * price if price is not None else Decimal("0")
            for row in rows
            for units, price in (holdings[row.id],)
        }
        total = sum(values.values(), Decimal("0"))
        market_values = {
            row.id: units * market_prices[row.id] if market_prices[row.id] is not None else None
            for row in rows
            for units, _ in (holdings[row.id],)
        }
        complete = all(
            market_values[row.id] is not None or holdings[row.id][0] == 0
            for row in rows
        )
        market_total = sum((value for value in market_values.values() if value is not None), Decimal("0"))

        result = []
        for row in rows:
            units, price = holdings[row.id]
            total_row = values[row.id]
            pct = (
                (total_row * 100 / total).quantize(Decimal("0.01"))
                if total > 0 else Decimal("0")
            )
            result.append(InvestmentInstrumentWithPct(
                id=row.id,
                investment_id=row.investment_id,
                instrument_id=row.instrument_id,
                isin=row.isin,
                ticker=row.ticker,
                market=str(row.market.value) if row.market else None,
                units=units,
                price_per_unit=price,
                total=total_row,
                percentage=pct,
                market_price=market_prices[row.id],
                market_total=market_values[row.id],
                market_percentage=(
                    (market_values[row.id] * 100 / market_total).quantize(Decimal("0.01"))
                    if complete and market_values[row.id] is not None and market_total > 0 else None
                ),
                created_at=row.created_at,
                updated_at=row.updated_at,
                deleted_at=row.deleted_at,
            ))
        return result