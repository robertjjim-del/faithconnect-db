"""Admin routes for the church's own details, and the summary on the home screen."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.logger import get_logger
from app.db.session import get_db
from app.schemas.church import ChurchDetails
from app.services import church, directory, duplicates, serving, signups, volunteering

router = APIRouter(prefix="/admin", tags=["church"])
logger = get_logger("app.api.church")

Admin = Annotated[dict, Depends(require_admin)]
Db = Annotated[Session, Depends(get_db)]


@router.get("/home")
def home(admin: Admin, db: Db) -> dict[str, Any]:
    """What waits for an admin, for the home screen and the numbers in the menu."""
    tenant_id = admin["tenant_id"]
    return {
        "answers": volunteering.answers(db, tenant_id),
        "to_fill": volunteering.empty_jobs(db, tenant_id),
        "requests": [
            {key: r[key] for key in ("party_id", "kind", "name", "relationship", "family_of")}
            for r in directory.family_requests(db, tenant_id)["requests"]
        ],
        "checks": [
            {key: c[key] for key in ("id", "name", "type", "status")}
            for c in serving.checks(db, tenant_id) if c["needs_action"]
        ],
        "duplicates": duplicates.count_to_check(db, tenant_id),
        "signups": signups.count_waiting(db, tenant_id),
    }


@router.get("/church")
def details(admin: Admin, db: Db) -> dict[str, Any]:
    return church.details(db, admin["tenant_id"])


@router.get("/church/options")
def options(admin: Admin, db: Db) -> dict[str, Any]:
    return church.options(db, admin["tenant_id"])


@router.put("/church")
def save(new: ChurchDetails, admin: Admin, db: Db) -> dict[str, Any]:
    saved = church.save(db, admin["tenant_id"], admin["user_id"], new)
    logger.info("Church details changed by admin userid=%s", admin["user_id"])
    return saved
