"""Router for Household endpoints following ISP."""
from fastapi import APIRouter, Body, Depends, Query, Request
from typing import Any
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.households.household_schema import HouseholdBase, HouseholdCreate, HouseholdUpdate
from schemas.core.export_schema import export_schema

from services.households.household_service import HouseholdService
from services.households.household_member_service import HouseholdMemberService
from services.auth.auth_dependencies import get_current_user_id
from db.database import get_db
from services.core.response_service import Response
from schemas.households.household_member_schema import HouseholdMemberCreate
from models.core.enums import RoleEnum


router = APIRouter()
name = "households"


def _get_service(db: Session) -> HouseholdService:
    """Dependency: service bound to the request session."""
    return HouseholdService(db)


@router.post("/households")
def create(
    payload: HouseholdCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    try:
        data = HouseholdCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        result = service.create(data)
        # Associate the creator as a member (owner role) of the new household
        member_service = HouseholdMemberService(db)
        member_data = HouseholdMemberCreate(
            role=RoleEnum.owner,
            household_id=result.id,
            user_id=current_user_id,
            active=True,
        )
        member_service.create(member_data)
        return Response.ok_data(result.model_dump(), _("HOUSEHOLD_CREATED"), 201, name)
    except Exception as e:
        db.rollback()
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.get("/households/{id:int}")
def get_by_id(
    id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Get a household — user must be a member of it."""
    service = _get_service(db)
    result = service.get_by_id_for_user(id, current_user_id)
    if not result:
        return Response.error(_("HOUSEHOLD_NOT_FOUND"), _("NONE"), 404, name)
    return Response.ok_data(result.model_dump(), _("HOUSEHOLD_FOUND"), 200, name)


@router.get("/households")
def list_all(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """List households where the current user is a member."""
    service = _get_service(db)
    results = service.get_all_for_user(current_user_id)
    return Response.ok_data([r.model_dump() for r in results], _("HOUSEHOLD_LIST"), 200, name)


@router.get("/households/members-for-all")
def get_members_for_all(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Get all members grouped by household for all households where user is a member."""
    service = _get_service(db)
    member_service = HouseholdMemberService(db)
    
    # Get all households where user is a member
    households = service.get_all_for_user(current_user_id)
    household_ids = [h.id for h in households]
    
    if not household_ids:
        return Response.ok_data([], _("NONE"), 200, name)
    
    # Get all members for these households
    members = member_service.get_all_for_households(household_ids)
    
    return Response.ok_data([m.model_dump() for m in members], _("HOUSEHOLD_MEMBER_LIST"), 200, name)


@router.patch("/households/{id:int}")
def update(
    id: int,
    payload: HouseholdUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Update a household — user must be a member of it."""
    try:
        data = HouseholdUpdate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, name)
    try:
        service = _get_service(db)
        # Verify the user is a member of this household
        household = service.get_by_id_for_user(id, current_user_id)
        if not household:
            return Response.error(_("HOUSEHOLD_NOT_FOUND"), _("NONE"), 404, name)
        result = service.update(id, data)
        if not result:
            return Response.error(_("HOUSEHOLD_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_data(result.model_dump(), _("HOUSEHOLD_UPDATED"), 200, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)


@router.delete("/households/{id:int}")
def delete(
    id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """Delete a household — user must be a member of it."""
    try:
        service = _get_service(db)
        success = service.delete_for_user(id, current_user_id)
        if not success:
            return Response.error(_("HOUSEHOLD_NOT_FOUND"), _("NONE"), 404, name)
        return Response.ok_message(_("HOUSEHOLD_DELETED"), 204, name)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, name)



@router.get("/meta/household")
def get_meta():
    return export_schema(HouseholdBase)
