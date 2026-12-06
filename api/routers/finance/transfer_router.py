"""Router for Transfer endpoints."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from pydantic import ValidationError
from utils.i18n import _

from schemas.finance.transfer_schema import TransferCreate
from services.finance.transfer_service import TransferService
from db.database import get_db
from services.core.response_service import Response

router = APIRouter()
NAME = "transfers"


@router.post("/transfers")
def create(payload: TransferCreate, db: Session = Depends(get_db)):
    try:
        data = TransferCreate.model_validate(payload)
    except ValidationError as e:
        return Response.error(_("VALIDATION_ERROR"), e.errors(), 400, NAME)
    try:
        service = TransferService(db)
        result = service.create(data)
        return Response.ok_data(result.model_dump(), _("TRANSFER_CREATED"), 201, NAME)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, NAME)


@router.delete("/transfers/{transfer_id:int}")
def delete(transfer_id: int, db: Session = Depends(get_db)):
    try:
        service = TransferService(db)
        success = service.delete(transfer_id)
        if not success:
            return Response.error(_("TRANSFER_NOT_FOUND"), _("NONE"), 404, NAME)
        return Response.ok_message(_("TRANSFER_DELETED"), 204, NAME)
    except ValueError as e:
        return Response.error(_("INVALID_DATA"), str(e), 400, NAME)
    except Exception as e:
        return Response.error(_("DATABASE_ERROR"), str(e), 500, NAME)