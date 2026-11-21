"""Schemas for investment compositions (investment -> component instruments)."""
from datetime import date as DateType, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field, model_validator

from schemas.core.audit_schema import AuditFields


class InvestmentCompositionBase(BaseModel):
    """Base schema for InvestmentComposition aligned with ORM model."""

    parent_investment_id: int = Field(
        ..., gt=0, json_schema_extra={"ui_type": "select", "relation": "investment"}
    )
    component_instrument_id: int = Field(
        ..., gt=0, json_schema_extra={"ui_type": "select", "relation": "instrument"}
    )
    weight: Decimal = Field(..., gt=0, le=100, description="Percentage weight (0 < w <= 100)")
    valid_from: DateType = Field(...)
    valid_to: Optional[DateType] = Field(None)
    note: Optional[str] = Field(None, max_length=255)
    source: Optional[str] = Field(None, max_length=64)

    @model_validator(mode="after")
    def validate_period(self):
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("valid_to must not precede valid_from")
        return self


class InvestmentCompositionRead(InvestmentCompositionBase, AuditFields):
    """Response schema for InvestmentComposition."""

    id: int

    class Config:
        from_attributes = True


class InvestmentCompositionCreate(InvestmentCompositionBase):
    """Schema for creating a single InvestmentComposition row."""

    # Weight is validated against the CURRENT version total in the service.


class InvestmentCompositionUpdate(BaseModel):
    """Schema for updating InvestmentComposition - all fields optional."""

    weight: Optional[Decimal] = Field(None, gt=0, le=100)
    valid_from: Optional[DateType] = Field(None)
    valid_to: Optional[DateType] = Field(None)
    note: Optional[str] = Field(None, max_length=255)
    source: Optional[str] = Field(None, max_length=64)


# ======================
# Whole-composition payloads (used by PUT /investments/{id}/composition)
# ======================

class CompositionComponentIn(BaseModel):
    """One component of a composition, as sent by the frontend editor."""

    component_instrument_id: int = Field(..., gt=0)
    weight: Decimal = Field(..., gt=0, le=100)
    note: Optional[str] = Field(None, max_length=255)


class CompositionUpsertRequest(BaseModel):
    """Replace the current composition of an investment with these components.

    The previous version is closed (valid_to) so history is preserved.
    """

    items: List[CompositionComponentIn] = Field(..., min_length=1)
    valid_from: DateType = Field(default_factory=lambda: DateType.today())
    allow_incomplete: bool = Field(
        False,
        description="Allow saving a draft whose weights do not add up to 100%",
    )


class CompositionSummary(BaseModel):
    """Composition state summary returned after an upsert."""

    parent_investment_id: int
    total_weight: Decimal
    is_complete: bool
    components: int
