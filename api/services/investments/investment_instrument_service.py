from decimal import Decimal
from typing import Sequence

from sqlalchemy.orm import Session

from models import InvestmentInstrument, InvestmentLog
from repositories.investments.investment_instrument_repository import InvestmentInstrumentRepository
from repositories.investments.investment_log_repository import InvestmentLogRepository
from repositories.investments.investment_repository import InvestmentRepository
from schemas.investments.investment_instrument_schema import (
    InvestmentInstrumentCreate,
    InvestmentInstrumentRead,
    InvestmentInstrumentUpdate,
    InvestmentInstrumentWithPct,
)
from services.core.base_service import BaseService
from services.investments.position_calculator import calculate


class InvestmentInstrumentService:
    """Service for managing instruments within an investment."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = InvestmentInstrumentRepository(db)
        self.log_repo = InvestmentLogRepository(db)
        self.investment_repo = InvestmentRepository(db)

    def get_by_investment(self, investment_id: int) -> list[InvestmentInstrumentWithPct]:
        """Return instruments with holdings derived from their linked movements."""
        rows = self.repo.get_by_investment(investment_id)
        logs = self.log_repo.get_by_investment(investment_id)
        return self._enrich_with_pct(rows, logs)

    def get_by_investments(self, investment_ids: list[int]) -> dict[int, list[InvestmentInstrumentWithPct]]:
        by_id = self.repo.get_by_investments(investment_ids)
        logs_by_id = self.log_repo.get_logs_for_investments(investment_ids)
        return {
            inv_id: self._enrich_with_pct(rows, logs_by_id.get(inv_id, []))
            for inv_id, rows in by_id.items()
        }

    def create(self, data: InvestmentInstrumentCreate) -> InvestmentInstrument:
        obj = InvestmentInstrument(**data.model_dump())
        obj = self.repo.create(obj)
        self.db.commit()
        return obj

    def update(self, id: int, data: InvestmentInstrumentUpdate) -> InvestmentInstrument | None:
        kwargs = {k: v for k, v in data.model_dump().items() if v is not None}
        obj = self.repo.update(id, **kwargs)
        if obj:
            self.db.commit()
        return obj

    def delete(self, id: int) -> bool:
        success = self.repo.delete(id)
        if success:
            self.db.commit()
        return success

    def _enrich_with_pct(
        self, rows: list[InvestmentInstrument], logs: Sequence[InvestmentLog]
    ) -> list[InvestmentInstrumentWithPct]:
        holdings: dict[int, tuple[Decimal, Decimal | None]] = {}
        for row in rows:
            leg_logs = [
                log for log in logs
                if log.investment_instrument_id == row.id
            ]
            metrics, _ = calculate(leg_logs)
            units = metrics.units if metrics.units is not None else Decimal(str(row.units))
            price = metrics.avg_price
            if price is None and row.price_per_unit is not None:
                price = Decimal(str(row.price_per_unit))
            holdings[row.id] = (units, price)

        values = {
            row.id: units * price if price is not None else Decimal("0")
            for row in rows
            for units, price in (holdings[row.id],)
        }
        total = sum(values.values(), Decimal("0"))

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
                created_at=row.created_at,
                updated_at=row.updated_at,
                deleted_at=row.deleted_at,
            ))
        return result