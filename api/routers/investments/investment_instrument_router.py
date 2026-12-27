from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from db.database import get_db
from models import AccountUser, Account, Investment, InvestmentInstrument
from schemas.investments.investment_instrument_schema import (
    InvestmentInstrumentCreate,
    InvestmentInstrumentRead,
    InvestmentInstrumentUpdate,
)
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role
from services.core.response_service import Response
from services.investments.investment_instrument_service import InvestmentInstrumentService
from utils.i18n import _

router = APIRouter()
name = "investment-instruments"

# NOTE: InvestmentInstrument has NO user_id column. Ownership is indirect via
# InvestmentInstrument → Investment → Account → AccountUser.


def _user_investment_ids(db: Session, user_id: int) -> set[int]:
    """Return IDs of investments the user owns through account linkage."""
    stmt = select(Investment.id).join(
        Account, Investment.account_id == Account.id
    ).join(
        AccountUser, AccountUser.account_id == Account.id
    ).where(AccountUser.user_id == user_id)
    return set(db.execute(stmt).scalars().all())


def _instrument_belongs_to_user(db: Session, instrument_id: int, user_id: int) -> bool:
    """Check if an investment instrument leg belongs to a user-owned investment."""
    inv_ids = _user_investment_ids(db, user_id)
    obj = db.get(InvestmentInstrument, instrument_id)
    return obj is not None and obj.investment_id in inv_ids


@router.get("/investments/instruments")
def list_instruments_for_investments(
    investment_ids: list[int] = Query(...),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    # Ownership: filter investments to those owned by user (admin bypass)
    if current_user_role == "administrator":
        filtered = investment_ids
    else:
        inv_ids = _user_investment_ids(db, current_user_id)
        filtered = [iid for iid in investment_ids if iid in inv_ids]
    if not filtered:
        return Response.ok_data({}, _("INVESTMENT_INSTRUMENT_LIST"), 200, name)
    result = InvestmentInstrumentService(db).get_by_investments(filtered)
    return Response.ok_data(
        {investment_id: [row.model_dump() for row in rows] for investment_id, rows in result.items()},
        _("INVESTMENT_INSTRUMENT_LIST"),
        200,
        name,
    )


@router.get("/investments/{investment_id:int}/instruments")
def list_instruments(
    investment_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    # Ownership: instrument → investment → account → account_users (admin bypass)
    if current_user_role != "administrator":
        inv_ids = _user_investment_ids(db, current_user_id)
        if investment_id not in inv_ids:
            return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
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
def create_instrument(
    investment_id: int,
    payload: InvestmentInstrumentCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    if current_user_role != "administrator":
        inv_ids = _user_investment_ids(db, current_user_id)
        if investment_id not in inv_ids:
            return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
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
def update_instrument(
    id: int,
    payload: InvestmentInstrumentUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    if current_user_role != "administrator" and not _instrument_belongs_to_user(db, id, current_user_id):
        return Response.error(_("INVESTMENT_INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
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
def delete_instrument(
    id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    if current_user_role != "administrator" and not _instrument_belongs_to_user(db, id, current_user_id):
        return Response.error(_("INVESTMENT_INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
    try:
        success = InvestmentInstrumentService(db).delete(id)
        if not success:
            return Response.error(_("INVESTMENT_INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_message(_("INVESTMENT_INSTRUMENT_DELETED"), 204, name)
    except ValueError as e:
        return Response.error(_("VALIDATION_ERROR"), str(e), 400, name)