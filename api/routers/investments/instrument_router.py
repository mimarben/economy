"""Router for Instrument endpoints following ISP.
NOTE: Instruments are global market entities (no user ownership).
"""
from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.investments.instrument_schema import InstrumentBase, InstrumentCreate, InstrumentUpdate
from schemas.core.export_schema import export_schema

from services.investments.instrument_service import InstrumentInUseError, InstrumentService
from db.database import get_db
from services.core.response_service import Response
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role
from services.finance.account_service import AccountService
from services.logs.logger_service import setup_logger

_logger = setup_logger("debug_instrument")

router = APIRouter()
name = "instruments"


def _get_service(db: Session) -> InstrumentService:
    """Dependency: service bound to the request session."""
    return InstrumentService(db)


def _get_user_account_ids(db: Session, user_id: int) -> set[int]:
    """Get all account IDs accessible by a user."""
    from services.finance.account_service import AccountService
    return AccountService(db)._get_user_account_ids(user_id)


@router.post("/instruments")
def create(
    payload: InstrumentCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — instruments are market entities, not user-scoped
    try:
        service = _get_service(db)
        result = service.create(payload)
        return Response.ok_data(result.model_dump(), _("INSTRUMENT_CREATED"), 201, name)
    except ValueError as error:
        return Response.error(_("VALIDATION_ERROR"), str(error), 400, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/instruments/{id:int}")
def get_by_id(
    id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — instruments are market entities, not user-scoped
    service = _get_service(db)
    result = service.get_by_id(id)
    if not result:
        return Response.error(_("INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(result.model_dump(), _("INSTRUMENT_FOUND"), 200, name)


@router.get("/instruments")
def list_all(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — instruments are market entities, not user-scoped
    service = _get_service(db)
    results = service.get_all(page=page, per_page=per_page)
    return Response.ok_data([r.model_dump() for r in results], _("INSTRUMENT_LIST"), 200, name)


@router.get("/instruments/search")
def search_instruments(
    isin: str = Query(None, description="Search by ISIN"),
    name: str = Query(None, description="Search by name (partial match)"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — instruments are market entities, not user-scoped
    """Search instruments by ISIN or name. Returns all matches (no auto-selection)."""
    service = _get_service(db)

    results = []
    if isin:
        results.extend(service.search_by_isin(isin))
    if name:
        results.extend(service.search_by_name(name))

    # Remove duplicates while preserving order
    seen = set()
    unique_results = []
    for r in results:
        key = r.id
        if key not in seen:
            seen.add(key)
            unique_results.append(r)
    
    return Response.ok_data([r.model_dump() for r in unique_results], _("INSTRUMENT_SEARCH_RESULTS"), 200, name)


@router.patch("/instruments/{id:int}")
def update(
    id: int,
    payload: InstrumentUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — instruments are market entities, not user-scoped
    try:
        data = InstrumentUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        result = service.update(id, data)
        if not result:
            return Response.error(_("INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_data(result.model_dump(), _("INSTRUMENT_UPDATED"), 200, name)
    except ValueError as error:
        return Response.error(_("VALIDATION_ERROR"), str(error), 400, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.delete("/instruments/{id:int}")
def delete(
    id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — instruments are market entities, not user-scoped
    try:
        service = _get_service(db)
        success = service.delete(id)
        if not success:
            return Response.error(_("INSTRUMENT_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_message(_("INSTRUMENT_DELETED"), 204, name)
    except InstrumentInUseError as error:
        return Response.error(_("INSTRUMENT_IN_USE"), str(error), 409, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.post("/instruments/{instrument_id:int}/attach-investment/{investment_id:int}")
def attach_investment(
    instrument_id: int, 
    investment_id: int, 
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    # Ownership: verify the investment's account belongs to the user (admin bypass)
    """Attach an existing investment to an instrument."""
    user_account_ids = _get_user_account_ids(db, current_user_id)
    # Resolve investment's account ownership
    from services.investments.investment_service import InvestmentService
    investment = InvestmentService(db).get_by_id(investment_id)
    if not investment:
        return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
    if current_user_role != "administrator" and investment.account_id not in user_account_ids:
        return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, name)
    service = _get_service(db)
    result = service.attach_investment(instrument_id, investment_id)
    if not result:
        return Response.error(_("INSTRUMENT_OR_INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(result.model_dump(), _("INSTRUMENT_INVESTMENT_ATTACHED"), 200, name)


@router.get("/meta/instrument")
def get_meta():
    # Ownership: global — instruments are market entities, not user-scoped
    return export_schema(InstrumentBase)
