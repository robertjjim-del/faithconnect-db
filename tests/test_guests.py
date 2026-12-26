"""Guests on the rota, who are not in the church and have no login."""

from sqlalchemy import text

from tests.test_auth_security import add_second_church
from tests.test_directory import MARIA, Person, church, db  # noqa: F401
from tests.test_rota import SOON, TODAY, WEEK, rota  # noqa: F401

JOHN = {"name": "John Mathew", "comes_from": "Grace Church, Croydon", "phone": "07700 900123"}


def add(rota, job, day=SOON, expect=None, **choice):  # noqa: F811
    return rota.admin("POST", f"/admin/jobs/{job}/guests",
                      {"date": str(day), **(choice or {"guest": JOHN})}, expect)


def test_members_see_a_guest_but_not_the_phone(rota, church, db):  # noqa: F811
    speaker = rota.job(1)
    assert rota.admin("GET", "/admin/home")["to_fill"][0]["allows_guests"]
    add(rota, speaker)
    seen, = church.joseph("GET", f"/services/{rota.id}/rota/{SOON}")["jobs"]
    assert (seen["people"], seen["guests"], seen["can_offer"]) == (
        [], [{"name": "John Mathew", "comes_from": "Grace Church, Croydon"}], False)
    person, = rota.on()["jobs"][0]["people"]
    assert (person["name"], person["phone"], person["party_id"]) == (
        "John Mathew", "07700 900123", None)
    # The job is filled on that date only.
    assert [c["to_fill"] for c in rota.admin("GET", "/admin/services")["coming"]] == [0, 1, 1, 1]
    # A guest is not in the church.
    for path in ("/admin/people?under_18s=true", "/admin/members", "/admin/people-without-login"):
        assert "John Mathew" not in str(rota.admin("GET", path))
    assert db.execute(text("SELECT count(*) FROM party WHERE partyname ILIKE 'john%'")).scalar() == 0
    assert db.execute(text("SELECT createdby::text FROM guest")).scalar() == rota.admin.id
    assert db.execute(
        text("SELECT createdby::text FROM activityassignment_guest")).scalar() == rota.admin.id
    db.commit()

    # Someone doing the same job sees who it is with.
    rota.put("Joseph Fernandes", speaker)
    assert church.joseph("GET", "/my-rota")[0]["with"] == ["John Mathew (guest)"]


def test_a_guest_is_remembered(rota):  # noqa: F811
    speaker = rota.job(1)
    add(rota, speaker)
    guest, = rota.admin("GET", "/admin/guests")
    assert {key: guest[key] for key in JOHN} == JOHN
    add(rota, speaker, SOON + WEEK, guest_id=guest["guest_id"])
    # Typing the same guest again finds them, and keeps the phone number.
    add(rota, speaker, SOON + 2 * WEEK,
        guest={"name": " john  mathew ", "comes_from": "grace church, Croydon"})
    add(rota, speaker)
    assert rota.admin("GET", "/admin/guests") == [guest]
    assert rota.names(SOON + 2 * WEEK) == {"Speaker": ["John Mathew"]}

    path = f"/admin/guests/{guest['guest_id']}"
    rota.admin("PUT", path, {**JOHN, "name": "Jon Mathew"})
    assert rota.names() == {"Speaker": ["Jon Mathew"]}
    add(rota, speaker)
    assert len(rota.admin("GET", "/admin/guests")) == 2
    assert "Another guest" in rota.admin("PUT", path, JOHN, 409)

    rota.admin("DELETE", f"/admin/jobs/{speaker}/guests/{guest['guest_id']}/{SOON}")
    assert rota.names() == {"Speaker": ["John Mathew"]}


def test_a_guest_instead_of_someone_who_declined(rota, church):  # noqa: F811
    speaker = rota.job(1)
    rota.put("Joseph Fernandes", speaker)
    joseph = rota.person("Joseph Fernandes")["party_id"]
    church.joseph("PUT", f"/my-rota/{speaker}/{joseph}/{SOON}",
                  {"is_accepted": False, "note": "Away"})
    waiting, = rota.admin("GET", "/admin/rota-answers")
    assert (waiting["allows_guests"], waiting["is_filled"]) == (True, False)
    add(rota, speaker)
    assert rota.admin("GET", "/admin/rota-answers")[0]["is_filled"]
    add(rota, speaker, guest=JOHN, instead_of=joseph)
    assert rota.names() == {"Speaker": ["John Mathew"]}
    assert rota.admin("GET", "/admin/rota-answers") == []


def test_guests_can_not_do_jobs_that_need_checks(rota, church, db):  # noqa: F811
    db.execute(text("UPDATE ref_activitytype SET allowsguests = false WHERE activitytypeid = 2"))
    db.commit()
    children = rota.job(2)
    assert rota.on()["jobs"][0]["allows_guests"] is False
    assert "safeguarding" in add(rota, children, expect=409)
    assert rota.admin("GET", "/admin/guests") == []

    # A guest is not the adult that children need at a service.
    church.add(church.joseph, MARIA)
    sound = rota.job(16)
    rota.admin("PUT", f"/admin/jobs/{sound}", {"open_to_under_18s": True})
    add(rota, rota.job(1))
    assert not rota.on()["needs_adult"]
    maria = next(p for p in rota.admin("GET", "/admin/people?under_18s=true")
                 if p["name"] == "Maria Fernandes")
    rota.admin("POST", f"/admin/jobs/{sound}/people",
               {"party_id": maria["party_id"], "date": str(SOON)})
    assert rota.on()["needs_adult"]
    rota.put("Joseph Fernandes", sound)
    assert not rota.on()["needs_adult"]


def test_removing_a_guest_keeps_the_past(rota, db):  # noqa: F811
    speaker = rota.job(1)
    add(rota, speaker)
    path = f"/admin/guests/{rota.admin('GET', '/admin/guests')[0]['guest_id']}"
    rota.admin("DELETE", path)
    assert db.execute(text("SELECT count(*) FROM guest")).scalar() == 0
    db.commit()

    add(rota, speaker)
    guest, = rota.admin("GET", "/admin/guests")
    path = f"/admin/guests/{guest['guest_id']}"
    # Pretend the service is older, with the guest there last week.
    db.execute(text("UPDATE partyserviceschedule SET startdate = :d"), {"d": SOON - 2 * WEEK})
    db.execute(text("INSERT INTO activityassignment_guest VALUES (:job, :id, :day)"),
               {"job": speaker, "id": guest["guest_id"], "day": SOON - WEEK})
    db.commit()
    assert "past" in add(rota, speaker, SOON - WEEK, 409)
    past = f"/admin/jobs/{speaker}/guests/{guest['guest_id']}/{SOON - WEEK}"
    assert "past" in rota.admin("DELETE", past, expect=409)
    rota.admin("DELETE", path)
    assert rota.admin("GET", "/admin/guests") == []
    assert rota.names() == {"Speaker": []}
    assert rota.names(SOON - WEEK) == {"Speaker": ["John Mathew"]}
    assert db.execute(text("SELECT phone FROM guest")).scalar() is None
    db.commit()
    assert "not in your list" in add(rota, speaker, guest_id=guest["guest_id"], expect=409)
    # Stopping the job takes guests off too, and keeps the past.
    add(rota, speaker)
    rota.admin("POST", f"/admin/jobs/{speaker}/stop", {"from_date": str(TODAY)})
    assert rota.names() == {}
    assert rota.names(SOON - WEEK) == {"Speaker": ["John Mathew"]}


def test_guests_belong_to_one_church(rota, church, db):  # noqa: F811
    speaker = rota.job(1)
    add(rota, speaker)
    guest, = rota.admin("GET", "/admin/guests")
    church.joseph("GET", "/admin/guests", expect=403)
    add_second_church(db)
    other = Person.__new__(Person)
    other.client = church.joseph.client
    other.sign_in("admin2@x.org")
    assert other("GET", "/admin/guests") == []
    path = f"/admin/guests/{guest['guest_id']}"
    other("PUT", path, JOHN, 404)
    other("DELETE", path, expect=404)
    other("DELETE", f"/admin/jobs/{speaker}/guests/{guest['guest_id']}/{SOON}", expect=404)
    other("POST", f"/admin/jobs/{speaker}/guests", {"date": str(SOON), "guest": JOHN}, 404)
    theirs = other("POST", "/admin/services", {
        "service_type_id": 1, "every_week": True,
        "dates": [{"date": str(SOON), "start": "10:00", "end": "11:30"}]})["weekly"][0]["id"]
    other("POST", f"/admin/services/{theirs}/jobs", {"activity_type_id": 1})
    job = other("GET", f"/admin/services/{theirs}/rota/{SOON}")["jobs"][0]["id"]
    assert "not in your list" in other("POST", f"/admin/jobs/{job}/guests",
                                       {"date": str(SOON), "guest_id": guest["guest_id"]}, 409)


def test_what_is_typed_is_checked(rota):  # noqa: F811
    job = rota.job(1)
    for wrong in ({}, {"guest": JOHN, "guest_id": 1}, {"guest": {"name": "  "}},
                  {"guest": {**JOHN, "phone": "call me"}}, {"guest": {"name": "x" * 101}}):
        response = rota.admin.client.post(
            f"/admin/jobs/{job}/guests", json={"date": str(SOON), **wrong},
            headers=rota.admin.headers)
        assert response.status_code == 422
