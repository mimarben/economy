"""Router for Source endpoints following ISP.
NOTE: Sources are global entities (no user ownership).
"""
from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.finance.source_schema import SourceBase, SourceCreate, SourceUpdate
from schemas.core.export_schema import export_schema

from services.finance.source_service import SourceService
from services.core.response_service import Response
from services.logs.logger_service import setup_logger

from services.auth.auth_dependencies import get_current_user_id
from db.database import get_db


router = APIRouter()
NAME = "sources"


def _get_service(db: Session) -> SourceService:
    """Dependency: service bound to the request session."""
    return SourceService(db)


@router.post("/sources")
def create(
    payload: SourceCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — banks/sources are catalog data shared by all users.
    # current_user_id is accepted for consistency but not used to filter.
    try:
        data = SourceCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)
    try:
        service = _get_service(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("SOURCE_CREATED"), 201, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Unhandled error in create %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.get("/sources/{source_id:int}")
def get_by_id(
    source_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — banks/sources are catalog data shared by all users.
    # current_user_id is accepted for consistency but not used to filter.
    service = _get_service(db)
    result = service.get_by_id(source_id)
    if not result:
        return Response.error(_("SOURCE_NOT_FOUND"), _("NONE"), 404, NAME)
    return Response.ok_data(result.model_dump(), _("SOURCE_FOUND"), 200, NAME)


@router.get("/sources")
def list_all(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — banks/sources are catalog data shared by all users.
    # current_user_id is accepted for consistency but not used to filter.
    service = _get_service(db)
    results = service.get_all_unpaginated()
    return Response.ok_data([r.model_dump() for r in results], _("SOURCE_LIST"), 200, NAME)


@router.get("/sources/suggest")
def suggest_source(
    category_id: int | None = None,
    transaction_type: str | None = Query(default=None, alias="type"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — banks/sources are catalog data shared by all users.
    # current_user_id is accepted for consistency but not used to filter.
    source_service = SourceService(db)

    if not category_id or not transaction_type:
        return Response.error(_("INVALID_PARAMETERS"), _("SOURCE_SUGGEST_INVALID_PARAMS"), 400, NAME)

    try:
        suggested = source_service.suggest_source(category_id, transaction_type)
        if not suggested:
            return Response.error(_("SOURCE_NOT_FOUND"), _("NONE"), 404, NAME)
        return Response.ok_data(suggested.model_dump(), _("SOURCE_SUGGESTED"), 200, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Unhandled error in update %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.patch("/sources/{source_id:int}")
def update(
    source_id: int,
    payload: SourceUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — banks/sources are catalog data shared by all users.
    # current_user_id is accepted for consistency but not used to filter.
    try:
        data = SourceUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)
    try:
        service = _get_service(db)
        result = service.update(source_id, data)
        if not result:
            return Response.error(_("SOURCE_NOT_FOUND"), _("NONE"), 404, NAME)
        return Response.ok_data(result.model_dump(), _("SOURCE_UPDATED"), 200, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Unhandled error in update %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)


@router.delete("/sources/{source_id:int}")
def delete(
    source_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    # Ownership: global — banks/sources are catalog data shared by all users.
    # current_user_id is accepted for consistency but not used to filter.
    try:
        service = _get_service(db)
        success = service.delete(source_id)
        if not success:
            return Response.error(_("SOURCE_NOT_FOUND"), _("NONE"), 404, NAME)
        return Response.ok_message(_("SOURCE_DELETED"), 204, NAME)
    except Exception as e:
        logger = setup_logger(NAME or "default_error_source")
        logger.exception("Unhandled error in delete %s: %s", NAME, str(e))
        return Response.error(_("INTERNAL_ERROR"), _("UNEXPECTED_ERROR"), 500, NAME)

@router.get("/meta/source")
def get_source_meta():
    return export_schema(SourceBase)
