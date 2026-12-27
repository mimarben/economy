"""Router for Investment endpoints following ISP."""
from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.investments.investment_schema import InvestmentBase, InvestmentCreate, InvestmentUpdate
from schemas.core.export_schema import export_schema

from services.investments.investment_service import InvestmentService
from db.database import get_db
from services.core.response_service import Response
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role
from services.finance.account_service import AccountService


router = APIRouter()
name = "investments"


def _get_service(db: Session) -> InvestmentService:
    """Dependency: service bound to the request session."""
    return InvestmentService(db)


def _get_user_account_ids(db: Session, user_id: int) -> set[int]:
    """Get all account IDs accessible by a user."""
    return AccountService(db)._get_user_account_ids(user_id)


@router.post("/investments")
def create(payload: InvestmentCreate, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        data = InvestmentCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        # Verify the account belongs to the user (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
            if data.account_id not in user_account_ids:
                return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, name)
        service = _get_service(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("INVESTMENT_CREATED"), 201, name)
    except ValueError as e:
        if str(e) == "DUPLICATE_TRANSACTION":
            return Response.error(_("DUPLICATE_TRANSACTION"), str(e), 409, name)
        return Response.error(_("VALIDATION_ERROR"), str(e), 400, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/investments/{id:int}")
def get_by_id(id: int, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    service = _get_service(db)
    result = service.get_by_id(id)
    if not result:
        return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
    # Ownership check: investment's account must belong to user (admin bypass)
    if current_user_role != "administrator":
        user_account_ids = _get_user_account_ids(db, current_user_id)
        if result.account_id not in user_account_ids:
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, name)
    return Response.ok_data(result.model_dump(), _("INVESTMENT_FOUND"), 200, name)


@router.get("/investments")
def list_all(db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    service = _get_service(db)
    results = service.get_all()
    if current_user_role != "administrator":
        user_account_ids = _get_user_account_ids(db, current_user_id)
        results = [r for r in results if r.account_id in user_account_ids]
    return Response.ok_data([r.model_dump() for r in results], _("INVESTMENT_LIST"), 200, name)


@router.patch("/investments/{id:int}")
def update(id: int, payload: InvestmentUpdate, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        data = InvestmentUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        existing = service.get_by_id(id)
        if not existing:
            return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
        # Ownership check (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
            target_account_id = data.account_id if data.account_id is not None else existing.account_id
            if target_account_id not in user_account_ids:
                return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, name)
        result = service.update(id, data)
        if not result:
            return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_data(result.model_dump(), _("INVESTMENT_UPDATED"), 200, name)
    except ValueError as e:
        return Response.error(_("VALIDATION_ERROR"), str(e), 400, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.delete("/investments/{id:int}")
def delete(id: int, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        service = _get_service(db)
        existing = service.get_by_id(id)
        if not existing:
            return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
        # Ownership check (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
            if existing.account_id not in user_account_ids:
                return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, name)
        success = service.delete(id)
        if not success:
            return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_message(_("INVESTMENT_DELETED"), 204, name)
    except ValueError as e:
        return Response.error(_("VALIDATION_ERROR"), str(e), 400, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/meta/investment")
def get_meta():
    return export_schema(InvestmentBase)
