"""Router for InstrumentIdentifier endpoints following ISP."""
from fastapi import APIRouter, Depends, Query
from typing import Optional
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.investments.instrument_identifier_schema import (
    InstrumentIdentifierBase,
    InstrumentIdentifierCreate,
    InstrumentIdentifierUpdate
)
from schemas.core.export_schema import export_schema

from services.investments.instrument_identifier_service import InstrumentIdentifierService
from db.database import get_db
from services.core.response_service import Response


router = APIRouter()
name = "instrument_identifiers"


def _get_service(db: Session) -> InstrumentIdentifierService:
    """Dependency: service bound to the request session."""
    return InstrumentIdentifierService(db)


@router.post("/instrument_identifiers")
def create(payload: InstrumentIdentifierCreate, db: Session = Depends(get_db)):
    try:
        data = InstrumentIdentifierCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("INSTRUMENT_IDENTIFIER_CREATED"), 201, name)
    except ValueError as error:
        return Response.error(_("VALIDATION_ERROR"), str(error), 400, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/instrument_identifiers/{id:int}")
def get_by_id(id: int, db: Session = Depends(get_db)):
    service = _get_service(db)
    result = service.get_by_id(id)
    if not result:
        return Response.error(_("INSTRUMENT_IDENTIFIER_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(result.model_dump(), _("INSTRUMENT_IDENTIFIER_FOUND"), 200, name)


@router.get("/instrument_identifiers")
def list_all(
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
    instrument_id: int = Query(None, description="Filter by instrument ID"),
    db: Session = Depends(get_db)
):
    service = _get_service(db)
    if instrument_id:
        results = service.get_by_instrument(instrument_id)
    else:
        results = service.get_all(page=page, per_page=per_page)
    return Response.ok_data([r.model_dump() for r in results], _("INSTRUMENT_IDENTIFIER_LIST"), 200, name)


@router.patch("/instrument_identifiers/{id:int}")
def update(id: int, payload: InstrumentIdentifierUpdate, db: Session = Depends(get_db)):
    try:
        data = InstrumentIdentifierUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        result = service.update(id, data)
        if not result:
            return Response.error(_("INSTRUMENT_IDENTIFIER_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_data(result.model_dump(), _("INSTRUMENT_IDENTIFIER_UPDATED"), 200, name)
    except ValueError as error:
        return Response.error(_("VALIDATION_ERROR"), str(error), 400, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.delete("/instrument_identifiers/{id:int}")
def delete(id: int, db: Session = Depends(get_db)):
    try:
        service = _get_service(db)
        success = service.delete(id)
        if not success:
            return Response.error(_("INSTRUMENT_IDENTIFIER_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_message(_("INSTRUMENT_IDENTIFIER_DELETED"), 204, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/meta/instrument-identifier")
def get_meta():
    return export_schema(InstrumentIdentifierBase)
