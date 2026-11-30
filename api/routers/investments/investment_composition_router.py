"""API endpoints for instrument compositions."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from db.database import get_db
from models import Investment
from schemas.investments.investment_composition_schema import CompositionUpsertRequest
from services.core.response_service import Response
from services.investments.investment_composition_service import InvestmentCompositionService
from utils.i18n import _


router = APIRouter()
name = "investment_compositions"


def _service(db: Session) -> InvestmentCompositionService:
    return InvestmentCompositionService(db)


def _instrument_of_investment(db: Session, investment_id: int) -> int | None:
    """The instrument held by a position (None when it has none)."""
    investment = db.get(Investment, investment_id)
    if investment is None or investment.deleted_at is not None:
        return None
    return investment.instrument_id


# ======================
# Composition of an instrument (canonical routes)
# ======================

@router.get("/instruments/{instrument_id:int}/composition")
def get_current(instrument_id: int, db: Session = Depends(get_db)):
    try:
        result = _service(db).get_current(instrument_id)
    except ValueError as error:
        return Response.error(_("INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(
        [item.model_dump() for item in result],
        _("INVESTMENT_COMPOSITION_FOUND"),
        200,
        name,
    )


@router.get("/instruments/{instrument_id:int}/composition/history")
def get_history(instrument_id: int, db: Session = Depends(get_db)):
    try:
        result = _service(db).get_history(instrument_id)
    except ValueError as error:
        return Response.error(_("INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(
        [item.model_dump() for item in result],
        _("INVESTMENT_COMPOSITION_LIST"),
        200,
        name,
    )


@router.put("/instruments/{instrument_id:int}/composition")
def replace(
    instrument_id: int,
    payload: CompositionUpsertRequest,
    db: Session = Depends(get_db),
):
    try:
        result = _service(db).upsert_composition(instrument_id, payload)
        return Response.ok_data(
            result.model_dump(),
            _("INVESTMENT_COMPOSITION_UPDATED"),
            200,
            name,
        )
    except ValueError as error:
        return Response.error(_("VALIDATION_ERROR"), str(error), 400, name)


@router.delete("/instruments/{instrument_id:int}/composition")
def delete_current(instrument_id: int, db: Session = Depends(get_db)):
    deleted = _service(db).delete_current(instrument_id)
    if not deleted:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_message(_("INVESTMENT_COMPOSITION_DELETED"), 204, name)


# ======================
# Position-scoped aliases (the composition of the instrument it holds)
# ======================

@router.get("/investments/{investment_id:int}/composition")
def get_current_by_investment(investment_id: int, db: Session = Depends(get_db)):
    instrument_id = _instrument_of_investment(db, investment_id)
    if instrument_id is None:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return get_current(instrument_id, db)


@router.get("/investments/{investment_id:int}/composition/history")
def get_history_by_investment(investment_id: int, db: Session = Depends(get_db)):
    instrument_id = _instrument_of_investment(db, investment_id)
    if instrument_id is None:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return get_history(instrument_id, db)


@router.put("/investments/{investment_id:int}/composition")
def replace_by_investment(
    investment_id: int,
    payload: CompositionUpsertRequest,
    db: Session = Depends(get_db),
):
    instrument_id = _instrument_of_investment(db, investment_id)
    if instrument_id is None:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return replace(instrument_id, payload, db)


@router.delete("/investments/{investment_id:int}/composition")
def delete_current_by_investment(investment_id: int, db: Session = Depends(get_db)):
    instrument_id = _instrument_of_investment(db, investment_id)
    if instrument_id is None:
        return Response.error(_("INVESTMENT_COMPOSITION_NOT_FOUND"), _("NONE"), 404, name)
    return delete_current(instrument_id, db)


@router.post("/investment-compositions/validate")
def validate_draft(payload: CompositionUpsertRequest):
    result = InvestmentCompositionService.validate_draft(
        [item.weight for item in payload.items]
    )
    return Response.ok_data(result, _("VALIDATION_OK"), 200, name)
