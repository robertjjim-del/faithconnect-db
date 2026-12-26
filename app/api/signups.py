"""Registering with a church's QR code, and the admin's side of it.

The `/join` routes are open to anyone with the code, so they are limited and never say
whether someone is known already. Each admin sees and changes only their own church.
"""

from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.auth import _client_address
from app.api.deps import require_admin
from app.core.logger import get_logger
from app.core.rate_limit import join_by_address, join_by_user, join_number_by_user
from app.db.session import get_db
from app.schemas.signups import Approval, Confirmation, JoinSwitch, SignUp
from app.services import signups

router = APIRouter(tags=["signups"])
logger = get_logger("app.api.signups")

Admin = Annotated[dict, Depends(require_admin)]
Db = Annotated[Session, Depends(get_db)]


# --- For anyone with the code ---
@router.get("/join/{code}")
def church(code: str, db: Db) -> dict[str, str]:
    """The name of the church, so that people see that they are in the right place."""
    return {"church": signups.church_with(db, code)["name"]}


@router.post("/join/{code}")
def sign_up(code: str, new: SignUp, request: Request, db: Db) -> dict[str, Any]:
    """Register. The `status` is "check_email", with a `ticket`, or "waiting"."""
    join_by_address.add(_client_address(request))
    join_by_user.add(new.email)
    return signups.sign_up(db, code, new)


@router.post("/join/{code}/confirm")
def confirm(code: str, answer: Confirmation, db: Db) -> dict[str, Any]:
    join_number_by_user.add(signups.email_in(answer.ticket))
    return signups.confirm(db, code, answer.ticket, answer.number)


# --- For admins ---
@router.get("/admin/join-code")
def join_code(admin: Admin, db: Db) -> dict[str, Any]:
    return signups.join_code(db, admin["tenant_id"])


@router.put("/admin/join-code")
def switch(new: JoinSwitch, admin: Admin, db: Db) -> dict[str, Any]:
    """Turn the code on or off. The first time, this makes the code."""
    logger.info("QR code open=%s by admin userid=%s", new.is_open, admin["user_id"])
    return signups.set_open(db, admin["tenant_id"], admin["user_id"], new.is_open)


@router.post("/admin/join-code/replace")
def replace(admin: Admin, db: Db) -> dict[str, Any]:
    logger.info("QR code replaced by admin userid=%s", admin["user_id"])
    return signups.replace_code(db, admin["tenant_id"], admin["user_id"])


@router.get("/admin/sign-ups")
def waiting(admin: Admin, db: Db) -> list[dict[str, Any]]:
    """To decline one, use `DELETE /admin/login-requests/{request_id}`."""
    return signups.waiting(db, admin["tenant_id"])


@router.post("/admin/sign-ups/{request_id}/approve", status_code=status.HTTP_201_CREATED)
def approve(
    request_id: int, answer: Approval, admin: Admin, db: Db, response: Response,
    later: BackgroundTasks,
) -> dict[str, Any]:
    """Create the login. Like `POST /register`, HTTP 200 means that the admin must decide."""
    try:
        saved, send_email = signups.approve(
            db, admin["tenant_id"], admin["tenant_name"], admin["user_id"], request_id, answer
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    logger.info("Sign-up %s by admin userid=%s: %s", request_id, admin["user_id"], saved["status"])
    if send_email:
        later.add_task(send_email)
    if saved["status"] != "created":
        response.status_code = status.HTTP_200_OK
    return saved
