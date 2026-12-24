"""Shared FastAPI dependencies for protected routes."""

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.repositories.user_repository import UserRepository
from app.services.roles import get_user_tenant_role


def require_member(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    """FastAPI dependency for routes that any member of a church may use.

    What it does:
        Checks the account status, church and role in the database on every call.
        The role inside the token is not trusted, because it stays valid for up
        to an hour after someone is demoted, disabled or removed.

    Usage:
        Add `member: dict = Depends(require_member)`. Raises HTTP 401 if the
        account is missing or disabled, and HTTP 403 if the caller has no church.
    """
    user = UserRepository(db).get_by_id(current_user["user_id"])
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is not active",
            headers={"WWW-Authenticate": "Bearer"},
        )

    membership = get_user_tenant_role(
        db,
        user_id=current_user["user_id"],
        tenant_id=current_user.get("tenant_id"),
    )
    if membership["tenant_name"] is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is not linked to a church",
        )

    return {**current_user, **membership}


def require_admin(member: dict = Depends(require_member)) -> dict:
    """FastAPI dependency that enforces tenant-admin access on protected routes.

    Usage:
        Add `admin_user: dict = Depends(require_admin)` to any admin-only
        endpoint. Raises HTTP 403 if the caller is not an admin, after the
        checks of `require_member`.
    """
    if member["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )

    return member
