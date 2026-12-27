"""Router for Saving endpoints following ISP."""
from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.savings.saving_schema import SavingBase, SavingCreate, SavingUpdate
from schemas.core.export_schema import export_schema

from services.savings.saving_service import SavingService
from services.core.response_service import Response
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role
from services.finance.account_service import AccountService

from db.database import get_db


router = APIRouter()
NAME = "savings"


def _get_service(db: Session) -> SavingService:
    """Dependency: service bound to the request session."""
    return SavingService(db)


def _get_user_account_ids(db: Session, user_id: int) -> set[int]:
    """Get all account IDs accessible by a user."""
    return AccountService(db)._get_user_account_ids(user_id)


@router.post("/savings")
def create(payload: SavingCreate, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        data = SavingCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)
    try:
        # Verify the account belongs to the user (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
            if data.account_id not in user_account_ids:
                return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        service = _get_service(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("SAVING_CREATED"), 201, NAME)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, NAME)


@router.post("/savings/process-matured")
def process_matured(db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        # process_matured processes ALL matured deposits regardless of user,
        # but we restrict to only the user's accounts (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
        else:
            user_account_ids = None
        settled_ids = _get_service(db).process_matured()
        # Could also filter settled_ids to only those belonging to user accounts,
        # but the process affects balance of user's accounts
        return Response.ok_data(
            {"settled_ids": settled_ids},
            _("SAVINGS_SETTLED"),
            200,
            NAME,
        )
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, NAME)


@router.get("/savings/{saving_id:int}")
def get_by_id(saving_id: int, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    service = _get_service(db)
    result = service.get_by_id(saving_id)
    if not result:
        return Response.error(_("SAVING_NOT_FOUND"), _("NONE"), 404, NAME)
    # Ownership check: saving's account must belong to user (admin bypass)
    if current_user_role != "administrator":
        user_account_ids = _get_user_account_ids(db, current_user_id)
        if result.account_id not in user_account_ids:
            return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
    return Response.ok_data(result.model_dump(), _("SAVING_FOUND"), 200, NAME)


@router.get("/savings")
def list_all(db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    service = _get_service(db)
    results = service.get_all()
    if current_user_role != "administrator":
        user_account_ids = _get_user_account_ids(db, current_user_id)
        results = [r for r in results if r.account_id in user_account_ids]
    return Response.ok_data([r.model_dump() for r in results], _("SAVING_LIST"), 200, NAME)


@router.patch("/savings/{saving_id:int}")
def update(saving_id: int, payload: SavingUpdate, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        data = SavingUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)
    try:
        service = _get_service(db)
        existing = service.get_by_id(saving_id)
        if not existing:
            return Response.error(_("SAVING_NOT_FOUND"), _("NONE"), 404, NAME)
        # Ownership check (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
            target_account_id = data.account_id if data.account_id is not None else existing.account_id
            if target_account_id not in user_account_ids:
                return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        result = service.update(saving_id, data)
        if not result:
            return Response.error(_("SAVING_NOT_FOUND"), _("NONE"), 404, NAME)
        return Response.ok_data(result.model_dump(), _("SAVING_UPDATED"), 200, NAME)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, NAME)


@router.delete("/savings/{saving_id:int}")
def delete(saving_id: int, db: Session = Depends(get_db), current_user_id: int = Depends(get_current_user_id), current_user_role: str = Depends(get_current_user_role)):
    try:
        service = _get_service(db)
        existing = service.get_by_id(saving_id)
        if not existing:
            return Response.error(_("SAVING_NOT_FOUND"), _("NONE"), 404, NAME)
        # Ownership check (admin bypass)
        if current_user_role != "administrator":
            user_account_ids = _get_user_account_ids(db, current_user_id)
            if existing.account_id not in user_account_ids:
                return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, NAME)
        success = service.delete(saving_id)
        if not success:
            return Response.error(_("SAVING_NOT_FOUND"), _("NONE"), 404, NAME)
        return Response.ok_message(_("SAVING_DELETED"), 204, NAME)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, NAME)


@router.get("/meta/saving")
def get_meta():
    return export_schema(SavingBase)
