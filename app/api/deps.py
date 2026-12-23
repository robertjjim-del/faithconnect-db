"""Shared FastAPI dependencies for protected routes."""

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.repositories.user_repository import UserRepository
from app.services.roles import get_user_tenant_role


def require_admin(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    """FastAPI dependency that enforces tenant-admin access on protected routes.

    What it does:
        Checks the account status and role in the database on every call. The
        role inside the token is not trusted, because it stays valid for up to
        an hour after an admin is demoted or disabled.

    Usage:
        Add `admin_user: dict = Depends(require_admin)` to any admin-only
        endpoint. Raises HTTP 401 if the account is missing or disabled, and
        HTTP 403 if the caller is not an admin.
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
    if membership["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )

    return {**current_user, **membership}
