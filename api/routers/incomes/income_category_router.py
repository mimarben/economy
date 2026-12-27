"""Router for IncomesCategory endpoints following ISP."""
from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.incomes.income_category_schema import IncomeCategoryBase, IncomeCategoryCreate, IncomeCategoryUpdate
from schemas.core.export_schema import export_schema

from services.incomes.income_category_service import IncomesCategoryService
from db.database import get_db
from services.core.response_service import Response
# Ownership: no aplica — las categorías de ingreso son globales, no tienen user_id


router = APIRouter()
name = "income_categories"


def _get_service(db: Session) -> IncomesCategoryService:
    """Dependency: service bound to the request session."""
    return IncomesCategoryService(db)


@router.post("/income_categories")
def create(payload: IncomeCategoryCreate, db: Session = Depends(get_db)):
    try:
        data = IncomeCategoryCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("INCOME_CATEGORY_CREATED"), 201, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/income_categories/{id:int}")
def get_by_id(id: int, db: Session = Depends(get_db)):
    service = _get_service(db)
    result = service.get_by_id(id)
    if not result:
        return Response.error(_("INCOME_CATEGORY_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(result.model_dump(), _("INCOME_CATEGORY_FOUND"), 200, name)


@router.get("/income_categories")
def list_all(db: Session = Depends(get_db)):
    service = _get_service(db)
    results = service.get_all()
    return Response.ok_data([r.model_dump() for r in results], _("INCOME_CATEGORY_LIST"), 200, name)


@router.patch("/income_categories/{id:int}")
def update(id: int, payload: IncomeCategoryUpdate, db: Session = Depends(get_db)):
    try:
        data = IncomeCategoryUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        result = service.update(id, data)
        if not result:
            return Response.error(_("INCOME_CATEGORY_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_data(result.model_dump(), _("INCOME_CATEGORY_UPDATED"), 200, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.delete("/income_categories/{id:int}")
def delete(id: int, reassign_to: int | None = Query(default=None), db: Session = Depends(get_db)):
    try:
        service = _get_service(db)
        success = service.delete(id, reassign_to)
        if not success:
            return Response.error(_("INCOME_CATEGORY_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_message(_("INCOME_CATEGORY_DELETED"), 204, name)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/meta/income-category")
def get_meta():
    return export_schema(IncomeCategoryBase)
