"""Admin routes for guests on the rota, for the admin's own church."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.logger import get_logger
from app.db.session import get_db
from app.schemas.guests import GuestDetails, RotaGuest
from app.services import guests, rota

router = APIRouter(prefix="/admin", tags=["guests"])
logger = get_logger("app.api.guests")

Admin = Annotated[dict, Depends(require_admin)]
Db = Annotated[Session, Depends(get_db)]


@router.get("/guests")
def all_guests(admin: Admin, db: Db) -> list[dict[str, Any]]:
    return guests.guests(db, admin["tenant_id"])


@router.put("/guests/{guest_id}")
def change_guest(guest_id: int, details: GuestDetails, admin: Admin, db: Db) -> dict[str, str]:
    return guests.change_guest(db, admin["tenant_id"], admin["user_id"], guest_id, details)


@router.delete("/guests/{guest_id}")
def remove_guest(guest_id: int, admin: Admin, db: Db) -> dict[str, str]:
    """Take a guest off the list and off coming rotas."""
    saved = guests.remove_guest(db, admin["tenant_id"], admin["user_id"], guest_id)
    logger.info("Guest id=%s removed by admin userid=%s", guest_id, admin["user_id"])
    return saved


@router.post("/jobs/{job_id}/guests", status_code=status.HTTP_201_CREATED)
def add_to_rota(job_id: int, choice: RotaGuest, admin: Admin, db: Db) -> dict[str, str]:
    """Put a guest on a job on one date."""
    return rota.add_guest(db, admin["tenant_id"], admin["user_id"], job_id, choice)


@router.delete("/jobs/{job_id}/guests/{guest_id}/{day}")
def take_off_rota(
    job_id: int, guest_id: int, day: date, admin: Admin, db: Db
) -> dict[str, str]:
    return rota.remove_guest(db, admin["tenant_id"], job_id, guest_id, day)
