"""Guests: people from outside the church who do a job, such as a visiting speaker.

A guest is a row in `guest` and never in `party`, so they can't get a login and are not in
the directory or any list of people. The church keeps them for the next time. Putting them
on a date is in `app/services/rota.py`. As there, the church and `by` always come from the
signed-in admin.
"""

from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.guests import GuestDetails, RotaGuest
from app.services.errors import NotFoundError, RefusedError

GONE = "This guest is not in your list any more. Go back and choose again."


def guests(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    """The guests an admin can choose again, A to Z."""
    rows = db.execute(
        text(
            "SELECT guestid AS guest_id, guestname AS name, comesfrom AS comes_from, phone "
            "FROM public.guest WHERE tenantid = CAST(:tenant_id AS uuid) AND islisted "
            "ORDER BY lower(guestname), guestid"
        ),
        {"tenant_id": tenant_id},
    )
    return [dict(row) for row in rows.mappings()]


def change_guest(
    db: Session, tenant_id: str, by: str, guest_id: int, details: GuestDetails
) -> dict[str, str]:
    """Correct the details, on every rota the guest is on."""
    same = _same_guest(db, tenant_id, details)
    if same != guest_id and same in [g["guest_id"] for g in guests(db, tenant_id)]:
        raise RefusedError("Another guest has this name and comes from the same place.")
    saved = db.execute(
        text(
            "UPDATE public.guest SET guestname = :name, comesfrom = :comes_from, phone = :phone, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE guestid = :id AND tenantid = CAST(:tenant_id AS uuid) AND islisted"
        ),
        {**details.model_dump(), "by": by, "id": guest_id, "tenant_id": tenant_id},
    )
    if saved.rowcount == 0:
        raise NotFoundError(GONE)
    db.commit()
    return {"message": "Saved"}


def remove_guest(db: Session, tenant_id: str, by: str, guest_id: int) -> dict[str, str]:
    """Take a guest off the list and off coming rotas.

    Rotas from the past keep the name. The phone number is always deleted.
    """
    params = {"id": guest_id, "tenant_id": tenant_id, "by": by, "today": date.today()}
    found = db.execute(
        text(
            "UPDATE public.guest SET islisted = false, phone = NULL, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) "
            "WHERE guestid = :id AND tenantid = CAST(:tenant_id AS uuid) AND islisted"
        ),
        params,
    )
    if found.rowcount == 0:
        raise NotFoundError(GONE)
    db.execute(
        text(
            "DELETE FROM public.activityassignment_guest "
            "WHERE guestid = :id AND assignmentdate >= :today"
        ),
        params,
    )
    db.execute(
        text(
            "DELETE FROM public.guest g WHERE g.guestid = :id AND NOT EXISTS "
            "(SELECT 1 FROM public.activityassignment_guest a WHERE a.guestid = g.guestid)"
        ),
        params,
    )
    db.commit()
    return {"message": "Saved"}


# ==============================================================================
# For the rota. None of these commit.
# ==============================================================================
def guests_on_rota(
    db: Session, service_ids: list[int], first: date, last: date
) -> list[dict[str, Any]]:
    """The guests at these services on these dates, A to Z, with their `job_id` and `day`."""
    rows = db.execute(
        text(
            "SELECT r.activitiesassignmentid AS job_id, r.assignmentdate AS day, "
            "g.guestid AS guest_id, g.guestname AS name, g.comesfrom AS comes_from, g.phone "
            "FROM public.activityassignment_guest r "
            "JOIN public.guest g USING (guestid) "
            "JOIN public.activitiesassignment a USING (activitiesassignmentid) "
            "WHERE a.servicescheduleid = ANY(:ids) AND r.assignmentdate BETWEEN :first AND :last "
            "ORDER BY lower(g.guestname), g.guestid"
        ),
        {"ids": service_ids, "first": first, "last": last},
    )
    return [dict(row) for row in rows.mappings()]


def chosen_guest(db: Session, tenant_id: str, choice: RotaGuest, by: str) -> int:
    """The `guestid` of the guest an admin chose or typed.

    Typing someone who was a guest before finds them again, so nobody is saved twice.
    """
    if choice.guest is None:
        if choice.guest_id not in [g["guest_id"] for g in guests(db, tenant_id)]:
            raise RefusedError(GONE)
        return choice.guest_id
    params = {**choice.guest.model_dump(), "tenant_id": tenant_id, "by": by,
              "id": _same_guest(db, tenant_id, choice.guest)}
    if params["id"] is not None:
        db.execute(
            text(
                "UPDATE public.guest SET islisted = true, phone = COALESCE(:phone, phone), "
                "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE guestid = :id"
            ),
            params,
        )
        return params["id"]
    return db.execute(
        text(
            "INSERT INTO public.guest (tenantid, guestname, comesfrom, phone, createdby) "
            "VALUES (CAST(:tenant_id AS uuid), :name, :comes_from, :phone, CAST(:by AS uuid)) "
            "RETURNING guestid"
        ),
        params,
    ).scalar_one()


def _same_guest(db: Session, tenant_id: str, details: GuestDetails) -> int | None:
    """The guest with this name who comes from the same place, also if they were removed."""
    return db.execute(
        text(
            "SELECT guestid FROM public.guest WHERE tenantid = CAST(:tenant_id AS uuid) "
            "AND lower(guestname) = lower(:name) "
            "AND lower(COALESCE(comesfrom, '')) = lower(COALESCE(:comes_from, '')) "
            "ORDER BY islisted DESC, guestid LIMIT 1"
        ),
        {"tenant_id": tenant_id, "name": details.name, "comes_from": details.comes_from},
    ).scalar()
