from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from db.database import get_db
from schemas.investments.investment_instrument_schema import (
    InvestmentInstrumentCreate,
    InvestmentInstrumentRead,
    InvestmentInstrumentUpdate,
)
from services.core.response_service import Response
from services.investments.investment_instrument_service import InvestmentInstrumentService
from utils.i18n import _

router = APIRouter()
name = "investment-instruments"


@router.get("/investments/instruments")
def list_instruments_for_investments(
    investment_ids: list[int] = Query(...),
    db: Session = Depends(get_db),
):
    result = InvestmentInstrumentService(db).get_by_investments(investment_ids)
    return Response.ok_data(
        {investment_id: [row.model_dump() for row in rows] for investment_id, rows in result.items()},
        _("INVESTMENT_INSTRUMENT_LIST"),
        200,
        name,
    )


@router.get("/investments/{investment_id:int}/instruments")
def list_instruments(investment_id: int, db: Session = Depends(get_db)):
    try:
        result = InvestmentInstrumentService(db).get_by_investment(investment_id)
        return Response.ok_data(
            [r.model_dump() for r in result],
            _("INVESTMENT_INSTRUMENT_LIST"),
            200,
            name,
        )
    except ValueError as e:
        return Response.error(_("INVESTMENT_NOT_FOUND"), str(e), 404, name)


@router.post("/investments/{investment_id:int}/instruments")
def create_instrument(investment_id: int, payload: InvestmentInstrumentCreate, db: Session = Depends(get_db)):
    try:
        data = payload.model_copy(update={"investment_id": investment_id})
        result = InvestmentInstrumentService(db).create(data)
        return Response.ok_data(
            InvestmentInstrumentRead.model_validate(result).model_dump(),
            _("INVESTMENT_INSTRUMENT_CREATED"),
            201,
            name,
        )
    except ValueError as e:
        return Response.error(_("VALIDATION_ERROR"), str(e), 400, name)


@router.patch("/investment-instruments/{id:int}")
def update_instrument(id: int, payload: InvestmentInstrumentUpdate, db: Session = Depends(get_db)):
    try:
        result = InvestmentInstrumentService(db).update(id, payload)
        if not result:
            return Response.error(_("INVESTMENT_INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_data(
            InvestmentInstrumentRead.model_validate(result).model_dump(),
            _("INVESTMENT_INSTRUMENT_UPDATED"),
            200,
            name,
        )
    except ValueError as e:
        return Response.error(_("VALIDATION_ERROR"), str(e), 400, name)


@router.delete("/investment-instruments/{id:int}")
def delete_instrument(id: int, db: Session = Depends(get_db)):
    try:
        success = InvestmentInstrumentService(db).delete(id)
        if not success:
            return Response.error(_("INVESTMENT_INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_message(_("INVESTMENT_INSTRUMENT_DELETED"), 204, name)
    except ValueError as e:
        return Response.error(_("VALIDATION_ERROR"), str(e), 400, name)