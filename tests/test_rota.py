"""Services and rotas, tested on the tables in schema.sql."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from tests.test_auth_security import TENANT_ID, add_second_church
from tests.test_directory import ANITA, MARIA, THOMAS, Person, church, db  # noqa: F401

LOOKUPS = """
INSERT INTO ref_servicetype VALUES (1, 'Sunday Worship'), (4, 'Bible Study');
INSERT INTO ref_dayofweek VALUES (1, 'Monday'), (2, 'Tuesday'), (3, 'Wednesday'),
    (4, 'Thursday'), (5, 'Friday'), (6, 'Saturday'), (7, 'Sunday');
INSERT INTO ref_timeslot VALUES (104, '10:00', '11:30', 'Late Morning');
INSERT INTO ref_activitytype VALUES (1, 'Speaker'), (2, 'Welcome Team'), (16, 'Sound Desk Operator');
"""
TODAY = date.today()
WEEK = timedelta(days=7)
SOON = TODAY + timedelta(days=2)


def service(day=SOON, **changes):
    """A weekly service from this date. `changes` can be its times or anything else."""
    times = {key: changes.pop(key, usual) for key, usual in (("start", "10:00"), ("end", "11:30"))}
    return {"service_type_id": 1, "every_week": True, "dates": [{"date": str(day), **times}],
            **changes}


def special(*dates, **changes):
    """A Christmas service on each of these (date, start, end)."""
    return {"service_type_id": 1, "name": "Christmas Service",
            "dates": [{"date": str(d), "start": s, "end": e} for d, s, e in dates], **changes}


@pytest.fixture
def rota(church, db):  # noqa: F811
    db.execute(text(LOOKUPS))
    db.commit()

    class Rota:
        admin = church.admin
        id = church.admin("POST", "/admin/services", service())["weekly"][0]["id"]

        def on(self, day=SOON):
            return self.admin("GET", f"/admin/services/{self.id}/rota/{day}")

        def job(self, type_id, day=SOON):
            self.admin("POST", f"/admin/services/{self.id}/jobs", {"activity_type_id": type_id})
            return self.on(day)["jobs"][-1]["id"]

        def person(self, name):
            found = {p["name"]: p for p in self.admin("GET", "/admin/people")}[name]
            return {key: found[key] for key in ("party_id", "user_id")}

        def put(self, name, job, day=SOON, expect=None):
            return self.admin("POST", f"/admin/jobs/{job}/people",
                              {**self.person(name), "date": str(day)}, expect)

        def names(self, day=SOON):
            return {j["name"]: [p["name"] for p in j["people"]] for j in self.on(day)["jobs"]}

    return Rota()


def test_a_weekly_service_with_its_coming_dates(rota):
    rota.put("Joseph Fernandes", rota.job(1))
    rota.job(2)
    keys = ("id", "name", "open_to_under_18s", "open_to_volunteers")
    jobs = [{key: j[key] for key in keys} for j in rota.on()["jobs"]]
    found = rota.admin("GET", "/admin/services")
    assert found["weekly"] == [{"id": rota.id, "name": "Sunday Worship", "start": "10:00",
                                "end": "11:30", "day": f"{SOON:%A}", "first_date": str(SOON), "needs": jobs}]
    assert found["special"] == []
    assert [(c["date"], c["jobs"], c["to_fill"]) for c in found["coming"]] == [
        (str(SOON + n * WEEK), 2, 1 if n == 0 else 2) for n in range(4)]
    page = rota.on()
    assert (page["previous"], page["next"]) == (None, str(SOON + WEEK))
    assert rota.on(SOON + WEEK)["previous"] == str(SOON)


def test_two_people_on_a_job_and_one_person_on_two_jobs(rota):
    welcome, sound = rota.job(2), rota.job(16)
    for _ in range(2):  # A second tap changes nothing.
        rota.put("Joseph Fernandes", welcome)
    rota.put("Grace Okafor", welcome)
    rota.put("Joseph Fernandes", sound)
    jobs = rota.on()["jobs"]
    assert [(p["name"], p["also"]) for p in jobs[0]["people"]] == [
        ("Grace Okafor", []), ("Joseph Fernandes", [])]
    assert jobs[1]["people"][0]["also"] == ["Welcome Team"]
    assert rota.names(SOON + WEEK) == {"Welcome Team": [], "Sound Desk Operator": []}

    joseph = jobs[0]["people"][1]["party_id"]
    rota.admin("DELETE", f"/admin/jobs/{welcome}/people/{joseph}/{SOON}")
    assert rota.names() == {"Welcome Team": ["Grace Okafor"],
                            "Sound Desk Operator": ["Joseph Fernandes"]}


def test_my_rota_shows_only_my_own_dates(rota, church):  # noqa: F811
    assert church.joseph("GET", "/my-rota") == []
    welcome, sound = rota.job(2), rota.job(16)
    rota.put("Joseph Fernandes", welcome)
    rota.put("Grace Okafor", welcome)
    rota.put("Joseph Fernandes", sound)
    rota.put("Grace Okafor", sound, SOON + WEEK)
    mine = church.joseph("GET", "/my-rota")
    assert [(t["date"], t["job"], t["with"]) for t in mine] == [
        (str(SOON), "Sound Desk Operator", []), (str(SOON), "Welcome Team", ["Grace Okafor"])]
    assert (mine[0]["service"], mine[0]["start"]) == ("Sunday Worship", "10:00")
    assert [t["date"] for t in church.grace("GET", "/my-rota")] == [str(SOON), str(SOON + WEEK)]


def test_who_can_be_chosen(rota, church, db):  # noqa: F811
    church.add(church.joseph, ANITA)
    church.add(church.joseph, MARIA)
    church.ask(church.grace, {**ANITA, "relationship": "husband", "first_name": "Waiting"})
    everyone = rota.admin("GET", "/admin/people")
    names = ["Ada Min", "Anita Fernandes", "Grace Okafor", "Joseph Fernandes"]
    assert [p["name"] for p in everyone] == names  # No child, and nobody who is waiting.

    job = rota.job(1)
    ada = rota.person("Ada Min")
    assert ada["party_id"] is None  # Her record is created the first time she is chosen.
    rota.put("Ada Min", job)
    assert rota.person("Ada Min")["party_id"] is not None
    maria = db.execute(text("SELECT partyid FROM party WHERE partyname LIKE 'Maria%'")).scalar()
    db.commit()
    for wrong in ({"party_id": maria}, {"user_id": "00000000-0000-4000-8000-000000000000"}):
        assert "can't be chosen" in rota.admin(
            "POST", f"/admin/jobs/{job}/people", {**wrong, "date": str(SOON)}, 409)
    rota.admin("PATCH", f"/admin/members/{church.grace.id}", {"status": "inactive"})
    assert "Grace Okafor" not in [p["name"] for p in rota.admin("GET", "/admin/people")]


def test_times_that_are_not_in_the_list_are_added(rota, db):  # noqa: F811
    slots = text("SELECT timeslotid, starttime, endtime FROM ref_timeslot ORDER BY timeslotid")
    path = f"/admin/services/{rota.id}"
    changed = rota.admin("PUT", path, {"start": "10:30", "end": "12:00"})
    assert (changed["weekly"][0]["start"], changed["weekly"][0]["end"]) == ("10:30", "12:00")
    rota.admin("PUT", path, {"start": "10:00", "end": "11:30"})
    rota.admin("POST", "/admin/services", service(start="10:30", end="12:00"))
    assert db.execute(slots).all() == [(104, "10:00", "11:30"), (105, "10:30", "12:00")]
    db.commit()
    assert "already in the list" in rota.admin("POST", "/admin/services", service(), 409)
    assert "already in the list" in rota.admin("PUT", path, {"start": "10:30", "end": "11:00"}, 409)
    for wrong in ({"start": "12:00"}, {"start": "9am"}, {"end": "25:00"}):
        response = rota.admin.client.post(
            "/admin/services", json=service(**wrong), headers=rota.admin.headers)
        assert response.status_code == 422


def had_a_rota_last_week(db, rota, job):  # noqa: F811
    """Pretend the service is older, with someone on this job last week."""
    db.execute(text("UPDATE partyserviceschedule SET startdate = :d"), {"d": SOON - 2 * WEEK})
    db.execute(
        text("INSERT INTO activityassignment_individual (activitiesassignmentid, partyid, "
             "assignmentdate) SELECT :job, min(partyid), :d FROM party WHERE partytypeid = 14"),
        {"job": job, "d": SOON - WEEK})
    db.commit()


def test_stopping_a_job_keeps_earlier_rotas(rota, db):  # noqa: F811
    welcome, sound = rota.job(2), rota.job(16)
    rota.put("Joseph Fernandes", welcome)
    rota.put("Joseph Fernandes", welcome, SOON + WEEK)
    rota.admin("POST", f"/admin/jobs/{welcome}/stop", {"from_date": str(SOON + WEEK)})
    assert rota.names() == {"Welcome Team": ["Joseph Fernandes"], "Sound Desk Operator": []}
    assert rota.names(SOON + WEEK) == {"Sound Desk Operator": []}
    # A job that is ending is still on the rota before that, but not in the list of needs.
    weekly = rota.admin("GET", "/admin/services")["weekly"][0]
    assert [j["name"] for j in weekly["needs"]] == ["Sound Desk Operator"]
    assert "not needed" in rota.put("Grace Okafor", welcome, SOON + WEEK, 409)

    # Adding it again lets the same job carry on.
    rota.admin("POST", f"/admin/services/{rota.id}/jobs", {"activity_type_id": 2})
    assert rota.on(SOON + WEEK)["jobs"][0]["id"] == welcome
    assert "already" in rota.admin(
        "POST", f"/admin/services/{rota.id}/jobs", {"activity_type_id": 2}, 409)

    had_a_rota_last_week(db, rota, welcome)
    past = rota.on(SOON - WEEK)
    assert past["is_past"] and [j["name"] for j in past["jobs"]] == ["Welcome Team"]
    for job in (welcome, sound):
        rota.admin("POST", f"/admin/jobs/{job}/stop", {"from_date": str(TODAY)})
    assert rota.names() == {}
    assert rota.names(SOON - WEEK) == {"Welcome Team": ["Joseph Fernandes"]}


def test_the_past_can_not_be_changed(rota, church, db):  # noqa: F811
    job = rota.job(2)
    rota.put("Joseph Fernandes", job)
    had_a_rota_last_week(db, rota, job)
    last_week = SOON - WEEK
    # Members can look back at it, but it is not among what is coming.
    assert [t["date"] for t in church.joseph("GET", "/my-rota")] == [str(SOON)]
    turns = church.joseph("GET", f"/my-rota?since={last_week}")
    assert [(t["date"], t["start"], t["end"]) for t in turns] == [
        (str(last_week), "10:00", "11:30"), (str(SOON), "10:00", "11:30")]
    assert church.joseph("GET", f"/my-rota?since={SOON + WEEK}") == []
    person = rota.on(last_week)["jobs"][0]["people"][0]["party_id"]
    assert "past" in rota.put("Grace Okafor", job, last_week, 409)
    assert "past" in rota.admin("DELETE", f"/admin/jobs/{job}/people/{person}/{last_week}", expect=409)
    assert "past" in rota.admin("POST", f"/admin/jobs/{job}/stop", {"from_date": str(last_week)}, 409)


def test_stopping_a_service(rota, church, db):  # noqa: F811
    job = rota.job(2)
    rota.put("Joseph Fernandes", job)
    had_a_rota_last_week(db, rota, job)
    assert rota.admin("POST", f"/admin/services/{rota.id}/stop") == {"weekly": [], "special": [], "coming": []}
    assert church.joseph("GET", "/my-rota") == []
    assert rota.names(SOON - WEEK) == {"Welcome Team": ["Joseph Fernandes"]}
    rota.admin("GET", f"/admin/services/{rota.id}/rota/{SOON}", expect=404)
    assert "stopped" in rota.admin(
        "POST", f"/admin/services/{rota.id}/jobs", {"activity_type_id": 1}, 409)

    # A service added by mistake leaves nothing behind.
    new = rota.admin("POST", "/admin/services", service(service_type_id=4))["weekly"][0]["id"]
    rota.admin("POST", f"/admin/services/{new}/stop")
    assert db.execute(text("SELECT count(*) FROM partyserviceschedule")).scalar() == 1
    assert db.execute(text("SELECT count(*) FROM partyservice")).scalar() == 1
    db.commit()


def test_rotas_belong_to_one_church(rota, church, db):  # noqa: F811
    job = rota.job(2)
    rota.put("Joseph Fernandes", job)
    joseph = rota.person("Joseph Fernandes")
    church.joseph("GET", "/admin/services", expect=403)
    church.joseph("POST", f"/admin/jobs/{job}/people", {**joseph, "date": str(SOON)}, 403)

    add_second_church(db)
    other = Person.__new__(Person)
    other.client = church.joseph.client
    other.sign_in("admin2@x.org")
    assert other("GET", "/admin/services") == {"weekly": [], "special": [], "coming": []}
    assert "Joseph Fernandes" not in [p["name"] for p in other("GET", "/admin/people")]
    path = f"/admin/services/{rota.id}"
    other("GET", f"{path}/rota/{SOON}", expect=404)
    other("PUT", path, {"start": "10:00", "end": "11:30"}, 404)
    other("POST", f"{path}/stop", expect=404)
    other("POST", f"{path}/jobs", {"activity_type_id": 1}, 404)
    other("POST", f"/admin/jobs/{job}/stop", {"from_date": str(SOON)}, 404)
    other("POST", f"/admin/jobs/{job}/people", {**joseph, "date": str(SOON)}, 404)
    other("DELETE", f"/admin/jobs/{job}/people/{joseph['party_id']}/{SOON}", expect=404)
    theirs = other("POST", "/admin/services", service())["weekly"][0]["id"]
    assert other("GET", f"/admin/services/{theirs}/rota/{SOON}")["jobs"] == []


def test_changes_record_the_admin(rota, db):  # noqa: F811
    job = rota.job(2)
    rota.put("Joseph Fernandes", job)
    rota.admin("PUT", f"/admin/services/{rota.id}", {"start": "10:30", "end": "12:00"})
    for table in ("partyservice", "partyserviceschedule", "activitiesassignment",
                  "activityassignment_individual"):
        assert db.execute(text(f"SELECT createdby::text FROM {table}")).scalars().all() == [
            rota.admin.id]
    assert db.execute(text("SELECT lastupdatedby::text FROM partyserviceschedule")).scalar() == (
        rota.admin.id)
    church_names = db.execute(
        text("SELECT partyname FROM party WHERE partytypeid = 1 AND tenantid = :t"),
        {"t": TENANT_ID}).scalars().all()
    assert church_names == ["Grace"]


def test_a_special_service_takes_place_only_on_its_dates(rota, church):  # noqa: F811
    far = TODAY + timedelta(days=300)
    found = rota.admin("POST", "/admin/services", special(
        (far, "10:00", "11:30"), (SOON, "23:00", "00:15")))
    assert [(s["name"], s["date"], s["start"], s["end"], s["jobs"]) for s in found["special"]] == [
        ("Christmas Service", str(SOON), "23:00", "00:15", 0),
        ("Christmas Service", str(far), "10:00", "11:30", 0)]
    assert len(found["weekly"]) == 1
    assert [c["date"] for c in found["coming"] if c["special"]] == [str(SOON)]

    # Each date has its own jobs and people, also when it is far away.
    rota.id = found["special"][1]["service_id"]
    page = rota.on(far)
    assert (page["special"], page["previous"], page["next"]) == (True, None, None)
    job = rota.job(2, far)
    assert rota.admin("GET", "/admin/services")["special"][1]["to_fill"] == 1
    rota.put("Joseph Fernandes", job, far)
    after = rota.admin("GET", "/admin/services")["special"]
    assert [(s["jobs"], s["to_fill"]) for s in after] == [(0, 0), (1, 0)]
    assert [s["needs"] for s in after] == [[], [{"id": job, "name": "Welcome Team", "open_to_under_18s": False,
         "open_to_volunteers": False}]]
    assert [(t["date"], t["service"]) for t in church.joseph("GET", "/my-rota")] == [
        (str(far), "Christmas Service")]
    for other in (far - WEEK, far + WEEK):
        rota.admin("GET", f"/admin/services/{rota.id}/rota/{other}", expect=404)

    # Removing one date leaves the other and the weekly service.
    left = rota.admin("POST", f"/admin/services/{rota.id}/stop")
    assert [s["date"] for s in left["special"]] == [str(SOON)] and len(left["weekly"]) == 1
    assert church.joseph("GET", "/my-rota") == []


def test_the_name_and_time_of_a_service_can_be_changed(rota):
    new = rota.admin("POST", "/admin/services", special((SOON, "18:00", "19:00")))["special"][0]
    path = f"/admin/services/{new['service_id']}"
    changed = rota.admin("PUT", path, {"start": "22:30", "end": "00:30", "name": " Watchnight "})
    assert [(s["name"], s["start"], s["end"]) for s in changed["special"]] == [
        ("Watchnight", "22:30", "00:30")]
    changed = rota.admin("PUT", path, {"start": "22:00", "end": "00:30"})
    assert changed["special"][0]["name"] == "Watchnight"


def test_a_weekly_service_can_start_later(rota):
    first = SOON + 2 * WEEK
    found = rota.admin("POST", "/admin/services", service(first, start="19:30", end="20:30", name=" "))
    assert [c["date"] for c in found["coming"] if c["start"] == "19:30"] == [
        str(first), str(first + WEEK)]
    new = next(s for s in found["weekly"] if s["start"] == "19:30")
    assert (new["name"], new["first_date"]) == ("Sunday Worship", str(first))
    rota.admin("POST", f"/admin/services/{new['id']}/jobs", {"activity_type_id": 1})
    assert len(rota.admin("POST", f"/admin/services/{new['id']}/stop")["weekly"]) == 1


def test_special_services_that_are_refused(rota, db):  # noqa: F811
    evening = (SOON, "18:00", "19:00")
    rota.admin("POST", "/admin/services", special(evening))
    assert "already in the list" in rota.admin("POST", "/admin/services", special(
        (SOON + WEEK, "18:00", "19:00"), evening), 409)
    assert "already in the list" in rota.admin(
        "POST", "/admin/services", special((SOON, "10:00", "11:00"), name=None), 409)
    assert "today on" in rota.admin(
        "POST", "/admin/services", special((TODAY - WEEK, "18:00", "19:00")), 409)
    # Nothing is saved when one of the dates is refused.
    assert len(rota.admin("GET", "/admin/services")["special"]) == 1
    for wrong in (
        special(), special(evening, evening), special(evening, (SOON + WEEK, "18:00", "19:00"),
                                                      every_week=True),
        special((SOON, "18:00", "18:00")), special((SOON, "19:00", "18:00")),
        special(evening, name="x" * 61),
    ):
        response = rota.admin.client.post(
            "/admin/services", json=wrong, headers=rota.admin.headers)
        assert response.status_code == 422

    db.execute(text("UPDATE partyserviceschedule SET startdate = :d, enddate = :d WHERE isspecial"),
               {"d": SOON - WEEK})
    past = db.execute(
        text("SELECT servicescheduleid FROM partyserviceschedule WHERE isspecial")).scalar()
    db.commit()
    assert rota.admin("GET", "/admin/services")["special"] == []
    for method, end, body in (("PUT", "", {"start": "18:00", "end": "20:00"}), ("POST", "/stop", None),
                              ("POST", "/jobs", {"activity_type_id": 1})):
        assert "taken place" in rota.admin(method, f"/admin/services/{past}{end}", body, 409)


@pytest.fixture
def maria(rota, church):  # noqa: F811
    """A child of Joseph, on a job that is open to under 18s."""
    church.add(church.joseph, MARIA)

    class Maria:
        job = rota.job(2)
        id = None

        def open(self, is_open=True, expect=None):
            return rota.admin(
                "PUT", f"/admin/jobs/{self.job}", {"open_to_under_18s": is_open}, expect)

        def put(self, day=SOON, job=None, expect=None):
            return rota.admin("POST", f"/admin/jobs/{job or self.job}/people",
                              {"party_id": self.id, "date": str(day)}, expect)

        def answer(self, who, is_accepted, day=SOON, expect=None):
            return who("PUT", f"/my-rota/{self.job}/{self.id}/{day}",
                       {"is_accepted": is_accepted, "note": "Away that weekend"}, expect)

        def on(self, day=SOON):
            return next(p for j in rota.on(day)["jobs"] for p in j["people"]
                        if p["party_id"] == self.id)

    found = Maria()
    found.id = next(p["party_id"] for p in rota.admin("GET", "/admin/people?under_18s=true")
                    if p["name"] == "Maria Fernandes")
    return found


def test_a_child_can_only_do_a_job_that_is_open_to_them(rota, maria, db):  # noqa: F811
    listed = {p["name"]: p["is_under_18"] for p in rota.admin("GET", "/admin/people?under_18s=true")}
    assert listed["Maria Fernandes"] and not listed["Joseph Fernandes"]
    assert "can't be chosen" in maria.put(expect=409)
    maria.open()
    maria.put()
    assert rota.on()["jobs"][0]["open_to_under_18s"]
    assert rota.admin("GET", "/admin/services")["weekly"][0]["needs"][0]["open_to_under_18s"]
    assert "Maria Fernandes is under 18" in maria.open(False, 409)
    # Another job of the same service is still for adults, and so are roles.
    assert "can't be chosen" in maria.put(job=rota.job(16), expect=409)
    assert "can't be chosen" in rota.admin("POST", "/admin/serving", {
        "party_id": maria.id, "role_id": 1, "start": str(TODAY)}, 409)
    rota.admin("DELETE", f"/admin/jobs/{maria.job}/people/{maria.id}/{SOON}")
    maria.open(False)
    assert "can't be chosen" in maria.put(expect=409)


def test_a_parent_accepts_or_declines(rota, church, maria, db):  # noqa: F811
    maria.open()
    maria.put()
    rota.put("Grace Okafor", maria.job)

    def to_fill():
        return rota.admin("GET", "/admin/services")["coming"][0]["to_fill"]

    assert (maria.on()["answer"], maria.on()["parent_has_login"]) == ("waiting", True)
    turn, = church.joseph("GET", "/my-rota")
    assert (turn["relative"], turn["answer"], turn["with"]) == ("Maria", "waiting", ["Grace Okafor"])
    own, = church.grace("GET", "/my-rota")
    assert (own["relative"], own["answer"], own["with"]) == (None, None, ["Maria"])

    # Only a parent can answer, not another member and not the admin.
    for who in (church.grace, church.admin):
        assert "only answer for" in maria.answer(who, True, expect=404)
    assert maria.answer(church.joseph, True)[0]["answer"] == "accepted"
    assert maria.on()["answer"] == "accepted"
    saved = db.execute(text(
        "SELECT answeredby::text, answereddate IS NOT NULL FROM activityassignment_individual "
        "WHERE partyid = :id"), {"id": maria.id}).one()
    db.commit()
    assert tuple(saved) == (church.joseph.id, True)

    grace = rota.person("Grace Okafor")["party_id"]
    rota.admin("DELETE", f"/admin/jobs/{maria.job}/people/{grace}/{SOON}")
    assert to_fill() == 0
    assert maria.answer(church.joseph, False)[0]["answer"] == "declined"
    assert maria.on()["answer"] == "declined" and to_fill() == 1

    assert "no longer" in maria.answer(church.joseph, True, SOON + WEEK, 404)
    had_a_rota_last_week(db, rota, maria.job)
    assert "past" in maria.answer(church.joseph, True, SOON - WEEK, 409)


def test_a_child_without_a_parent_who_can_sign_in(rota, church, maria):  # noqa: F811
    maria.open()
    maria.put()
    rota.admin("PATCH", f"/admin/members/{church.joseph.id}", {"status": "inactive"})
    assert maria.on()["parent_has_login"] is False


def test_children_need_an_adult_at_the_same_service(rota, church, maria):  # noqa: F811
    assert not rota.on()["needs_adult"]  # Nobody is serving yet.
    maria.open()
    maria.put()
    assert rota.on()["needs_adult"]
    rota.put("Joseph Fernandes", rota.job(16))
    assert not rota.on()["needs_adult"]
    # The parent's own job and the child's are separate entries.
    assert [(t["relative"], t["job"]) for t in church.joseph("GET", "/my-rota")] == [
        (None, "Sound Desk Operator"), ("Maria", "Welcome Team")]


def test_a_wife_without_a_login(rota, church, db):  # noqa: F811
    """Her husband sees her jobs and says when she can't do one, until she has a login."""
    job = rota.job(2)
    church.add(church.joseph, ANITA)
    rota.put("Anita Fernandes", job)
    anita = rota.person("Anita Fernandes")["party_id"]

    def answer(who, is_accepted, day=SOON, expect=None):
        return who("PUT", f"/my-rota/{job}/{anita}/{day}",
                   {"is_accepted": is_accepted, "note": "Visiting family"}, expect)

    turn, = church.joseph("GET", "/my-rota")
    assert (turn["relative"], turn["answer"], turn["can_answer"]) == ("Anita", None, True)
    assert church.grace("GET", "/my-rota") == []
    for who in (church.grace, church.admin):
        assert "only answer for" in answer(who, False, expect=404)
    turn, = answer(church.joseph, False)
    assert (turn["answer"], turn["note"]) == ("declined", "Visiting family")
    person, = rota.on()["jobs"][0]["people"]
    assert (person["answer"], person["note"]) == ("declined", "Visiting family")
    # She is an adult, so nothing is left to accept.
    turn, = answer(church.joseph, True)
    assert (turn["answer"], turn["note"]) == (None, None)
    assert "Anita is no longer" in answer(church.joseph, False, SOON + WEEK, 404)

    # Once she has a login, he still sees it, but only she answers.
    rota.admin("POST", f"/admin/people/{anita}/invite",
               {"email": "anita@x.org", "password": "correct-horse"})
    turn, = church.joseph("GET", "/my-rota")
    assert (turn["relative"], turn["has_login"], turn["can_answer"]) == ("Anita", True, False)
    assert "only answer for" in answer(church.joseph, False, expect=404)


def test_a_wife_who_is_not_approved_yet(rota, church, db):  # noqa: F811
    church.ask(church.joseph, ANITA)
    found = db.execute(text("SELECT partyid FROM party WHERE partyname LIKE 'Anita%'")).scalar()
    db.execute(text("INSERT INTO activityassignment_individual "
                    "(activitiesassignmentid, partyid, assignmentdate) VALUES (:job, :id, :day)"),
               {"job": rota.job(2), "id": found, "day": SOON})
    db.commit()
    assert church.joseph("GET", "/my-rota") == []
    church.approve("Anita")
    assert [t["relative"] for t in church.joseph("GET", "/my-rota")] == ["Anita"]


def share(*people):
    """Everyone agrees to share jobs with everyone who can."""
    for who in people:
        for other in who("GET", "/directory/sharing"):
            who("PUT", f"/directory/my-family/{other['party_id']}/sharing", {"is_sharing": True})


def test_a_grown_up_child_without_a_login(rota, church):  # noqa: F811
    job = rota.job(2)
    church.add(church.joseph, {**MARIA, "is_under_18": False, "has_no_contact": True})
    church.add(church.joseph, {"relationship": "child", "user_id": church.grace.id})
    for name in ("Maria Fernandes", "Grace Okafor", "Joseph Fernandes"):
        rota.put(name, job)
    # Grace has a login, so only she answers, and both have to agree first.
    assert [t["relative"] for t in church.joseph("GET", "/my-rota")] == [None, "Maria"]
    share(church.joseph, church.grace)
    turns = church.joseph("GET", "/my-rota")
    assert [(t["relative"], t["can_answer"]) for t in turns] == [
        (None, True), ("Grace", False), ("Maria", True)]
    # It works both ways. She sees his jobs, but never answers for a parent.
    turns_of_grace = church.grace("GET", "/my-rota")
    assert [(t["relative"], t["can_answer"]) for t in turns_of_grace] == [
        (None, True), ("Joseph", False)]
    turns = church.joseph("PUT", f"/my-rota/{job}/{turns[2]['party_id']}/{SOON}",
                          {"is_accepted": False, "note": "Exams"})
    assert turns[2]["answer"] == "declined"


def test_a_father_with_and_without_a_login(rota, church):  # noqa: F811
    """Joseph answers for his father, and only sees the jobs of a sister who has a login."""
    job = rota.job(2)
    church.add(church.joseph, THOMAS)
    church.add(church.joseph, {"relationship": "sister", "user_id": church.grace.id})
    for name in ("Thomas Fernandes", "Grace Okafor"):
        rota.put(name, job)
    share(church.joseph, church.grace)
    grace, thomas = church.joseph("GET", "/my-rota")
    assert (grace["relative"], grace["has_login"], grace["can_answer"]) == ("Grace", True, False)
    assert (thomas["relative"], thomas["has_login"], thomas["can_answer"]) == ("Thomas", False, True)

    def decline(who, turn, expect=None):
        return who("PUT", f"/my-rota/{job}/{turn['party_id']}/{SOON}",
                   {"is_accepted": False, "note": "Away"}, expect)

    assert "only answer for" in decline(church.joseph, grace, 404)
    assert [t["answer"] for t in decline(church.joseph, thomas)] == [None, "declined"]
    # Joseph sees that Grace declined, but not why.
    assert [t["note"] for t in decline(church.grace, grace)] == ["Away"]
    seen, _ = church.joseph("GET", "/my-rota")
    assert (seen["relative"], seen["answer"], seen["note"], seen["can_answer"]) == (
        "Grace", "declined", None, False)


def test_sharing_jobs_needs_both(rota, church):  # noqa: F811
    """Joseph adds his father, who has a login. Neither sees the other's jobs before both agree."""
    job = rota.job(2)
    church.ask(church.joseph, THOMAS)
    church.approve("Thomas", login=church.grace)
    for name in ("Joseph Fernandes", "Grace Okafor"):
        rota.put(name, job)

    def seen(who):
        return [t["relative"] for t in who("GET", "/my-rota")]

    def answer(who, other, is_sharing, expect=None):
        return who("PUT", f"/directory/my-family/{other['party_id']}/sharing",
                   {"is_sharing": is_sharing}, expect)

    # Joseph agreed by adding him, so only his father is asked.
    father, = church.joseph("GET", "/directory/sharing")
    son, = church.grace("GET", "/directory/sharing")
    assert (father["relationship"], father["i_share"], father["they_share"], father["is_asked"]) == (
        "father", True, False, False)
    assert (son["name"], son["has_me_as"], son["i_share"], son["they_share"], son["is_asked"]) == (
        "Joseph Fernandes", "father", None, True, True)
    assert (seen(church.joseph), seen(church.grace)) == ([None], [None])

    # Joseph can't tell a "no" from no answer.
    answer(church.grace, son, False)
    assert church.joseph("GET", "/directory/sharing") == [father]
    assert (seen(church.joseph), seen(church.grace)) == ([None], [None])

    family = answer(church.grace, son, True)
    assert (family["members"], family["sharing"][0]["i_share"]) == ([], True)
    assert (seen(church.joseph), seen(church.grace)) == ([None, "Grace"], [None, "Joseph"])

    # Either can stop it, for both.
    answer(church.joseph, father, False)
    assert (seen(church.joseph), seen(church.grace)) == ([None], [None])
    assert church.admin("GET", "/directory/sharing") == []
    answer(church.admin, son, True, 404)


def test_adding_each_other_and_being_added_by_an_admin(rota, church):  # noqa: F811
    church.add(church.joseph, {"relationship": "sister", "user_id": church.grace.id})
    # Neither asked for it, so both are asked.
    for who in (church.joseph, church.grace):
        assert [p["is_asked"] for p in who("GET", "/directory/sharing")] == [True]
    # Adding him herself is her answer. He is still one person, linked twice.
    church.ask(church.grace, {**THOMAS, "relationship": "brother"})
    church.approve("Thomas", login=church.joseph)
    joseph, = church.grace("GET", "/directory/sharing")
    assert (joseph["relationship"], joseph["has_me_as"], joseph["i_share"]) == (
        "brother", "sister", True)
    grace, = church.joseph("GET", "/directory/sharing")
    assert (grace["they_share"], grace["is_asked"]) == (True, True)
    # A "no" is one answer for both links, and then she is not asked in vain.
    church.joseph("PUT", f"/directory/my-family/{grace['party_id']}/sharing", {"is_sharing": False})
    joseph, = church.grace("GET", "/directory/sharing")
    assert (joseph["they_share"], joseph["is_asked"]) == (False, False)


def test_a_husband_and_wife_are_not_asked(rota, church):  # noqa: F811
    church.add(church.joseph, {"relationship": "wife", "user_id": church.grace.id})
    rota.put("Grace Okafor", rota.job(2))
    assert church.joseph("GET", "/directory/sharing") == []
    assert [t["relative"] for t in church.joseph("GET", "/my-rota")] == ["Grace"]
