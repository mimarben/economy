"""Router for InvestmentLog endpoints following ISP."""
from fastapi import APIRouter, Depends
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _, is_message_key

from schemas.investments.investment_log_schema import InvestmentLogBase, InvestmentLogCreate, InvestmentLogUpdate, InvestmentTransferCreate
from schemas.core.export_schema import export_schema

from services.investments.investment_log_service import InvestmentLogService
from db.database import get_db
from services.core.response_service import Response
from services.logs.logger_service import setup_logger

logger = setup_logger("investment_log_router")

router = APIRouter()
name = "investment_logs"


def _get_service(db: Session) -> InvestmentLogService:
    """Dependency: service bound to the request session."""
    return InvestmentLogService(db)


def _movement_error(error: ValueError):
    """Validation error of a movement: translated when it is a known code."""
    code = str(error)
    message = _(code) if is_message_key(code) else _("VALIDATION_ERROR")
    return Response.error(message, code, 400, name)


@router.post("/investment_logs")
def create(payload: InvestmentLogCreate, db: Session = Depends(get_db)):
    try:
        data = InvestmentLogCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("INVESTMENT_LOG_CREATED"), 201, name)
    except ValueError as e:
        db.rollback()
        return _movement_error(e)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.post("/investment_logs/transfer")
def create_transfer(payload: InvestmentTransferCreate, db: Session = Depends(get_db)):
    try:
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
def get_by_id(id: int, db: Session = Depends(get_db)):
    service = _get_service(db)
    result = service.get_by_id(id)
    if not result:
        return Response.error(_("INVESTMENT_LOG_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(result.model_dump(), _("INVESTMENT_LOG_FOUND"), 200, name)


@router.get("/investment_logs")
def list_all(db: Session = Depends(get_db)):
    service = _get_service(db)
    results = service.get_all()
    return Response.ok_data([r.model_dump() for r in results], _("INVESTMENT_LOG_LIST"), 200, name)


@router.patch("/investment_logs/{id:int}")
def update(id: int, payload: InvestmentLogUpdate, db: Session = Depends(get_db)):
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
def delete(id: int, db: Session = Depends(get_db)):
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
