"""Router for InvestmentLog endpoints following ISP."""
from fastapi import APIRouter, Depends
from typing import Any, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _, is_message_key

from schemas.investments.investment_log_schema import InvestmentLogBase, InvestmentLogCreate, InvestmentLogUpdate, InvestmentTransferCreate
from schemas.core.export_schema import export_schema

from services.investments.investment_log_service import InvestmentLogService
from services.auth.auth_dependencies import get_current_user_id, get_current_user_role
from db.database import get_db
from services.core.response_service import Response
from services.logs.logger_service import setup_logger
from models import AccountUser, Account, Investment

logger = setup_logger("investment_log_router")

router = APIRouter()
name = "investment_logs"

# NOTE: InvestmentLog has NO user_id column. Ownership is indirect via
# Investment → Account → AccountUser. Helpers below filter logs to
# positions the current user owns.


def _user_investment_ids(db: Session, user_id: int) -> set[int]:
    """Return IDs of investments owned by the user through account linkage."""
    stmt = select(Investment.id).join(
        Account, Investment.account_id == Account.id
    ).join(
        AccountUser, AccountUser.account_id == Account.id
    ).where(AccountUser.user_id == user_id)
    return set(db.execute(stmt).scalars().all())


def _log_belongs_to_user(db: Session, log_id: int, user_id: int) -> bool:
    """Check if a log belongs to an investment the user owns."""
    from models import InvestmentLog
    inv_ids = _user_investment_ids(db, user_id)
    log = db.get(InvestmentLog, log_id)
    return log is not None and log.investment_id in inv_ids


def _get_service(db: Session) -> InvestmentLogService:
    """Dependency: service bound to the request session."""
    return InvestmentLogService(db)


def _movement_error(error: ValueError):
    """Validation error of a movement: translated when it is a known code."""
    code = str(error)
    message = _(code) if is_message_key(code) else _("VALIDATION_ERROR")
    return Response.error(message, code, 400, name)


@router.post("/investment_logs")
def create(
    payload: InvestmentLogCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    try:
        data = InvestmentLogCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        if (
            current_user_role != "administrator"
            and data.investment_id not in _user_investment_ids(db, current_user_id)
        ):
            return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
        service = _get_service(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("INVESTMENT_LOG_CREATED"), 201, name)
    except ValueError as e:
        db.rollback()
        return _movement_error(e)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.post("/investment_logs/transfer")
def create_transfer(
    payload: InvestmentTransferCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    try:
        if current_user_role != "administrator":
            from models import InvestmentInstrument
            inv_ids = _user_investment_ids(db, current_user_id)
            for leg_id in (payload.source_leg_id, payload.target_leg_id):
                leg = db.get(InvestmentInstrument, leg_id)
                if leg is None or leg.investment_id not in inv_ids:
                    return Response.error(_("INVESTMENT_NOT_FOUND"), _("NONE"), 404, name)
        result = _get_service(db).create_transfer(payload)
        return Response.ok_data([row.model_dump() for row in result], _("INVESTMENT_LOG_CREATED"), 201, name)
    except ValueError as error:
        db.rollback()
        return _movement_error(error)
    except Exception as error:
        db.rollback()
        logger.exception("Could not save investment transfer")
        return Response.error(_("DATABASE_ERROR"), str(error), 500, name)


@router.get("/investment_logs/{id:int}")
def get_by_id(
    id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    # Ownership: log → investment → account → account_users (admin bypass)
    if current_user_role != "administrator" and not _log_belongs_to_user(db, id, current_user_id):
        return Response.error(_("INVESTMENT_LOG_NOT_FOUND"), _("NONE"), 404, name)
    service = _get_service(db)
    result = service.get_by_id(id)
    if not result:
        return Response.error(_("INVESTMENT_LOG_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(result.model_dump(), _("INVESTMENT_LOG_FOUND"), 200, name)


@router.get("/investment_logs")
def list_all(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    if current_user_role == "administrator":
        service = _get_service(db)
        results = service.get_all()
        return Response.ok_data([r.model_dump() for r in results], _("INVESTMENT_LOG_LIST"), 200, name)
    inv_ids = _user_investment_ids(db, current_user_id)
    if not inv_ids:
        return Response.ok_data([], _("INVESTMENT_LOG_LIST"), 200, name)
    service = _get_service(db)
    results = [r for r in service.get_all() if r.investment_id in inv_ids]
    return Response.ok_data([r.model_dump() for r in results], _("INVESTMENT_LOG_LIST"), 200, name)


@router.patch("/investment_logs/{id:int}")
def update(
    id: int,
    payload: InvestmentLogUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    # Ownership: log → investment → account → account_users (admin bypass)
    if current_user_role != "administrator" and not _log_belongs_to_user(db, id, current_user_id):
        return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, name)
    try:
        data = InvestmentLogUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        result = service.update(id, data)
        if not result:
            return Response.error(_("INVESTMENT_LOG_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_data(result.model_dump(), _("INVESTMENT_LOG_UPDATED"), 200, name)
    except ValueError as e:
        db.rollback()
        return _movement_error(e)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.delete("/investment_logs/{id:int}")
def delete(
    id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
    current_user_role: str = Depends(get_current_user_role),
):
    # Ownership: log → investment → account → account_users (admin bypass)
    if current_user_role != "administrator" and not _log_belongs_to_user(db, id, current_user_id):
        return Response.error(_("FORBIDDEN"), _("AUTH_FORBIDDEN"), 403, name)
    try:
        service = _get_service(db)
        success = service.delete(id)
        if not success:
            return Response.error(_("INVESTMENT_LOG_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_message(_("INVESTMENT_LOG_DELETED"), 204, name)
    except ValueError as e:
        db.rollback()
        return _movement_error(e)
    except Exception as e:
        db.rollback()
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/meta/investment-log")
def get_meta():
    return export_schema(InvestmentLogBase)
