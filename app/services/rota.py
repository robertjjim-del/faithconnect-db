"""The services of a church, the jobs at each one, and who does them on which date.

- `partyservice` is a kind of service the church has, such as Sunday Worship.
- `partyserviceschedule` is one time of it, which the app calls a service. It takes
  place every week, or on one date only if it is special, such as a Christmas service.
- `activitiesassignment` is a job at that time, such as Welcome Team.
- `activityassignment_individual` is one person doing that job on one date.

Someone under 18 can do a job only if it is open to them (`openunder18`), and a
parent accepts or declines each date (`isaccepted`). An adult is not asked, but can
decline. For an adult without a login, a member who has them in their family can. A
declined job is not filled. An admin then chooses someone else, or takes the person
off, which ends it. Members' offers to help are in `volunteering.py`.

A guest from outside the church has no record in `party`. Their dates are in
`activityassignment_guest`, and the guests themselves in `guests.py`.

A service whose end is earlier than its start ends the next day.
Stopping a service or a job keeps the rotas from before that date.

Every function takes the church from the caller, which must pass the church from
`require_member` or `require_admin` and never a value sent by the app. In the
functions that write, `by` is the signed-in user, for the audit columns.
"""

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.guests import RotaGuest
from app.schemas.rota import Answer, JobChange, NewService, RotaPerson, ServiceChange, ServiceTime
from app.services.directory import _adults_in_family, _own_young_children, _party_of_user
from app.services.errors import NotFoundError, RefusedError
from app.services.guests import chosen_guest, guests_on_rota
from app.services.people import chosen_person, church_party_for_change

WEEK = timedelta(days=7)
NOT_YOURS = "You can only answer for yourself, or for family without a login."
# How far ahead the list of coming services goes.
COMING = timedelta(days=28)
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

SERVICES_SQL = """
    SELECT c.servicescheduleid AS id, c.serviceid, c.partyid,
           COALESCE(c.servicename, k.service_name) AS name, c.isspecial AS special,
           d.dayofweek AS day, h.starttime AS start, h.endtime AS end,
           COALESCE(c.startdate, c.createddate::date) AS first_date, c.enddate AS last_date
    FROM public.partyserviceschedule c
    JOIN public.partyservice s ON s.serviceid = c.serviceid AND s.partyid = c.partyid
    JOIN public.ref_servicetype k ON k.servicetypeid = s.servicetypeid
    JOIN public.ref_dayofweek d ON d.dayofweeklookupid = c.dayofweeklookupid
    JOIN public.ref_timeslot h ON h.timeslotid = c.timeslotid
    JOIN public.party p ON p.partyid = c.partyid
    WHERE p.tenantid = CAST(:tenant_id AS uuid)
"""


# ==============================================================================
# Services
# ==============================================================================
def services(db: Session, tenant_id: str) -> dict[str, Any]:
    """The weekly services, all special ones to come, and the next four weeks.

    `special` and `coming` have one entry for each date, with its open jobs. A
    special service in the next four weeks is in both. `needs` has the jobs of a
    service that carry on.
    """
    today = date.today()
    current = [
        s for s in _services(db, tenant_id) if s["last_date"] is None or s["last_date"] >= today
    ]
    ids = [s["id"] for s in current]
    jobs = _jobs(db, ids)
    until = max([today + COMING, *(s["first_date"] for s in current if s["special"])])
    filled = _filled(db, ids, today, until)

    def on(service: dict[str, Any], day: date) -> dict[str, Any]:
        needed = [j for j in jobs[service["id"]] if _is_needed(j, day)]
        return {
            "service_id": service["id"], "name": service["name"], "date": day,
            "start": service["start"], "end": service["end"], "special": service["special"],
            "jobs": len(needed), "to_fill": sum((j["id"], day) not in filled for j in needed),
        }

    def in_order(dates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(dates, key=lambda c: (c["date"], c["start"], c["name"]))

    def needs(service: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            {key: j[key] for key in ("id", "name", "open_to_under_18s", "open_to_volunteers")}
            for j in jobs[service["id"]]
            if j["last_date"] is None
        ]

    coming = []
    for service in current:
        day = _next_date(service, today)
        while day <= today + COMING and _takes_place(service, day):
            coming.append(on(service, day))
            day += WEEK
    return {
        "weekly": [
            {
                **{key: s[key] for key in ("id", "name", "day", "start", "end", "first_date")},
                "needs": needs(s),
            }
            for s in current if not s["special"]
        ],
        "special": in_order(
            [{**on(s, s["first_date"]), "needs": needs(s)} for s in current if s["special"]]
        ),
        "coming": in_order(coming),
    }


def options(db: Session) -> dict[str, Any]:
    """The choices in the forms for a new service and a new job."""

    def choices(table: str, key: str, name: str, order: str) -> list[dict[str, Any]]:
        rows = db.execute(
            text(
                f"SELECT {key} AS id, {name} AS name FROM public.{table} "
                f"WHERE {name} IS NOT NULL ORDER BY {order}"
            )
        )
        return [dict(row) for row in rows.mappings()]

    return {
        "service_types": choices("ref_servicetype", "servicetypeid", "service_name", "service_name"),
        "jobs": choices("ref_activitytype", "activitytypeid", "activitytype_name", "activitytype_name"),
    }


def add_service(db: Session, tenant_id: str, by: str, new: NewService) -> dict[str, Any]:
    """Add a weekly service, or a special one on each of the chosen dates."""
    kind = db.execute(
        text("SELECT service_name FROM public.ref_servicetype WHERE servicetypeid = :type_id"),
        {"type_id": new.service_type_id},
    ).scalar()
    if kind is None:
        raise RefusedError("Please choose the service from the list.")
    if any(d.date < date.today() for d in new.dates):
        raise RefusedError("Please choose dates from today on.")
    # This also locks the church, so that two quick taps add one service.
    church = church_party_for_change(db, tenant_id, by)
    for chosen in new.dates:
        _refuse_same_time(
            db, tenant_id, new.name or kind, chosen.date, chosen.start, special=not new.every_week
        )
    params = {"church": church, "type_id": new.service_type_id, "by": by}
    service_id = db.execute(
        text(
            "SELECT min(serviceid) FROM public.partyservice "
            "WHERE partyid = :church AND servicetypeid = :type_id"
        ),
        params,
    ).scalar() or db.execute(
        text(
            "INSERT INTO public.partyservice (partyid, servicetypeid, createdby) "
            "VALUES (:church, :type_id, CAST(:by AS uuid)) RETURNING serviceid"
        ),
        params,
    ).scalar_one()
    for chosen in new.dates:
        db.execute(
            text(
                "INSERT INTO public.partyserviceschedule (serviceid, partyid, dayofweeklookupid, "
                "timeslotid, startdate, enddate, servicename, isspecial, createdby) "
                "SELECT :service_id, :church, d.dayofweeklookupid, :slot_id, :first, :last, :name, "
                ":special, CAST(:by AS uuid) FROM public.ref_dayofweek d WHERE d.dayofweek = :day"
            ),
            {
                **params, "service_id": service_id, "slot_id": _time_slot(db, chosen, by),
                "first": chosen.date, "last": None if new.every_week else chosen.date,
                "name": new.name, "special": not new.every_week, "day": DAYS[chosen.date.weekday()],
            },
        )
    db.commit()
    return services(db, tenant_id)


def change_service(
    db: Session, tenant_id: str, by: str, service_id: int, change: ServiceChange
) -> dict[str, Any]:
    """Change the times, and the name if one is given."""
    _lock_church(db, tenant_id)
    service = _service(db, tenant_id, service_id)
    _refuse_past_special(service)
    name = change.name or service["name"]
    _refuse_same_time(
        db, tenant_id, name, _next_date(service, date.today()), change.start,
        special=service["special"], except_id=service_id,
    )
    db.execute(
        text(
            "UPDATE public.partyserviceschedule SET timeslotid = :slot_id, "
            "servicename = COALESCE(:name, servicename), "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE servicescheduleid = :id"
        ),
        {"slot_id": _time_slot(db, change, by), "name": change.name, "by": by, "id": service_id},
    )
    db.commit()
    return services(db, tenant_id)


def stop_service(db: Session, tenant_id: str, by: str, service_id: int) -> dict[str, Any]:
    """Stop a service from today. One that never had a rota is deleted."""
    _lock_church(db, tenant_id)
    service = _service(db, tenant_id, service_id)
    _refuse_past_special(service)
    today = date.today()
    params = {"id": service_id}
    jobs = db.execute(
        text(
            "SELECT activitiesassignmentid FROM public.activitiesassignment "
            "WHERE servicescheduleid = :id"
        ),
        params,
    ).scalars().all()
    kept = [_end_job(db, job_id, today, by) for job_id in jobs]
    if any(kept):
        db.execute(
            text(
                "UPDATE public.partyserviceschedule SET enddate = :last, lastupdateddate = now(), "
                "lastupdatedby = CAST(:by AS uuid) WHERE servicescheduleid = :id"
            ),
            {**params, "last": today - timedelta(days=1), "by": by},
        )
    else:
        db.execute(
            text("DELETE FROM public.partyserviceschedule WHERE servicescheduleid = :id"), params
        )
        db.execute(
            text(
                "DELETE FROM public.partyservice s WHERE s.serviceid = :service_id AND NOT EXISTS "
                "(SELECT 1 FROM public.partyserviceschedule c WHERE c.serviceid = s.serviceid)"
            ),
            {"service_id": service["serviceid"]},
        )
    db.commit()
    return services(db, tenant_id)


# ==============================================================================
# The rota of one date
# ==============================================================================
def rota(db: Session, tenant_id: str, service_id: int, day: date) -> dict[str, Any]:
    """The jobs of a service on one date, with who does them, for admins.

    Guests come last. They have a `guest_id` instead of a `party_id`.
    """
    service = _service(db, tenant_id, service_id)
    if not _takes_place(service, day):
        raise NotFoundError("This service does not take place on that date")
    is_past = day < date.today()
    people = defaultdict(list)
    for row in db.execute(
        text(
            "SELECT i.activitiesassignmentid AS job_id, p.partyid, p.partyname, "
            "p.isunder18 IS TRUE AS under_18, i.isaccepted, i.declinenote "
            "FROM public.activityassignment_individual i "
            "JOIN public.activitiesassignment a USING (activitiesassignmentid) "
            "JOIN public.party p ON p.partyid = i.partyid "
            "WHERE a.servicescheduleid = :id AND i.assignmentdate = :day "
            "ORDER BY lower(p.partyname), p.partyid"
        ),
        {"id": service_id, "day": day},
    ):
        people[row.job_id].append({
            "party_id": row.partyid, "name": row.partyname, "is_under_18": row.under_18,
            "answer": _answer(row.under_18, row.isaccepted), "note": row.declinenote,
        })
    with_parent = _with_parent_login(
        db, tenant_id, [p["party_id"] for some in people.values() for p in some if p["is_under_18"]]
    )
    for person in (p for some in people.values() for p in some):
        # Without this nobody can answer in the app, so the admin has to ask.
        person["parent_has_login"] = person["party_id"] in with_parent
    for guest in guests_on_rota(db, [service_id], day, day):
        people[guest["job_id"]].append({
            **{key: guest[key] for key in ("guest_id", "name", "comes_from", "phone")},
            "party_id": None, "is_under_18": False, "answer": None, "note": None,
            "parent_has_login": False,
        })
    jobs = [
        {**{key: j[key] for key in ("id", "name", "open_to_under_18s", "open_to_volunteers",
                                    "allows_guests")},
         "people": people[j["id"]]}
        for j in _jobs(db, [service_id])[service_id]
        # A job nobody did on a past date may not have existed then.
        if people[j["id"]] or (_is_needed(j, day) and not is_past)
    ]
    earlier: dict[tuple, list[str]] = defaultdict(list)
    for job in jobs:
        for person in job["people"]:
            who = (person["party_id"], person.get("guest_id"))
            # The jobs above this one that the same person does, for a warning.
            person["also"] = list(earlier[who])
            if person["answer"] != "declined":
                earlier[who].append(job["name"])
    serving = [p for job in jobs for p in job["people"] if p["answer"] != "declined"]
    return {
        **{key: service[key] for key in ("id", "name", "start", "end", "special")},
        "date": day, "is_past": is_past, "jobs": jobs,
        # A guest has no safeguarding checks here, so they are not the adult that children need.
        "needs_adult": any(p["is_under_18"] for p in serving)
        and all(p["is_under_18"] or p["party_id"] is None for p in serving),
        "previous": day - WEEK if _takes_place(service, day - WEEK) else None,
        "next": day + WEEK if _takes_place(service, day + WEEK) else None,
    }


def add_job(
    db: Session, tenant_id: str, by: str, service_id: int, activity_type_id: int
) -> dict[str, str]:
    """Add a job that is needed each time this service takes place."""
    _lock_church(db, tenant_id)
    service = _service(db, tenant_id, service_id)
    _refuse_past_special(service)
    if service["last_date"] is not None and not service["special"]:
        raise RefusedError("This service has stopped, so jobs can't be added to it.")
    params = {"id": service_id, "type_id": activity_type_id}
    name = db.execute(
        text("SELECT activitytype_name FROM public.ref_activitytype WHERE activitytypeid = :type_id"),
        params,
    ).scalar()
    if name is None:
        raise RefusedError("Please choose the job from the list.")
    params |= {"church": service["partyid"], "kind_id": service["serviceid"], "by": by}
    same = [j for j in _jobs(db, [service_id])[service_id] if j["name"] == name]
    if any(j["last_date"] is None for j in same):
        raise RefusedError(f"{name} is already on this rota. You can put several people on it.")
    ending = [j["id"] for j in same if j["last_date"] >= date.today()]
    if ending:
        # It was going to stop later, so it now carries on.
        sql = (
            "UPDATE public.activitiesassignment SET enddate = NULL, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) WHERE activitiesassignmentid = :ending"
        )
    else:
        sql = (
            "INSERT INTO public.activitiesassignment "
            "(partyid, activitytypeid, serviceid, servicescheduleid, createdby) "
            "VALUES (:church, :type_id, :kind_id, :id, CAST(:by AS uuid))"
        )
    db.execute(text(sql), {**params, "ending": ending and ending[0] or None})
    db.commit()
    return {"message": "Saved"}


def change_job(
    db: Session, tenant_id: str, by: str, job_id: int, change: JobChange
) -> dict[str, str]:
    """Open a job to under 18s or to volunteers, or close it to them.

    Offers that members made before it was closed still wait for an answer.
    """
    _job(db, tenant_id, job_id)
    if change.open_to_under_18s is False:
        child = db.execute(
            text(
                "SELECT p.partyname AS name, i.assignmentdate AS day "
                "FROM public.activityassignment_individual i "
                "JOIN public.party p ON p.partyid = i.partyid "
                "WHERE i.activitiesassignmentid = :id AND i.assignmentdate >= :today "
                "AND p.isunder18 ORDER BY i.assignmentdate, p.partyid LIMIT 1"
            ),
            {"id": job_id, "today": date.today()},
        ).first()
        if child:
            raise RefusedError(
                f"{child.name} is under 18 and has this job on {child.day.day} {child.day:%B}. "
                "Please take them off first."
            )
    db.execute(
        text(
            "UPDATE public.activitiesassignment SET "
            "openunder18 = COALESCE(:under_18s, openunder18), "
            "opentovolunteers = COALESCE(:volunteers, opentovolunteers), "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE activitiesassignmentid = :id"
        ),
        {"under_18s": change.open_to_under_18s, "volunteers": change.open_to_volunteers,
         "by": by, "id": job_id},
    )
    db.commit()
    return {"message": "Saved"}


def stop_job(db: Session, tenant_id: str, by: str, job_id: int, from_date: date) -> dict[str, str]:
    """Stop needing a job from this date on, and take people off it after that."""
    if from_date < date.today():
        raise RefusedError("A rota from the past can't be changed.")
    _job(db, tenant_id, job_id)
    _end_job(db, job_id, from_date, by)
    db.commit()
    return {"message": "Saved"}


def add_person(
    db: Session, tenant_id: str, by: str, job_id: int, choice: RotaPerson
) -> dict[str, str]:
    """Put someone on the rota, in place of the person who declined if one is given."""
    job = needed_job(db, tenant_id, job_id, choice.date)
    party_id = chosen_person(db, tenant_id, choice, by, under_18s=job["open_to_under_18s"])
    _take_off_declined(db, job_id, choice.instead_of, choice.date)
    put_on_rota(db, job_id, party_id, choice.date, by)
    db.commit()
    return {"message": "Saved"}


def add_guest(
    db: Session, tenant_id: str, by: str, job_id: int, choice: RotaGuest
) -> dict[str, str]:
    """Like `add_person`, for a guest. A new guest is saved for the next time."""
    job = needed_job(db, tenant_id, job_id, choice.date)
    if not job["allows_guests"]:
        raise RefusedError("Guests can't do this job, because it needs safeguarding checks.")
    guest_id = chosen_guest(db, tenant_id, choice, by)
    _take_off_declined(db, job_id, choice.instead_of, choice.date)
    db.execute(
        text(
            "INSERT INTO public.activityassignment_guest "
            "(activitiesassignmentid, guestid, assignmentdate, createdby) "
            "VALUES (:job_id, :guest_id, :day, CAST(:by AS uuid)) ON CONFLICT DO NOTHING"
        ),
        {"job_id": job_id, "guest_id": guest_id, "day": choice.date, "by": by},
    )
    db.commit()
    return {"message": "Saved"}


def remove_guest(
    db: Session, tenant_id: str, job_id: int, guest_id: int, day: date
) -> dict[str, str]:
    """Take a guest off a job. They stay in the list of guests."""
    _job(db, tenant_id, job_id)
    if day < date.today():
        raise RefusedError("A rota from the past can't be changed.")
    db.execute(
        text(
            "DELETE FROM public.activityassignment_guest WHERE activitiesassignmentid = :job_id "
            "AND guestid = :guest_id AND assignmentdate = :day"
        ),
        {"job_id": job_id, "guest_id": guest_id, "day": day},
    )
    db.commit()
    return {"message": "Saved"}


def remove_person(
    db: Session, tenant_id: str, job_id: int, party_id: int, day: date
) -> dict[str, str]:
    _job(db, tenant_id, job_id)
    if day < date.today():
        raise RefusedError("A rota from the past can't be changed.")
    db.execute(
        text(
            "DELETE FROM public.activityassignment_individual WHERE activitiesassignmentid = :job_id "
            "AND partyid = :party_id AND assignmentdate = :day"
        ),
        {"job_id": job_id, "party_id": party_id, "day": day},
    )
    db.commit()
    return {"message": "Saved"}


# ==============================================================================
# A member's own rota, and their family's
# ==============================================================================
def my_rota(
    db: Session, tenant_id: str, user_id: str, since: date | None = None
) -> list[dict[str, Any]]:
    """When the member and their family serve, from today or `since` on.

    The family is the husband or wife, the children under 18, the adults without a login
    in "My family", and relatives with a login if both agreed to share jobs. The member
    answers for the children and the adults without a login. An adult with a login answers
    for themselves (`has_login`). The member sees that they declined, but not why.

    Each entry has the names of the others doing the same job. For someone else in the
    family, `relative` is their first name. `answer` is what a parent said, and is empty
    for an adult who did not decline. The member's own offers are in the list too. `offer` is "waiting"
    or "refused" if they are not on the rota, and "approved" if that put them on it.
    `can_answer` is false for someone under 18, whose parent answers, and for a relative
    with a login.
    """
    me = _party_of_user(db, tenant_id, user_id)
    if me is None:
        return []
    since = since or date.today()
    adults = _adults_in_family(db, tenant_id, me)
    family = {
        p["partyid"]: p["name"] for p in [*_own_young_children(db, tenant_id, me), *adults]
    }
    with_login = {p["partyid"] for p in adults if p["has_login"]}
    is_under_18 = _is_under_18(db, me)
    rows = db.execute(
        text(
            """
            SELECT i.activitiesassignmentid AS job_id, i.assignmentdate AS day, i.partyid,
                   p.partyname AS name, p.isunder18, i.isaccepted, mine.partyid AS whose,
                   i.declinenote AS note, i.answeredby::text AS answered_by,
                   t.activitytype_name AS job, a.servicescheduleid AS service_id
            FROM public.activityassignment_individual i
            JOIN public.activityassignment_individual mine
              ON mine.activitiesassignmentid = i.activitiesassignmentid
             AND mine.assignmentdate = i.assignmentdate AND mine.partyid = ANY(:ids)
            JOIN public.activitiesassignment a
              ON a.activitiesassignmentid = i.activitiesassignmentid
            JOIN public.ref_activitytype t ON t.activitytypeid = a.activitytypeid
            JOIN public.party p ON p.partyid = i.partyid
            WHERE i.assignmentdate >= :since
            ORDER BY lower(p.partyname), p.partyid
            """
        ),
        {"ids": [me, *family], "since": since},
    ).all()
    offers = {
        (o.job_id, o.day): o for o in db.execute(
            text(
                "SELECT o.activitiesassignmentid AS job_id, o.assignmentdate AS day, "
                "o.offernote AS note, o.isapproved, t.activitytype_name AS job, "
                "a.servicescheduleid AS service_id "
                "FROM public.activityassignment_offer o "
                "JOIN public.activitiesassignment a USING (activitiesassignmentid) "
                "JOIN public.ref_activitytype t ON t.activitytypeid = a.activitytypeid "
                "WHERE o.partyid = :me AND o.assignmentdate >= :since"
            ),
            {"me": me, "since": since},
        )
    }
    known = {s["id"]: s for s in _services(db, tenant_id)}
    turns: dict[tuple, dict[str, Any]] = {}

    def entry(row, whose: int) -> dict[str, Any]:
        service = known[row.service_id]
        return turns.setdefault((row.job_id, row.day, whose), {
            "date": row.day, "job": row.job, "job_id": row.job_id, "service_id": row.service_id,
            "service": service["name"], "start": service["start"], "end": service["end"],
            "with": [],
            "party_id": whose, "relative": family.get(whose), "answer": None, "note": None,
            "offer": None, "has_login": whose in with_login,
            "can_answer": whose not in with_login and (whose != me or not is_under_18),
        })

    for row in rows:
        turn = entry(row, row.whose)
        if row.partyid == row.whose:
            turn["answer"] = _answer(row.isunder18, row.isaccepted)
            if row.answered_by == user_id:
                turn["note"] = row.note
            offer = offers.get((row.job_id, row.day))
            if row.whose == me and offer and offer.isapproved:
                turn["offer"] = "approved"
        elif row.isaccepted is not False:
            turn["with"].append(shown_name(row.name, row.isunder18))
    if turns:
        last = max(day for _, day, _ in turns)
        services_of = list({t["service_id"] for t in turns.values()})
        for guest in guests_on_rota(db, services_of, since, last):
            for (job_id, day, _), turn in turns.items():
                if (job_id, day) == (guest["job_id"], guest["day"]):
                    turn["with"].append(f"{guest['name']} (guest)")
    for (job_id, day), offer in offers.items():
        # An approved offer is on the rota above, unless an admin took the member off since.
        if (job_id, day, me) not in turns and not offer.isapproved:
            entry(offer, me).update(offer=offer_state(offer.isapproved), note=offer.note)
    return sorted(
        turns.values(),
        key=lambda t: (t["date"], t["start"], t["service"], t["job"], t["relative"] or ""),
    )


def answer(
    db: Session, tenant_id: str, user_id: str, job_id: int, party_id: int, day: date, said: Answer
) -> list[dict[str, Any]]:
    """Save what a parent says to a job for their child, or that an adult can't do theirs.

    The adult can be the member, or someone in their family who has no login. They can
    change it until the day, or until an admin chooses someone else.
    """
    me = _party_of_user(db, tenant_id, user_id)
    if me is None:
        raise NotFoundError(NOT_YOURS)
    is_own = party_id == me and not _is_under_18(db, me)
    adults = {
        p["partyid"]: p["name"] for p in _adults_in_family(db, tenant_id, me)
        if not p["has_login"]
    }
    children = {p["partyid"]: p["name"] for p in _own_young_children(db, tenant_id, me)}
    if not is_own and party_id not in adults | children:
        raise NotFoundError(NOT_YOURS)
    is_adult = party_id not in children
    if day < date.today():
        raise RefusedError("A rota from the past can't be changed.")
    # An adult who can do it after all has nothing to accept, so the answer is emptied.
    saved = db.execute(
        text(
            "UPDATE public.activityassignment_individual SET isaccepted = :is_accepted, "
            "answereddate = CASE WHEN :is_empty THEN NULL ELSE now() END, "
            "answeredby = CASE WHEN :is_empty THEN NULL ELSE CAST(:by AS uuid) END, "
            "declinenote = :note, lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE activitiesassignmentid = :job_id AND partyid = :party_id "
            "AND assignmentdate = :day"
        ),
        {
            "is_accepted": None if is_adult and said.is_accepted else said.is_accepted,
            "is_empty": is_adult and said.is_accepted, "by": user_id,
            "note": None if said.is_accepted else said.note,
            "job_id": job_id, "party_id": party_id, "day": day,
        },
    )
    if saved.rowcount == 0:
        raise NotFoundError(
            f"{'You are' if is_own else (adults | children)[party_id] + ' is'} no longer on this rota."
        )
    db.commit()
    return my_rota(db, tenant_id, user_id)


# ==============================================================================
# Helpers. None of these commit.
# ==============================================================================
def needed_job(db: Session, tenant_id: str, job_id: int, day: date) -> dict[str, Any]:
    """The job, locked, if people can still be put on it on this date."""
    job = _job(db, tenant_id, job_id)
    service = _service(db, tenant_id, job["service_id"])
    if day < date.today():
        raise RefusedError("A rota from the past can't be changed.")
    if not (_takes_place(service, day) and _is_needed(job, day)):
        raise RefusedError("This job is not needed on that date.")
    return job


def _take_off_declined(db: Session, job_id: int, party_id: int | None, day: date) -> None:
    """Take off the person who declined, now that someone else does the job."""
    db.execute(
        text(
            "DELETE FROM public.activityassignment_individual "
            "WHERE activitiesassignmentid = :job_id AND partyid = :party_id "
            "AND assignmentdate = :day AND isaccepted IS FALSE"
        ),
        {"job_id": job_id, "party_id": party_id, "day": day},
    )


def put_on_rota(db: Session, job_id: int, party_id: int, day: date, by: str) -> None:
    """Someone who declined before starts again without an answer. Twice changes nothing."""
    params = {"job_id": job_id, "party_id": party_id, "day": day, "by": by}
    db.execute(
        text(
            "INSERT INTO public.activityassignment_individual AS i "
            "(activitiesassignmentid, partyid, assignmentdate, createdby) "
            "VALUES (:job_id, :party_id, :day, CAST(:by AS uuid)) "
            "ON CONFLICT (activitiesassignmentid, partyid, assignmentdate) DO UPDATE SET "
            "isaccepted = NULL, answereddate = NULL, answeredby = NULL, declinenote = NULL, "
            "lastupdateddate = now(), lastupdatedby = EXCLUDED.createdby "
            "WHERE i.isaccepted IS FALSE"
        ),
        params,
    )
    # If they had offered to do it, that is the answer.
    db.execute(
        text(
            "UPDATE public.activityassignment_offer SET isapproved = true, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE activitiesassignmentid = :job_id AND partyid = :party_id "
            "AND assignmentdate = :day AND isapproved IS NOT TRUE"
        ),
        params,
    )


def shown_name(name: str, is_under_18: bool | None) -> str:
    """The name other members see. As in the directory, only the first for under 18s."""
    return name.split()[0] if is_under_18 else name


def offer_state(is_approved: bool | None) -> str:
    return {None: "waiting", True: "approved", False: "refused"}[is_approved]


def _is_under_18(db: Session, party_id: int | None) -> bool:
    return bool(db.execute(
        text("SELECT isunder18 FROM public.party WHERE partyid = :id"), {"id": party_id}
    ).scalar())


def _answer(is_under_18: bool | None, is_accepted: bool | None) -> str | None:
    """What a parent said. Empty for an adult who did not decline, as they are not asked."""
    if not is_under_18 and is_accepted is not False:
        return None
    return {None: "waiting", True: "accepted", False: "declined"}[is_accepted]


def _with_parent_login(db: Session, tenant_id: str, party_ids: list[int]) -> set[int]:
    """Those of these children who have a parent with an active login in this church."""
    return set(db.execute(
        text(
            "SELECT r.child_party FROM public.partyrelationship r "
            "JOIN public.ref_relationshiptype t USING (relationshiptypeid) "
            "JOIN public.party p ON p.partyid = r.parent_party "
            "JOIN public.userpartymapping m ON m.partyid = p.partyid "
            "JOIN public.userapp u ON u.userid = m.userid "
            "JOIN public.user_tenants ut ON ut.userid = u.userid AND ut.tenantid = p.tenantid "
            "WHERE t.relationshiptypename = 'Child Of' AND r.child_party = ANY(:ids) "
            "AND (r.validtodate IS NULL OR r.validtodate >= CURRENT_DATE) "
            "AND p.tenantid = CAST(:tenant_id AS uuid) AND lower(trim(u.status)) = 'active'"
        ),
        {"ids": party_ids, "tenant_id": tenant_id},
    ).scalars())


def _services(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    """All services, Monday first, including the ones that have stopped or taken place."""
    rows = db.execute(text(SERVICES_SQL), {"tenant_id": tenant_id}).mappings()
    return sorted(
        map(dict, rows), key=lambda s: (DAYS.index(s["day"]), s["start"], s["name"], s["id"])
    )


def _service(db: Session, tenant_id: str, service_id: int) -> dict[str, Any]:
    row = db.execute(
        text(f"{SERVICES_SQL} AND c.servicescheduleid = :id"),
        {"tenant_id": tenant_id, "id": service_id},
    ).mappings().first()
    if row is None:
        raise NotFoundError("Service not found")
    return dict(row)


def _takes_place(service: dict[str, Any], day: date) -> bool:
    return (
        DAYS[day.weekday()] == service["day"]
        and day >= service["first_date"]
        and (service["last_date"] is None or day <= service["last_date"])
    )


def _next_date(service: dict[str, Any], today: date) -> date:
    start = max(today, service["first_date"])
    return start + timedelta(days=(DAYS.index(service["day"]) - start.weekday()) % 7)


def _jobs(db: Session, service_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    """The jobs of each service, in the order they were added."""
    found = defaultdict(list)
    for row in db.execute(
        text(
            "SELECT a.activitiesassignmentid AS id, a.servicescheduleid AS service_id, "
            "a.enddate AS last_date, a.openunder18 AS open_to_under_18s, "
            "a.opentovolunteers AS open_to_volunteers, t.allowsguests AS allows_guests, "
            "t.activitytype_name AS name "
            "FROM public.activitiesassignment a "
            "JOIN public.ref_activitytype t ON t.activitytypeid = a.activitytypeid "
            "WHERE a.servicescheduleid = ANY(:ids) ORDER BY a.activitiesassignmentid"
        ),
        {"ids": service_ids},
    ).mappings():
        found[row["service_id"]].append(dict(row))
    return found


def _job(db: Session, tenant_id: str, job_id: int) -> dict[str, Any]:
    """One job, locked so that it can't be stopped while a person is added."""
    row = db.execute(
        text(
            "SELECT a.activitiesassignmentid AS id, a.servicescheduleid AS service_id, "
            "a.enddate AS last_date, a.openunder18 AS open_to_under_18s, "
            "a.opentovolunteers AS open_to_volunteers, t.allowsguests AS allows_guests "
            "FROM public.activitiesassignment a "
            "JOIN public.ref_activitytype t ON t.activitytypeid = a.activitytypeid "
            "JOIN public.party p ON p.partyid = a.partyid "
            "WHERE a.activitiesassignmentid = :id AND p.tenantid = CAST(:tenant_id AS uuid) "
            "FOR UPDATE OF a"
        ),
        {"id": job_id, "tenant_id": tenant_id},
    ).mappings().first()
    if row is None:
        raise NotFoundError("Job not found")
    return dict(row)


def _is_needed(job: dict[str, Any], day: date) -> bool:
    return job["last_date"] is None or day <= job["last_date"]


def _filled(db: Session, service_ids: list[int], first: date, last: date) -> set[tuple[int, date]]:
    """The jobs and dates that have a guest, or at least one person who has not declined."""
    rows = db.execute(
        text(
            "SELECT DISTINCT i.activitiesassignmentid, i.assignmentdate "
            "FROM public.activityassignment_individual i "
            "JOIN public.activitiesassignment a USING (activitiesassignmentid) "
            "WHERE a.servicescheduleid = ANY(:ids) AND i.assignmentdate BETWEEN :first AND :last "
            "AND i.isaccepted IS NOT FALSE"
        ),
        {"ids": service_ids, "first": first, "last": last},
    )
    guests = guests_on_rota(db, service_ids, first, last)
    return {tuple(row) for row in rows} | {(g["job_id"], g["day"]) for g in guests}


def _end_job(db: Session, job_id: int, from_date: date, by: str) -> bool:
    """End a job before this date. Returns False if it had no rota left and was deleted."""
    params = {"id": job_id, "from_date": from_date}
    for table in ("activityassignment_individual", "activityassignment_offer",
                  "activityassignment_guest"):
        db.execute(
            text(
                f"DELETE FROM public.{table} "
                "WHERE activitiesassignmentid = :id AND assignmentdate >= :from_date"
            ),
            params,
        )
    # Coming weeks before `from_date` still need the job, even with nobody on it yet.
    deleted = from_date <= date.today() and db.execute(
        text(
            "DELETE FROM public.activitiesassignment a WHERE a.activitiesassignmentid = :id "
            "AND NOT EXISTS (SELECT 1 FROM public.activityassignment_individual i "
            "WHERE i.activitiesassignmentid = a.activitiesassignmentid) "
            "AND NOT EXISTS (SELECT 1 FROM public.activityassignment_guest g "
            "WHERE g.activitiesassignmentid = a.activitiesassignmentid)"
        ),
        params,
    ).rowcount
    if deleted:
        return False
    db.execute(
        text(
            "UPDATE public.activitiesassignment SET enddate = LEAST(enddate, :last), "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE activitiesassignmentid = :id"
        ),
        {**params, "last": from_date - timedelta(days=1), "by": by},
    )
    return True


def _lock_church(db: Session, tenant_id: str) -> None:
    """Let one admin at a time change the services of a church."""
    db.execute(
        text("SELECT 1 FROM public.tenant WHERE tenantid = CAST(:id AS uuid) FOR UPDATE"),
        {"id": tenant_id},
    )


def _refuse_past_special(service: dict[str, Any]) -> None:
    if service["special"] and service["last_date"] < date.today():
        raise RefusedError("This service has taken place, so it can't be changed.")


def _refuse_same_time(
    db: Session, tenant_id: str, name: str, day: date, start: str, special: bool,
    except_id: int | None = None,
) -> None:
    """Refuse a second service with the same name and start on this date or weekday."""
    for other in _services(db, tenant_id):
        if other["id"] == except_id or (other["name"], other["start"]) != (name, start):
            continue
        if special and _takes_place(other, day):
            raise RefusedError(
                f"{name} on {day.day} {day:%B} at {start} is already in the list."
            )
        if not special and other["last_date"] is None and other["day"] == DAYS[day.weekday()]:
            raise RefusedError(f"{name} on {other['day']} at {start} is already in the list.")


def _time_slot(db: Session, time: ServiceTime, by: str) -> int:
    """The row of `ref_timeslot` with these times, added if no church used them before."""
    params = {"start": time.start, "end": time.end, "by": by}
    find = text(
        "SELECT min(timeslotid) FROM public.ref_timeslot WHERE starttime = :start AND endtime = :end"
    )
    slot_id = db.execute(find, params).scalar()
    if slot_id is None:
        # The numbers are not given out by the database, so only one can be added at a time.
        db.execute(text("LOCK TABLE public.ref_timeslot IN SHARE ROW EXCLUSIVE MODE"))
        slot_id = db.execute(find, params).scalar()
    if slot_id is None:
        slot_id = db.execute(
            text(
                "INSERT INTO public.ref_timeslot "
                "(timeslotid, starttime, endtime, timeslotlabel, createdby) "
                "SELECT COALESCE(max(timeslotid), 0) + 1, :start, :end, :label, CAST(:by AS uuid) "
                "FROM public.ref_timeslot RETURNING timeslotid"
            ),
            {**params, "label": f"{time.start} to {time.end}"},
        ).scalar_one()
    return slot_id
