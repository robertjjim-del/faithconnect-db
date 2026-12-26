"""Routes for the family directory.

Members search and see families, and choose what others see of them. They add
their own family, which an admin approves. Admins can also add family members
themselves. Everyone sees only their own church.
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
    Approval,
    FamilyMemberDetails,
    LinkedFamilyMember,
    ListingUpdate,
    NewFamilyMember,
    SharingChoice,
)
from app.schemas.people import PersonChoice
from app.services import directory as service
from app.services import duplicates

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


@router.get("/directory/my-family")
def my_family(member: Member, db: Db) -> dict[str, Any]:
    return service.my_family(db, member["tenant_id"], member["user_id"])


@router.post("/directory/my-family", status_code=status.HTTP_201_CREATED)
def request_family_member(new: NewFamilyMember, member: Member, db: Db) -> dict[str, Any]:
    """Add a husband, wife or child, who is shown once an admin approves."""
    family = service.request_family_member(db, member["tenant_id"], member["user_id"], new)
    logger.info("Family member requested by userid=%s", member["user_id"])
    return family


@router.put("/directory/my-family/{party_id}")
def change_family_member(
    party_id: int, details: FamilyMemberDetails, member: Member, db: Db
) -> dict[str, Any]:
    """Change someone in the member's family. An admin approves it."""
    family = service.change_family_member(
        db, member["tenant_id"], member["user_id"], party_id, details
    )
    logger.info("Family change partyid=%s requested by userid=%s", party_id, member["user_id"])
    return family


@router.delete("/directory/my-family/{party_id}")
def leave_family(party_id: int, member: Member, db: Db) -> dict[str, Any]:
    """Take someone out of the member's family. For someone approved, an admin approves it."""
    family = service.leave_family(db, member["tenant_id"], member["user_id"], party_id)
    logger.info("Family removal partyid=%s requested by userid=%s", party_id, member["user_id"])
    return family


@router.delete("/directory/my-family/{party_id}/change")
def cancel_change(party_id: int, member: Member, db: Db) -> dict[str, Any]:
    """Take back a change or removal that is waiting for approval."""
    family = service.cancel_change(db, member["tenant_id"], member["user_id"], party_id)
    logger.info("Family change partyid=%s cancelled by userid=%s", party_id, member["user_id"])
    return family


@router.get("/directory/sharing")
def sharing(member: Member, db: Db) -> list[dict[str, Any]]:
    """The relatives the member can share jobs with. `is_asked` marks an open question."""
    return service.sharing(db, member["tenant_id"], member["user_id"])


@router.put("/directory/my-family/{party_id}/sharing")
def share_jobs(party_id: int, choice: SharingChoice, member: Member, db: Db) -> dict[str, Any]:
    """Both see each other's jobs once both agree, until one of them stops."""
    family = service.share_jobs(
        db, member["tenant_id"], member["user_id"], party_id, choice.is_sharing)
    logger.info("Sharing jobs with partyid=%s set to %s by userid=%s",
                party_id, choice.is_sharing, member["user_id"])
    return family


@router.get("/directory/{party_id}")
def family_page(party_id: int, member: Member, db: Db) -> dict[str, Any]:
    """One listed adult with the family members and details that were agreed to."""
    return service.family_page(db, member["tenant_id"], party_id)


# --- Admins ---
def _with_duplicates(
    db: Session, tenant_id: str, family: dict[str, Any], user_id: uuid.UUID
) -> dict[str, Any]:
    """Add the pairs to check for this login and everyone in the family."""
    own_id = family["party_id"]
    people = [PersonChoice(party_id=own_id) if own_id else PersonChoice(user_id=user_id)]
    people += [PersonChoice(party_id=m["party_id"]) for m in family["members"]]
    return {**family, "duplicates": duplicates.pairs_with(db, tenant_id, people)}


@router.get("/admin/members/{user_id}/family")
def admin_family(user_id: uuid.UUID, admin: Admin, db: Db) -> dict[str, Any]:
    family = service.admin_family(db, admin["tenant_id"], str(user_id))
    return _with_duplicates(db, admin["tenant_id"], family, user_id)


@router.get("/admin/family/{party_id}/login")
def family_login(party_id: int, admin: Admin, db: Db) -> dict[str, str]:
    """The login whose family someone in the directory belongs to."""
    return service.family_login(db, admin["tenant_id"], party_id)


@router.post("/admin/members/{user_id}/family", status_code=status.HTTP_201_CREATED)
def add_family_member(
    user_id: uuid.UUID, new: LinkedFamilyMember | NewFamilyMember, admin: Admin, db: Db
) -> dict[str, Any]:
    """Add a husband, wife or child. Send `user_id` for someone who has a login."""
    family = service.add_family_member(db, admin["tenant_id"], admin["user_id"], str(user_id), new)
    logger.info("Family member added for userid=%s by admin userid=%s", user_id, admin["user_id"])
    return _with_duplicates(db, admin["tenant_id"], family, user_id)


@router.delete("/admin/members/{user_id}/family/{party_id}")
def remove_family_member(user_id: uuid.UUID, party_id: int, admin: Admin, db: Db) -> dict[str, Any]:
    service.remove_family_member(
        db, admin["tenant_id"], admin["user_id"], str(user_id), party_id
    )
    logger.info("Family member partyid=%s removed by admin userid=%s", party_id, admin["user_id"])
    family = service.admin_family(db, admin["tenant_id"], str(user_id))
    return _with_duplicates(db, admin["tenant_id"], family, user_id)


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


@router.get("/admin/family-requests")
def family_requests(admin: Admin, db: Db) -> dict[str, Any]:
    """The people members added, changed or removed, waiting for approval."""
    found = service.family_requests(db, admin["tenant_id"])
    return duplicates.add_to_requests(db, admin["tenant_id"], found)


@router.post("/admin/family-requests/{party_id}/approve")
def approve(party_id: int, approval: Approval, admin: Admin, db: Db) -> dict[str, str]:
    service.approve(db, admin["tenant_id"], admin["user_id"], party_id, approval)
    logger.info("Family request partyid=%s approved by admin userid=%s", party_id, admin["user_id"])
    return {"message": "Approved"}


@router.post("/admin/family-requests/{party_id}/decline")
def decline(party_id: int, admin: Admin, db: Db) -> dict[str, str]:
    service.decline(db, admin["tenant_id"], admin["user_id"], party_id)
    logger.info("Family request partyid=%s declined by admin userid=%s", party_id, admin["user_id"])
    return {"message": "Declined"}
