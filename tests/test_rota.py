"""Weekly services and rotas, tested on the tables in schema.sql."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from tests.test_auth_security import TENANT_ID, add_second_church
from tests.test_directory import ANITA, MARIA, Person, church, db  # noqa: F401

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
    return {"service_type_id": 1, "day_id": day.isoweekday(), "start": "10:00", "end": "11:30",
            **changes}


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
    found = rota.admin("GET", "/admin/services")
    assert found["weekly"] == [{"id": rota.id, "name": "Sunday Worship", "start": "10:00",
                                "end": "11:30", "day": f"{SOON:%A}"}]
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


def test_the_past_can_not_be_changed(rota, db):  # noqa: F811
    job = rota.job(2)
    rota.put("Joseph Fernandes", job)
    had_a_rota_last_week(db, rota, job)
    last_week = SOON - WEEK
    person = rota.on(last_week)["jobs"][0]["people"][0]["party_id"]
    assert "past" in rota.put("Grace Okafor", job, last_week, 409)
    assert "past" in rota.admin("DELETE", f"/admin/jobs/{job}/people/{person}/{last_week}", expect=409)
    assert "past" in rota.admin("POST", f"/admin/jobs/{job}/stop", {"from_date": str(last_week)}, 409)


def test_stopping_a_service(rota, church, db):  # noqa: F811
    job = rota.job(2)
    rota.put("Joseph Fernandes", job)
    had_a_rota_last_week(db, rota, job)
    assert rota.admin("POST", f"/admin/services/{rota.id}/stop") == {"weekly": [], "coming": []}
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
    assert other("GET", "/admin/services") == {"weekly": [], "coming": []}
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
