"""What members see of the services, their offers to help, and what waits for an admin.

An offer is a row in `activityassignment_offer`. It puts nobody on the rota until an
admin approves it. The rules of the rota itself are in `app/services/rota.py`, and as
there, the church and the user always come from the signed-in user.

Members see who is serving, with only the first name of someone under 18. They see the
name of a guest and where they come from, but not the phone number. They never see who
declined or who offered.
"""

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.people import PersonChoice
from app.schemas.rota import NewOffer
from app.services.directory import _party_for_user, _party_of_user
from app.services.errors import NotFoundError, RefusedError
from app.services.guests import guests_on_rota
from app.services.people import chosen_person
from app.services.rota import (
    COMING, _filled, _is_needed, _is_under_18, _jobs, _service, _services, _takes_place,
    needed_job, offer_state, put_on_rota, shown_name,
)

# A month with the days around it that fill its first and last week.
LONGEST_CALENDAR = timedelta(days=42)


# ==============================================================================
# What members see
# ==============================================================================
def calendar(
    db: Session, tenant_id: str, user_id: str, first: date, last: date
) -> list[dict[str, Any]]:
    """Each service on each of these dates, in order.

    `to_fill` counts the jobs nobody does yet, and `to_offer` those of them that are open
    to volunteers. Both are 0 for a date in the past, which can't be filled. `is_mine` is true if the member serves there.
    """
    if not first <= last < first + LONGEST_CALENDAR:
        raise RefusedError("Please choose at most six weeks.")
    services = _services(db, tenant_id)
    ids = [s["id"] for s in services]
    jobs, filled = _jobs(db, ids), _filled(db, ids, first, last)
    mine = {
        (row.service_id, row.day) for row in db.execute(
            text(
                "SELECT a.servicescheduleid AS service_id, i.assignmentdate AS day "
                "FROM public.activityassignment_individual i "
                "JOIN public.activitiesassignment a USING (activitiesassignmentid) "
                "WHERE i.partyid = :me AND i.assignmentdate BETWEEN :first AND :last "
                "AND i.isaccepted IS NOT FALSE"
            ),
            {"me": _party_of_user(db, tenant_id, user_id), "first": first, "last": last},
        )
    }
    today = date.today()
    found = []
    for n in range((last - first).days + 1):
        day = first + timedelta(days=n)
        for service in services:
            if not _takes_place(service, day):
                continue
            needed = [j for j in jobs[service["id"]] if _is_needed(j, day)]
            empty = [] if day < today else [j for j in needed if (j["id"], day) not in filled]
            found.append({
                "service_id": service["id"], "date": day,
                **{key: service[key] for key in ("name", "start", "end", "special")},
                "jobs": len(needed), "is_mine": (service["id"], day) in mine,
                "to_fill": len(empty), "to_offer": sum(j["open_to_volunteers"] for j in empty),
            })
    return sorted(found, key=lambda s: (s["date"], s["start"], s["name"]))


def who_is_serving(
    db: Session, tenant_id: str, user_id: str, service_id: int, day: date
) -> dict[str, Any]:
    """The jobs of a service on one date, with who does them.

    `me` says how the member is connected to the job: "serving" or "declined", or for
    their offer "waiting" or "refused". `note` is then their own message.
    """
    service = _service(db, tenant_id, service_id)
    if not _takes_place(service, day):
        raise NotFoundError("This service does not take place on that date")
    me, is_past = _party_of_user(db, tenant_id, user_id), day < date.today()
    is_under_18 = _is_under_18(db, me)
    people = defaultdict(list)
    mine: dict[int, tuple[str, str | None]] = {}
    params = {"id": service_id, "day": day, "me": me}
    for row in db.execute(
        text(
            "SELECT o.activitiesassignmentid AS job_id, o.isapproved, o.offernote AS note "
            "FROM public.activityassignment_offer o "
            "JOIN public.activitiesassignment a USING (activitiesassignmentid) "
            "WHERE a.servicescheduleid = :id AND o.assignmentdate = :day AND o.partyid = :me "
            "AND o.isapproved IS NOT TRUE"
        ),
        params,
    ):
        mine[row.job_id] = (offer_state(row.isapproved), row.note)
    for row in db.execute(
        text(
            "SELECT i.activitiesassignmentid AS job_id, p.partyid, p.partyname, p.isunder18, "
            "i.isaccepted, i.declinenote AS note, i.answeredby::text AS answered_by "
            "FROM public.activityassignment_individual i "
            "JOIN public.activitiesassignment a USING (activitiesassignmentid) "
            "JOIN public.party p ON p.partyid = i.partyid "
            "WHERE a.servicescheduleid = :id AND i.assignmentdate = :day "
            "ORDER BY lower(p.partyname), p.partyid"
        ),
        params,
    ):
        declined = row.isaccepted is False
        if row.partyid == me:
            own_note = row.note if row.answered_by == user_id else None
            mine[row.job_id] = ("declined" if declined else "serving", own_note)
        elif not declined:
            people[row.job_id].append(shown_name(row.partyname, row.isunder18))
    guests = defaultdict(list)
    for guest in guests_on_rota(db, [service_id], day, day):
        guests[guest["job_id"]].append(
            {"name": guest["name"], "comes_from": guest["comes_from"]})
    jobs = []
    for job in _jobs(db, [service_id])[service_id]:
        state, message = mine.get(job["id"], (None, None))
        is_filled = bool(people[job["id"]] or guests[job["id"]]) or state == "serving"
        # A job nobody did on a past date may not have existed then.
        if not is_filled and (is_past or not _is_needed(job, day)):
            continue
        jobs.append({
            "id": job["id"], "name": job["name"], "people": people[job["id"]],
            "guests": guests[job["id"]], "me": state, "note": message,
            "can_offer": job["open_to_volunteers"]
            and not (is_past or is_filled or state or is_under_18),
        })
    return {
        **{key: service[key] for key in ("id", "name", "start", "end", "special")},
        "date": day, "is_past": is_past, "jobs": jobs, "party_id": me,
        # A parent answers for someone under 18.
        "can_decline": not (is_past or is_under_18),
    }


def open_jobs(db: Session, tenant_id: str, user_id: str) -> list[dict[str, Any]]:
    """The jobs in the next four weeks that nobody does and the member can offer to do."""
    me = _party_of_user(db, tenant_id, user_id)
    if _is_under_18(db, me):
        return []
    # Jobs they declined or offered to do already.
    answered = {
        tuple(row) for row in db.execute(
            text(
                "SELECT activitiesassignmentid, assignmentdate "
                "FROM public.activityassignment_individual WHERE partyid = :me "
                "UNION SELECT activitiesassignmentid, assignmentdate "
                "FROM public.activityassignment_offer WHERE partyid = :me "
                "AND isapproved IS NOT TRUE"
            ),
            {"me": me},
        )
    }
    keys = ("date", "job_id", "job", "service_id", "service", "start")
    return [
        {key: job[key] for key in keys} for job in empty_jobs(db, tenant_id)
        if job["open_to_volunteers"] and (job["job_id"], job["date"]) not in answered
    ]


def empty_jobs(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    """Every job in the next four weeks that nobody does, in order. For admins."""
    today = date.today()
    services = _services(db, tenant_id)
    ids = [s["id"] for s in services]
    jobs, filled = _jobs(db, ids), _filled(db, ids, today, today + COMING)
    found = []
    for n in range(COMING.days + 1):
        day = today + timedelta(days=n)
        found += [
            {"date": day, "job_id": job["id"], "job": job["name"], "service_id": service["id"],
             "service": service["name"], "start": service["start"],
             **{key: job[key] for key in (
                 "open_to_under_18s", "open_to_volunteers", "allows_guests")}}
            for service in services if _takes_place(service, day)
            for job in jobs[service["id"]]
            if _is_needed(job, day) and (job["id"], day) not in filled
        ]
    return sorted(found, key=lambda j: (j["date"], j["start"], j["service"]))


def offer(
    db: Session, tenant_id: str, user_id: str, job_id: int, new: NewOffer
) -> dict[str, str]:
    """Offer to do a job that is open to volunteers and that nobody does yet."""
    # This locks the job, so that nobody is put on it meanwhile.
    job = needed_job(db, tenant_id, job_id, new.date)
    me = _party_of_user(db, tenant_id, user_id)
    if _is_under_18(db, me):
        raise RefusedError("You are under 18, so please ask your church admin.")
    if me is None:
        me = _party_for_user(db, tenant_id, user_id, user_id)
    params = {"job_id": job_id, "me": me, "day": new.date, "note": new.note, "by": user_id}
    if (job_id, new.date) in _filled(db, [job["service_id"]], new.date, new.date):
        raise RefusedError("Someone is doing this job already. Thank you for offering.")
    if not job["open_to_volunteers"]:
        raise RefusedError("This job is not open to volunteers. Please speak to your church admin.")
    if _is_on_rota(db, job_id, me, new.date):
        raise RefusedError("You said that you can't do this job. You can change that instead.")
    saved = db.execute(
        text(
            "INSERT INTO public.activityassignment_offer AS o "
            "(activitiesassignmentid, partyid, assignmentdate, offernote, createdby) "
            "VALUES (:job_id, :me, :day, :note, CAST(:by AS uuid)) "
            # An approved offer is over once an admin took the member off the rota again.
            "ON CONFLICT (activitiesassignmentid, partyid, assignmentdate) DO UPDATE SET "
            "offernote = EXCLUDED.offernote, isapproved = NULL, lastupdateddate = now(), "
            "lastupdatedby = EXCLUDED.createdby WHERE o.isapproved IS NOT FALSE"
        ),
        params,
    )
    if saved.rowcount == 0:
        raise RefusedError("Your church admin has answered this already. Please speak to them.")
    db.commit()
    return {"message": "Saved"}


def take_back(
    db: Session, tenant_id: str, user_id: str, job_id: int, day: date
) -> dict[str, str]:
    """Take back an offer that no admin has answered yet."""
    saved = db.execute(
        text(
            "DELETE FROM public.activityassignment_offer WHERE activitiesassignmentid = :job_id "
            "AND partyid = :me AND assignmentdate = :day AND isapproved IS NULL"
        ),
        {"job_id": job_id, "me": _party_of_user(db, tenant_id, user_id), "day": day},
    )
    if saved.rowcount == 0:
        raise RefusedError("Your church admin has answered this already. Please look again.")
    db.commit()
    return {"message": "Saved"}


# ==============================================================================
# What waits for an admin
# ==============================================================================
def answers(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    """People who can't do a job, and offers to do one, from today on.

    `kind` is "declined" or "offer". `is_filled` says that someone else is on the job.
    """
    rows = db.execute(
        text(
            """
            SELECT w.kind, w.job_id, w.party_id, w.day, w.note, p.partyname AS name,
                   p.isunder18 IS TRUE AS is_under_18, a.servicescheduleid AS service_id,
                   a.openunder18 AS open_to_under_18s, t.allowsguests AS allows_guests,
                   t.activitytype_name AS job,
                   EXISTS (
                       SELECT 1 FROM public.activityassignment_individual other
                       WHERE other.activitiesassignmentid = w.job_id
                         AND other.assignmentdate = w.day AND other.isaccepted IS NOT FALSE
                   ) OR EXISTS (
                       SELECT 1 FROM public.activityassignment_guest g
                       WHERE g.activitiesassignmentid = w.job_id AND g.assignmentdate = w.day
                   ) AS is_filled
            FROM (
                SELECT 'declined' AS kind, activitiesassignmentid AS job_id, partyid AS party_id,
                       assignmentdate AS day, declinenote AS note
                FROM public.activityassignment_individual WHERE isaccepted IS FALSE
                UNION ALL
                SELECT 'offer', activitiesassignmentid, partyid, assignmentdate, offernote
                FROM public.activityassignment_offer WHERE isapproved IS NULL
            ) w
            JOIN public.activitiesassignment a ON a.activitiesassignmentid = w.job_id
            JOIN public.ref_activitytype t ON t.activitytypeid = a.activitytypeid
            JOIN public.party p ON p.partyid = w.party_id
            WHERE w.day >= :today AND p.tenantid = CAST(:tenant_id AS uuid)
            """
        ),
        {"today": date.today(), "tenant_id": tenant_id},
    ).mappings().all()
    known = {s["id"]: s for s in _services(db, tenant_id)} if rows else {}
    found = [
        {
            **{key: value for key, value in row.items() if key != "day"}, "date": row["day"],
            "service": known[row["service_id"]]["name"],
            "start": known[row["service_id"]]["start"],
        }
        for row in rows
    ]
    return sorted(found, key=lambda a: (a["date"], a["start"], a["job"], a["name"].lower()))


def answer_offer(
    db: Session, tenant_id: str, by: str, job_id: int, party_id: int, day: date, is_approved: bool
) -> dict[str, str]:
    """Approve an offer, which puts the member on the rota, or say it is not needed."""
    needed_job(db, tenant_id, job_id, day)
    params = {"job_id": job_id, "party_id": party_id, "day": day, "by": by}
    saved = db.execute(
        text(
            "UPDATE public.activityassignment_offer SET isapproved = :is_approved, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE activitiesassignmentid = :job_id AND partyid = :party_id "
            "AND assignmentdate = :day AND isapproved IS NULL"
        ),
        {**params, "is_approved": is_approved},
    )
    if saved.rowcount == 0:
        raise NotFoundError("This offer was taken back or answered already.")
    if is_approved:
        # They may have left or been stopped since they offered.
        chosen_person(db, tenant_id, PersonChoice(party_id=party_id), by)
        put_on_rota(db, job_id, party_id, day, by)
    db.commit()
    return {"message": "Saved"}


# ==============================================================================
# Helpers
# ==============================================================================
def _is_on_rota(db: Session, job_id: int, party_id: int, day: date) -> bool:
    return db.execute(
        text(
            "SELECT 1 FROM public.activityassignment_individual WHERE partyid = :id "
            "AND activitiesassignmentid = :job_id AND assignmentdate = :day"
        ),
        {"id": party_id, "job_id": job_id, "day": day},
    ).first() is not None
