"""Routes for services and rotas. Everyone sees only their own church."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_member
from app.core.logger import get_logger
from app.db.session import get_db
from app.schemas.rota import (
    Answer, JobChange, NewJob, NewOffer, NewService, OfferAnswer, RotaPerson, ServiceChange,
    StopJob,
)
from app.services import people, rota, volunteering

router = APIRouter(tags=["rota"])
logger = get_logger("app.api.rota")

Member = Annotated[dict, Depends(require_member)]
Admin = Annotated[dict, Depends(require_admin)]
Db = Annotated[Session, Depends(get_db)]


# --- Members ---
@router.get("/my-rota")
def my_rota(member: Member, db: Db, since: date | None = None) -> list[dict[str, Any]]:
    """The dates on which the member and their children under 18 serve.

    From today on, or from an earlier or later date with `since`.
    """
    return rota.my_rota(db, member["tenant_id"], member["user_id"], since)


@router.put("/my-rota/{job_id}/{party_id}/{day}")
def answer(
    job_id: int, party_id: int, day: date, said: Answer, member: Member, db: Db
) -> list[dict[str, Any]]:
    """Accept or decline a job for a child, or say that the member can't do their own."""
    return rota.answer(db, member["tenant_id"], member["user_id"], job_id, party_id, day, said)


@router.get("/services/calendar")
def calendar(first: date, last: date, member: Member, db: Db) -> list[dict[str, Any]]:
    """Every service on these dates, for the week and month views of members and admins."""
    return volunteering.calendar(db, member["tenant_id"], member["user_id"], first, last)


@router.get("/services/open-jobs")
def open_jobs(member: Member, db: Db) -> list[dict[str, Any]]:
    """Jobs in the next four weeks that nobody does yet."""
    return volunteering.open_jobs(db, member["tenant_id"], member["user_id"])


@router.get("/services/{service_id}/rota/{day}")
def who_is_serving(service_id: int, day: date, member: Member, db: Db) -> dict[str, Any]:
    return volunteering.who_is_serving(
        db, member["tenant_id"], member["user_id"], service_id, day)


@router.post("/services/jobs/{job_id}/offers", status_code=status.HTTP_201_CREATED)
def offer(job_id: int, new: NewOffer, member: Member, db: Db) -> dict[str, str]:
    return volunteering.offer(db, member["tenant_id"], member["user_id"], job_id, new)


@router.delete("/services/jobs/{job_id}/offers/{day}")
def take_back_offer(job_id: int, day: date, member: Member, db: Db) -> dict[str, str]:
    return volunteering.take_back(db, member["tenant_id"], member["user_id"], job_id, day)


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
    """Open a job to under 18s or to volunteers, or close it to them."""
    saved = rota.change_job(db, admin["tenant_id"], admin["user_id"], job_id, change)
    logger.info("Job id=%s changed (%s) by admin userid=%s", job_id, change, admin["user_id"])
    return saved


@router.post("/admin/jobs/{job_id}/stop")
def stop_job(job_id: int, stop: StopJob, admin: Admin, db: Db) -> dict[str, str]:
    saved = rota.stop_job(db, admin["tenant_id"], admin["user_id"], job_id, stop.from_date)
    logger.info("Job id=%s stopped by admin userid=%s", job_id, admin["user_id"])
    return saved


@router.post("/admin/jobs/{job_id}/people", status_code=status.HTTP_201_CREATED)
def add_person(job_id: int, choice: RotaPerson, admin: Admin, db: Db) -> dict[str, str]:
    return rota.add_person(db, admin["tenant_id"], admin["user_id"], job_id, choice)


@router.get("/admin/rota-answers")
def rota_answers(admin: Admin, db: Db) -> list[dict[str, Any]]:
    """People who can't do a job, and offers to do one, that wait for an admin."""
    return volunteering.answers(db, admin["tenant_id"])


@router.put("/admin/jobs/{job_id}/offers/{party_id}/{day}")
def answer_offer(
    job_id: int, party_id: int, day: date, said: OfferAnswer, admin: Admin, db: Db
) -> dict[str, str]:
    saved = volunteering.answer_offer(
        db, admin["tenant_id"], admin["user_id"], job_id, party_id, day, said.is_approved
    )
    logger.info("Offer for job id=%s is_approved=%s by admin userid=%s",
                job_id, said.is_approved, admin["user_id"])
    return saved


@router.delete("/admin/jobs/{job_id}/people/{party_id}/{day}")
def remove_person(job_id: int, party_id: int, day: date, admin: Admin, db: Db) -> dict[str, str]:
    return rota.remove_person(db, admin["tenant_id"], job_id, party_id, day)
