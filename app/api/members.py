"""Admin routes for the member list. Each admin sees only their own church."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.logger import get_logger
from app.db.session import get_db
from app.schemas.members import Member, MemberUpdate, RoleOption
from app.services import members as member_service

router = APIRouter(prefix="/admin", tags=["members"])
logger = get_logger("app.api.members")


@router.get("/members", response_model=list[Member])
def list_members(
    admin_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """List everyone registered in the admin's church, A to Z by surname."""
    return member_service.list_members(db, admin_user["tenant_id"], admin_user["user_id"])


@router.get("/roles", response_model=list[RoleOption])
def list_roles(
    _admin_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """List the roles an admin can give to a member."""
    return member_service.list_roles(db)


@router.patch("/members/{user_id}", response_model=Member)
def update_member(
    user_id: uuid.UUID,
    request: MemberUpdate,
    admin_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Change a member's role, or activate or deactivate their account."""
    changes = request.model_dump(exclude_unset=True)
    try:
        member = member_service.update_member(
            db, admin_user["tenant_id"], admin_user["user_id"], str(user_id), changes
        )
    except member_service.MemberNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found") from exc
    except member_service.MemberChangeRefusedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    logger.info(
        "Member userid=%s changed by admin userid=%s: %s", user_id, admin_user["user_id"], changes
    )
    return member
