"""Admin routes for roles and safeguarding checks, for the admin's own church."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.logger import get_logger
from app.db.session import get_db
from app.schemas.serving import CheckDetails, NewCheck, NewRole, RoleDates
from app.services import serving

router = APIRouter(prefix="/admin", tags=["serving"])
logger = get_logger("app.api.serving")

Admin = Annotated[dict, Depends(require_admin)]
Db = Annotated[Session, Depends(get_db)]


# --- Roles ---
@router.get("/serving")
def roles(admin: Admin, db: Db) -> dict[str, Any]:
    return serving.roles(db, admin["tenant_id"])


@router.get("/serving/options")
def role_options(_admin: Admin, db: Db) -> list[dict[str, Any]]:
    return serving.role_options(db)


@router.post("/serving", status_code=status.HTTP_201_CREATED)
def give_role(new: NewRole, admin: Admin, db: Db) -> dict[str, Any]:
    found = serving.give_role(db, admin["tenant_id"], admin["user_id"], new)
    logger.info("Role id=%s given by admin userid=%s", new.role_id, admin["user_id"])
    return found


@router.put("/serving/{assignment_id}")
def change_role_dates(
    assignment_id: int, dates: RoleDates, admin: Admin, db: Db
) -> dict[str, Any]:
    return serving.change_role_dates(
        db, admin["tenant_id"], admin["user_id"], assignment_id, dates
    )


@router.delete("/serving/{assignment_id}")
def delete_role(assignment_id: int, admin: Admin, db: Db) -> dict[str, Any]:
    found = serving.delete_role(db, admin["tenant_id"], assignment_id)
    logger.info("Role assignment id=%s deleted by admin userid=%s", assignment_id, admin["user_id"])
    return found


# --- Safeguarding checks ---
@router.get("/checks")
def checks(admin: Admin, db: Db) -> list[dict[str, Any]]:
    return serving.checks(db, admin["tenant_id"])


@router.get("/checks/options")
def check_options(admin: Admin, db: Db) -> dict[str, Any]:
    return serving.check_options(db, admin["tenant_id"])


@router.post("/checks", status_code=status.HTTP_201_CREATED)
def add_check(new: NewCheck, admin: Admin, db: Db) -> list[dict[str, Any]]:
    found = serving.add_check(db, admin["tenant_id"], admin["user_id"], new)
    logger.info("Safeguarding check added by admin userid=%s", admin["user_id"])
    return found


@router.put("/checks/{check_id}")
def change_check(check_id: int, new: CheckDetails, admin: Admin, db: Db) -> list[dict[str, Any]]:
    found = serving.change_check(db, admin["tenant_id"], admin["user_id"], check_id, new)
    logger.info("Safeguarding check id=%s changed by admin userid=%s", check_id, admin["user_id"])
    return found


@router.delete("/checks/{check_id}")
def delete_check(check_id: int, admin: Admin, db: Db) -> list[dict[str, Any]]:
    found = serving.delete_check(db, admin["tenant_id"], check_id)
    logger.info("Safeguarding check id=%s deleted by admin userid=%s", check_id, admin["user_id"])
    return found
