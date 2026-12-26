"""Admin routes for the church's own details, and the summary on the home screen."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.logger import get_logger
from app.db.session import get_db
from app.schemas.church import ChurchDetails
from app.services import church, duplicates, rota, serving, volunteering

router = APIRouter(prefix="/admin", tags=["church"])
logger = get_logger("app.api.church")

Admin = Annotated[dict, Depends(require_admin)]
Db = Annotated[Session, Depends(get_db)]


@router.get("/home")
def home(admin: Admin, db: Db) -> dict[str, Any]:
    """What the admin's home screen says under each menu item."""
    tenant_id = admin["tenant_id"]
    checks = serving.checks(db, tenant_id)
    return {
        "coming": rota.services(db, tenant_id)["coming"],
        "answers": volunteering.answers(db, tenant_id),
        "serving": serving.count_serving(db, tenant_id),
        "checks": [c["status"] for c in checks if c["needs_action"]],
        "duplicates": duplicates.count_to_check(db, tenant_id),
    }


@router.get("/church")
def details(admin: Admin, db: Db) -> dict[str, Any]:
    return church.details(db, admin["tenant_id"])


@router.get("/church/options")
def options(_admin: Admin, db: Db) -> dict[str, Any]:
    return church.options(db)


@router.put("/church")
def save(new: ChurchDetails, admin: Admin, db: Db) -> dict[str, Any]:
    saved = church.save(db, admin["tenant_id"], admin["user_id"], new)
    logger.info("Church details changed by admin userid=%s", admin["user_id"])
    return saved
