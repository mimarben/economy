"""Service for InvestmentComposition: business rules and versioning.

A composition belongs to an INVESTMENT (the product held in the portfolio);
its components are market instruments and never become portfolio positions
by themselves. Weight changes close the previous version (valid_to) and
insert a new one, so composition history is never lost.
"""
from datetime import timedelta
from datetime import date as DateType
from decimal import Decimal
from typing import List

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import InvestmentComposition
from repositories.investments.investment_composition_repository import InvestmentCompositionRepository
from repositories.investments.instrument_repository import InstrumentRepository
from repositories.investments.investment_repository import InvestmentRepository
from schemas.investments.investment_composition_schema import (
    CompositionSummary,
    CompositionUpsertRequest,
    InvestmentCompositionCreate,
    InvestmentCompositionRead,
    InvestmentCompositionUpdate,
)
from services.core.base_service import BaseService
from services.logs.logger_service import setup_logger

logger = setup_logger("investment_composition_service")

# A composition marked complete must add up to 100% within this tolerance
WEIGHT_TOLERANCE = Decimal("0.01")
# Guard against pathological composition chains when resolving nested exposure
MAX_NESTING_DEPTH = 5


class InvestmentCompositionService(BaseService[
    InvestmentComposition, InvestmentCompositionRead, InvestmentCompositionCreate, InvestmentCompositionUpdate
]):
    """InvestmentComposition domain logic."""

    def __init__(self, db: Session):
        super().__init__(
            db=db,
            model=InvestmentComposition,
            repository=InvestmentCompositionRepository(db),
            read_schema=InvestmentCompositionRead,
        )
        self.investment_repository = InvestmentRepository(db)
        self.instrument_repository = InstrumentRepository(db)

    # ======================
    # WHOLE-COMPOSITION OPERATIONS
    # ======================

    def get_current(self, parent_investment_id: int) -> List[InvestmentCompositionRead]:
        """Current (still valid) composition of an investment."""
        objs = self.repository.get_current_by_parent(parent_investment_id)
        return [self.read_schema.model_validate(o) for o in objs]

    def get_history(self, parent_investment_id: int) -> List[InvestmentCompositionRead]:
        """All composition versions of an investment."""
        objs = self.repository.get_history_by_parent(parent_investment_id)
        return [self.read_schema.model_validate(o) for o in objs]

    def upsert_composition(
        self, parent_investment_id: int, payload: CompositionUpsertRequest
    ) -> CompositionSummary:
        """Replace the current composition of an investment.

        Business rules:
        - the investment must exist;
        - every component instrument must exist;
        - weights are (0, 100] and the total cannot exceed 100;
        - a component instrument cannot appear twice in one version;
        - unless allow_incomplete, the total must add up to 100 (+- tolerance);
        - the previous version is closed (valid_to = valid_from - 1 day) and
          the new one inserted in the SAME transaction.
        """
        investment = self.investment_repository.get_by_id(parent_investment_id)
        if investment is None:
            raise ValueError("INVESTMENT_NOT_FOUND")

        instrument_ids = [item.component_instrument_id for item in payload.items]
        if len(instrument_ids) != len(set(instrument_ids)):
            raise ValueError("DUPLICATED_COMPONENT")

        missing = self.instrument_repository.find_missing_ids(instrument_ids)
        if missing:
            raise ValueError(f"INSTRUMENT_NOT_FOUND: {','.join(str(m) for m in sorted(missing))}")

        weights = [item.weight for item in payload.items]
        for weight in weights:
            if weight <= 0 or weight > 100:
                raise ValueError("INVALID_WEIGHT")
        total = sum(weights, Decimal("0"))
        if total > Decimal("100") + WEIGHT_TOLERANCE:
            raise ValueError("TOTAL_OVER_100")
        if not payload.allow_incomplete and abs(total - Decimal("100")) > WEIGHT_TOLERANCE:
            raise ValueError("TOTAL_MUST_BE_100")

        current = self.repository.get_current_by_parent(parent_investment_id)
        if current:
            earliest_current = min(row.valid_from for row in current)
            if payload.valid_from < earliest_current:
                raise ValueError("VALID_FROM_BEFORE_CURRENT_VERSION")

        try:
            with self.db.begin_nested():
                by_instrument = {
                    row.component_instrument_id: row for row in current
                }
                if current and payload.valid_from == earliest_current:
                    target_ids = set(instrument_ids)
                    closed = 0
                    rows = []
                    for item in payload.items:
                        existing = by_instrument.get(item.component_instrument_id)
                        if existing is not None:
                            existing.weight = item.weight
                            existing.note = item.note
                            existing.source = "manual"
                            rows.append(existing)
                        else:
                            row = InvestmentComposition(
                                parent_investment_id=parent_investment_id,
                                component_instrument_id=item.component_instrument_id,
                                weight=item.weight,
                                valid_from=payload.valid_from,
                                note=item.note,
                                source="manual",
                            )
                            self.repository.create(row)
                            rows.append(row)
                    for existing in current:
                        if existing.component_instrument_id not in target_ids:
                            self.repository.delete(existing.id)
                    self.db.flush()
                else:
                    previous_valid_to = payload.valid_from - timedelta(days=1)
                    closed = self.repository.close_current_versions(
                        parent_investment_id, previous_valid_to
                    )
                    rows = [
                        InvestmentComposition(
                            parent_investment_id=parent_investment_id,
                            component_instrument_id=item.component_instrument_id,
                            weight=item.weight,
                            valid_from=payload.valid_from,
                            note=item.note,
                            source="manual",
                        )
                        for item in payload.items
                    ]
                    for row in rows:
                        self.repository.create(row)
            self.db.commit()
        except IntegrityError as error:
            self.db.rollback()
            logger.warning("Composition upsert failed for investment %s: %s", parent_investment_id, error)
            raise ValueError("COMPOSITION_CONFLICT")

        logger.info(
            "Composition of investment %s replaced (%d components, %d versions closed)",
            parent_investment_id, len(rows), closed,
        )
        return CompositionSummary(
            parent_investment_id=parent_investment_id,
            total_weight=total,
            is_complete=abs(total - Decimal("100")) <= WEIGHT_TOLERANCE,
            components=len(rows),
        )

    def delete_current(self, parent_investment_id: int) -> bool:
        """Soft-delete the current composition version of an investment."""
        current = self.repository.get_current_by_parent(parent_investment_id)
        if not current:
            return False
        with self.db.begin_nested():
            for row in current:
                self.repository.delete(row.id)
        self.db.commit()
        return True

    # ======================
    # VALIDATION HELPERS (frontend mirrors these; backend is authoritative)
    # ======================

    @staticmethod
    def validate_draft(weights: List[Decimal]) -> dict:
        """Validate a draft composition without saving it (for UI feedback)."""
        total = sum(weights, Decimal("0"))
        return {
            "total_weight": float(total),
            "is_complete": abs(total - Decimal("100")) <= WEIGHT_TOLERANCE,
            "over_100": total > Decimal("100") + WEIGHT_TOLERANCE,
            "has_negative": any(w <= 0 for w in weights),
        }
