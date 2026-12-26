"""Routes for services and rotas. Everyone sees only their own church."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_member
from app.core.logger import get_logger
from app.db.session import get_db
from app.schemas.rota import (
    Answer, JobChange, NewJob, NewService, RotaPerson, ServiceChange, StopJob,
)
from app.services import people, rota

router = APIRouter(tags=["rota"])
logger = get_logger("app.api.rota")

Member = Annotated[dict, Depends(require_member)]
Admin = Annotated[dict, Depends(require_admin)]
Db = Annotated[Session, Depends(get_db)]


# --- Members ---
@router.get("/my-rota")
def my_rota(member: Member, db: Db) -> list[dict[str, Any]]:
    """The dates on which the member and their children under 18 serve, from today on."""
    return rota.my_rota(db, member["tenant_id"], member["user_id"])


@router.put("/my-rota/{job_id}/{party_id}/{day}")
def answer(
    job_id: int, party_id: int, day: date, said: Answer, member: Member, db: Db
) -> list[dict[str, Any]]:
    """Accept or decline a job for a child. Only a parent can do this."""
    return rota.answer(
        db, member["tenant_id"], member["user_id"], job_id, party_id, day, said.is_accepted
    )


# --- Admins ---
@router.get("/admin/people")
def people_to_choose(admin: Admin, db: Db, under_18s: bool = False) -> list[dict[str, Any]]:
    """The people who can be given a job or a role. Under 18s only for a job open to them."""
    return people.people_to_choose(db, admin["tenant_id"], under_18s)


@router.get("/admin/services")
def services(admin: Admin, db: Db) -> dict[str, Any]:
    return rota.services(db, admin["tenant_id"])


@router.get("/admin/services/options")
def options(_admin: Admin, db: Db) -> dict[str, Any]:
    return rota.options(db)


@router.post("/admin/services", status_code=status.HTTP_201_CREATED)
def add_service(new: NewService, admin: Admin, db: Db) -> dict[str, Any]:
    found = rota.add_service(db, admin["tenant_id"], admin["user_id"], new)
    logger.info("Service added by admin userid=%s", admin["user_id"])
    return found


@router.put("/admin/services/{service_id}")
def change_service(
    service_id: int, change: ServiceChange, admin: Admin, db: Db
) -> dict[str, Any]:
    return rota.change_service(db, admin["tenant_id"], admin["user_id"], service_id, change)


@router.post("/admin/services/{service_id}/stop")
def stop_service(service_id: int, admin: Admin, db: Db) -> dict[str, Any]:
    """Stop a weekly service from today, or take off a special one. Rotas from the past are kept."""
    found = rota.stop_service(db, admin["tenant_id"], admin["user_id"], service_id)
    logger.info("Service id=%s stopped by admin userid=%s", service_id, admin["user_id"])
    return found


@router.get("/admin/services/{service_id}/rota/{day}")
def rota_of_date(service_id: int, day: date, admin: Admin, db: Db) -> dict[str, Any]:
    return rota.rota(db, admin["tenant_id"], service_id, day)


@router.post("/admin/services/{service_id}/jobs", status_code=status.HTTP_201_CREATED)
def add_job(service_id: int, new: NewJob, admin: Admin, db: Db) -> dict[str, str]:
    return rota.add_job(
        db, admin["tenant_id"], admin["user_id"], service_id, new.activity_type_id
    )


@router.put("/admin/jobs/{job_id}")
def change_job(job_id: int, change: JobChange, admin: Admin, db: Db) -> dict[str, str]:
    """Open a job to under 18s, or keep it for adults."""
    saved = rota.change_job(
        db, admin["tenant_id"], admin["user_id"], job_id, change.open_to_under_18s
    )
    logger.info("Job id=%s open_to_under_18s=%s by admin userid=%s",
                job_id, change.open_to_under_18s, admin["user_id"])
    return saved


@router.post("/admin/jobs/{job_id}/stop")
def stop_job(job_id: int, stop: StopJob, admin: Admin, db: Db) -> dict[str, str]:
    saved = rota.stop_job(db, admin["tenant_id"], admin["user_id"], job_id, stop.from_date)
    logger.info("Job id=%s stopped by admin userid=%s", job_id, admin["user_id"])
    return saved


@router.post("/admin/jobs/{job_id}/people", status_code=status.HTTP_201_CREATED)
def add_person(job_id: int, choice: RotaPerson, admin: Admin, db: Db) -> dict[str, str]:
    return rota.add_person(db, admin["tenant_id"], admin["user_id"], job_id, choice)


@router.delete("/admin/jobs/{job_id}/people/{party_id}/{day}")
def remove_person(job_id: int, party_id: int, day: date, admin: Admin, db: Db) -> dict[str, str]:
    return rota.remove_person(db, admin["tenant_id"], job_id, party_id, day)
