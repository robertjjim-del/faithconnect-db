"""Admin routes for new logins, possible duplicates and person records.

Each admin sees and changes only their own church.
"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.logger import get_logger
from app.db.session import get_db
from app.schemas.duplicates import Invite, Merge, NewLogin, Pair
from app.services import duplicates, logins
from app.services.email import invites_by_email

router = APIRouter(tags=["duplicates"])
logger = get_logger("app.api.duplicates")

Admin = Annotated[dict, Depends(require_admin)]
Db = Annotated[Session, Depends(get_db)]


# --- New logins ---
@router.get("/register/options")
def options(_admin: Admin) -> dict[str, bool]:
    """Whether new members can get a link by email. If not, the admin enters a password."""
    return {"invites_by_email": invites_by_email()}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(
    new: NewLogin, admin: Admin, db: Db, response: Response, later: BackgroundTasks
) -> dict[str, Any]:
    """Create a login in the admin's own church, with the Member role.

    HTTP 201 means that it was created. HTTP 200 means that it was not: the
    `status` is "match" if the admin has to decide whether someone is the same
    person, or "waiting" if the admin chose to decide later.

    To create the first admin, run `python -m app.create_admin`.
    """
    try:
        answer, send_email = logins.register(
            db, admin["tenant_id"], admin["tenant_name"], admin["user_id"], new
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    logger.info("Registration by admin userid=%s: %s", admin["user_id"], answer["status"])
    if send_email:
        later.add_task(send_email)
    if answer["status"] != "created":
        response.status_code = status.HTTP_200_OK
        return answer
    return {
        "message": "Register Success",
        **answer,
        "tenant_id": admin["tenant_id"],
        "tenant_name": admin["tenant_name"],
    }


@router.delete("/admin/login-requests/{request_id}")
def drop_login_request(request_id: int, admin: Admin, db: Db) -> dict[str, str]:
    """Forget a login that was waiting for a decision."""
    duplicates.drop_login_request(db, admin["tenant_id"], request_id)
    return {"message": "Deleted"}


# --- People ---
@router.get("/admin/people-without-login")
def people_without_login(admin: Admin, db: Db) -> list[dict[str, Any]]:
    return duplicates.people_without_login(db, admin["tenant_id"])


@router.get("/admin/people/{party_id}")
def record(party_id: int, admin: Admin, db: Db) -> dict[str, Any]:
    return duplicates.record(db, admin["tenant_id"], party_id)


@router.get("/admin/members/{user_id}/record")
def member_record(user_id: uuid.UUID, admin: Admin, db: Db) -> dict[str, Any]:
    return duplicates.member_record(db, admin["tenant_id"], str(user_id))


@router.post("/admin/people/{party_id}/invite", status_code=status.HTTP_201_CREATED)
def invite(
    party_id: int, new: Invite, admin: Admin, db: Db, later: BackgroundTasks
) -> dict[str, Any]:
    """Create a login that is connected to this person from the start."""
    try:
        saved, send_email = logins.invite(
            db, admin["tenant_id"], admin["tenant_name"], admin["user_id"], party_id, new
        )
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "There is already a login with this email. If it belongs to the same person, look "
            "in Possible duplicates. If not, please use another email.",
        ) from exc
    if send_email:
        later.add_task(send_email)
    logger.info("Login for partyid=%s created by admin userid=%s", party_id, admin["user_id"])
    return saved


# --- Possible duplicates ---
@router.get("/admin/duplicates")
def possible_duplicates(admin: Admin, db: Db) -> dict[str, Any]:
    return duplicates.possible_duplicates(db, admin["tenant_id"])


@router.post("/admin/duplicates/compare")
def compare(pair: Pair, admin: Admin, db: Db) -> dict[str, Any]:
    """Two people side by side. Nothing is changed."""
    return duplicates.compare(db, admin["tenant_id"], pair)


@router.post("/admin/duplicates/different")
def different(pair: Pair, admin: Admin, db: Db) -> dict[str, str]:
    duplicates.mark_different(db, admin["tenant_id"], admin["user_id"], pair)
    logger.info("Two records kept apart by admin userid=%s", admin["user_id"])
    return {"message": "Saved"}


@router.post("/admin/duplicates/merge")
def merge(new: Merge, admin: Admin, db: Db) -> dict[str, Any]:
    """Join two records of one person. This can't be undone in the app."""
    saved = duplicates.merge(db, admin["tenant_id"], admin["user_id"], new)
    logger.info("Records merged into partyid=%s by admin userid=%s",
                saved["party_id"], admin["user_id"])
    return saved
