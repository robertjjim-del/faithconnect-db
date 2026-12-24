"""Routes for the family directory.

Members search and see families, and choose what others see of them. Admins add
family members who may have no login. Everyone sees only their own church.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_member
from app.core.logger import get_logger
from app.db.session import get_db
from app.schemas.directory import (
    FamilyMemberDetails,
    LinkedFamilyMember,
    ListingUpdate,
    NewFamilyMember,
)
from app.services import directory as service

router = APIRouter(tags=["directory"])
logger = get_logger("app.api.directory")

Member = Annotated[dict, Depends(require_member)]
Admin = Annotated[dict, Depends(require_admin)]
Db = Annotated[Session, Depends(get_db)]


def not_found(_request: Request, _exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": "Person not found"}, status.HTTP_404_NOT_FOUND)


def refused(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status.HTTP_409_CONFLICT)


# --- Members ---
@router.get("/directory")
def listed_adults(member: Member, db: Db) -> list[dict[str, Any]]:
    """The listed adults of the member's church. The app searches in this list."""
    return service.listed_adults(db, member["tenant_id"])


@router.get("/directory/me")
def my_listing(member: Member, db: Db) -> dict[str, Any]:
    """The member's own details and choices, and those for their children."""
    return service.my_listing(db, member["tenant_id"], member["user_id"])


@router.put("/directory/me")
def save_my_listing(update: ListingUpdate, member: Member, db: Db) -> dict[str, Any]:
    saved = service.save_my_listing(db, member["tenant_id"], member["user_id"], update)
    logger.info("Directory listing saved by userid=%s", member["user_id"])
    return saved


@router.get("/directory/{party_id}")
def family_page(party_id: int, member: Member, db: Db) -> dict[str, Any]:
    """One listed adult with the family members and details that were agreed to."""
    return service.family_page(db, member["tenant_id"], party_id)


# --- Admins ---
@router.get("/admin/members/{user_id}/family")
def admin_family(user_id: uuid.UUID, admin: Admin, db: Db) -> dict[str, Any]:
    return service.admin_family(db, admin["tenant_id"], str(user_id))


@router.post("/admin/members/{user_id}/family", status_code=status.HTTP_201_CREATED)
def add_family_member(
    user_id: uuid.UUID, new: LinkedFamilyMember | NewFamilyMember, admin: Admin, db: Db
) -> dict[str, Any]:
    """Add a husband, wife or child. Send `user_id` for someone who has a login."""
    family = service.add_family_member(db, admin["tenant_id"], admin["user_id"], str(user_id), new)
    logger.info("Family member added for userid=%s by admin userid=%s", user_id, admin["user_id"])
    return family


@router.delete("/admin/members/{user_id}/family/{party_id}")
def remove_family_member(user_id: uuid.UUID, party_id: int, admin: Admin, db: Db) -> dict[str, Any]:
    service.remove_family_member(
        db, admin["tenant_id"], admin["user_id"], str(user_id), party_id
    )
    logger.info("Family member partyid=%s removed by admin userid=%s", party_id, admin["user_id"])
    return service.admin_family(db, admin["tenant_id"], str(user_id))


@router.put("/admin/family/{party_id}", status_code=status.HTTP_200_OK)
def update_family_member(
    party_id: int, details: FamilyMemberDetails, admin: Admin, db: Db
) -> dict[str, str]:
    service.update_family_member(db, admin["tenant_id"], admin["user_id"], party_id, details)
    logger.info("Family member partyid=%s changed by admin userid=%s", party_id, admin["user_id"])
    return {"message": "Saved"}


@router.post("/admin/family/{party_id}/hide")
def hide(party_id: int, admin: Admin, db: Db) -> dict[str, str]:
    """Take someone out of the directory at once, for example for their safety."""
    service.hide(db, admin["tenant_id"], admin["user_id"], party_id)
    logger.info("Directory listing partyid=%s hidden by admin userid=%s", party_id, admin["user_id"])
    return {"message": "Hidden"}
