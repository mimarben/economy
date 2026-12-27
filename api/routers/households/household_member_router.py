"""Router for HouseholdMember endpoints following ISP."""
from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.households.household_member_schema import HouseholdMemberBase, HouseholdMemberCreate, HouseholdMemberUpdate
from schemas.core.export_schema import export_schema

from services.households.household_member_service import HouseholdMemberService
from services.auth.auth_dependencies import get_current_user_id
from db.database import get_db
from services.core.response_service import Response
from models import HouseholdMember


router = APIRouter()
name = "household_members"


def _get_service(db: Session) -> HouseholdMemberService:
    """Dependency: service bound to the request session."""
    return HouseholdMemberService(db)


def _user_is_household_member(db: Session, household_id: int, user_id: int) -> bool:
    """Check if a user is a member of the given household."""
    return db.query(HouseholdMember.id).filter(
        HouseholdMember.household_id == household_id,
        HouseholdMember.user_id == user_id,
    ).first() is not None


@router.post("/household_members")
def create(
    payload: HouseholdMemberCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    try:
        data = HouseholdMemberCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        # Only existing household members can add new ones
        if not _user_is_household_member(db, data.household_id, current_user_id):
            return Response.error(_("HOUSEHOLD_NOT_FOUND"), _("NONE"), 404, name)
        service = _get_service(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("HOUSEHOLD_MEMBER_CREATED"), 201, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/household_members/{id:int}")
def get_by_id(
    id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Get a household member (own data only)."""
    service = _get_service(db)
    result = service.get_by_id_for_user(id, current_user_id)
    if not result:
        return Response.error(_("HOUSEHOLD_MEMBER_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(result.model_dump(), _("HOUSEHOLD_MEMBER_FOUND"), 200, name)


@router.get("/household_members")
def list_all(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """List household members (own data only)."""
    service = _get_service(db)
    results = service.get_all_for_user(current_user_id)
    return Response.ok_data([r.model_dump() for r in results], _("HOUSEHOLD_MEMBER_LIST"), 200, name)


@router.patch("/household_members/{id:int}")
def update(
    id: int,
    payload: HouseholdMemberUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Update a household member (own data only)."""
    try:
        data = HouseholdMemberUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        result = service.update_for_user(id, data, current_user_id)
        if not result:
            return Response.error(_("HOUSEHOLD_MEMBER_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_data(result.model_dump(), _("HOUSEHOLD_MEMBER_UPDATED"), 200, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.delete("/household_members/{id:int}")
def delete(
    id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Delete a household member (own data only)."""
    try:
        service = _get_service(db)
        success = service.delete_for_user(id, current_user_id)
        if not success:
            return Response.error(_("HOUSEHOLD_MEMBER_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_message(_("HOUSEHOLD_MEMBER_DELETED"), 204, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/meta/household-member")
def get_meta():
    return export_schema(HouseholdMemberBase)
