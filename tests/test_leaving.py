"""Removing someone from one church, while their login keeps opening another."""

from datetime import timedelta

import pytest
from sqlalchemy import text

from tests.test_auth_security import add_second_church, login
from tests.test_directory import ANITA, MARIA, Person, church, db  # noqa: F401
from tests.test_rota import SOON, TODAY, WEEK, rota  # noqa: F401
from tests.test_signups import NEW, approve, code, join, lookups, waiting  # noqa: F401


@pytest.fixture
def hope(church, db):  # noqa: F811
    """Another church, which Joseph belongs to as well."""
    tenant_id = add_second_church(db)
    db.execute(
        text("INSERT INTO user_tenants (userid, tenantid, role_id) VALUES (:id, :tenant, 27)"),
        {"id": church.joseph.id, "tenant": tenant_id},
    )
    db.commit()
    return tenant_id


def remove(church, who, expect=None):  # noqa: F811
    return church.admin("DELETE", f"/admin/members/{who.id}", expect=expect)


def members(church):  # noqa: F811
    return {m["username"]: m for m in church.admin("GET", "/admin/members")}


def test_only_this_church_ends(church, hope):  # noqa: F811
    client = church.admin.client
    church.joseph.list_me()
    assert members(church)["joseph@x.org"]["in_other_church"]
    assert not members(church)["grace@x.org"]["in_other_church"]
    assert remove(church, church.joseph) == {"rota_jobs": 0}

    # The session that is still open ends too.
    church.joseph("GET", "/directory/me", expect=403)
    assert "joseph@x.org" not in members(church)
    assert church.grace.names() == []
    for path in ("/admin/people", "/admin/people-without-login"):
        assert "Joseph Fernandes" not in [p["name"] for p in church.admin("GET", path)]

    session = login(client, "joseph@x.org").json()
    assert [c["tenant_id"] for c in session["churches"]] == [hope]
    assert session["tenant_name"] == "Hope"
    there = {"Authorization": f"Bearer {login(client, 'admin2@x.org').json()['token']}"}
    [joseph] = [m for m in client.get("/admin/members", headers=there).json()
                if m["username"] == "joseph@x.org"]
    assert (joseph["is_active"], joseph["role_name"], joseph["in_other_church"]) == (
        True, "Member", False)
    remove(church, church.joseph, expect=404)


def test_who_can_not_be_removed(church, hope, db):  # noqa: F811
    assert "Deactivate" in remove(church, church.grace, 409)
    for user_id in (church.admin.id, church.grace.id):
        db.execute(text("INSERT INTO user_tenants (userid, tenantid) VALUES (:u, :t)"),
                   {"u": user_id, "t": hope})
    db.commit()
    assert "yourself" in remove(church, church.admin, 409)
    church.joseph("DELETE", f"/admin/members/{church.grace.id}", expect=403)
    other = Person(church.admin.client, db, "eve@x.org", "Eve", "Cole")
    db.execute(text("UPDATE user_tenants SET tenantid = :t WHERE userid = :u"),
               {"u": other.id, "t": hope})
    db.commit()
    remove(church, other, 404)
    # Another admin can be removed.
    db.execute(text("UPDATE user_tenants SET role_id = 26 WHERE userid = :u AND tenantid <> :t"),
               {"u": church.grace.id, "t": hope})
    db.commit()
    remove(church, church.grace)


def test_the_rota_is_freed_but_the_past_stays(church, rota, hope, db):  # noqa: F811
    job, sound = rota.job(1), rota.job(2)
    for day in (SOON, SOON + WEEK):
        rota.put("Joseph Fernandes", job, day)
    rota.put("Grace Okafor", sound)
    rota.put("Joseph Fernandes", sound)
    party_id = rota.person("Joseph Fernandes")["party_id"]
    # He said no to this one, so it is not a job that he did.
    church.joseph("PUT", f"/my-rota/{sound}/{party_id}/{SOON}", {"is_accepted": False, "note": "Away"})
    db.execute(
        text("INSERT INTO activityassignment_individual "
             "(activitiesassignmentid, partyid, assignmentdate) VALUES (:job, :id, :day)"),
        {"job": job, "id": party_id, "day": SOON - WEEK},
    )
    for role, start in ((1, TODAY - timedelta(days=30)), (27, TODAY + WEEK)):
        db.execute(text("INSERT INTO partyroleassignment (partyid, roleid, startdate) "
                        "VALUES (:id, :role, :start)"), {"id": party_id, "role": role, "start": start})
    db.commit()

    assert remove(church, church.joseph) == {"rota_jobs": 2}
    assert rota.names() == {"Speaker": [], "Welcome Team": ["Grace Okafor"]}
    assert db.execute(text("SELECT assignmentdate FROM activityassignment_individual "
                           "WHERE partyid = :id"), {"id": party_id}).scalars().all() == [SOON - WEEK]
    roles = church.admin("GET", "/admin/serving")
    assert roles["now"] == []
    assert [(r["name"], r["role"], r["end"]) for r in roles["past"]] == [
        ("Joseph Fernandes", "Pastor", str(TODAY - timedelta(days=1)))]


def test_the_family_stays_and_children_are_hidden(church, hope):  # noqa: F811
    church.add(church.joseph, ANITA)
    church.add(church.joseph, MARIA)
    church.joseph.list_me()
    remove(church, church.joseph)
    assert church.grace.names() == ["Anita Fernandes"]
    [found] = church.grace("GET", "/directory")
    assert found["family"] == []
    left = church.admin("GET", "/admin/people-without-login")
    assert [(p["name"], p["relationship"], p["family_of"]) for p in left] == [
        ("Anita Fernandes", "wife", "Joseph Fernandes"),
        ("Maria Fernandes", "child", "Joseph Fernandes"),
    ]
    assert church.admin("GET", "/admin/duplicates")["pairs"] == []


def test_a_request_they_made_can_still_be_decided(church, hope):  # noqa: F811
    church.ask(church.joseph, ANITA)
    remove(church, church.joseph)
    assert church.requests()["Anita"]["family_of"] == "Joseph Fernandes"
    church.approve("Anita")


def test_coming_back_reconnects_the_same_record(church, hope, join):  # noqa: F811
    church.add(church.joseph, ANITA)
    before = church.admin("GET", f"/admin/members/{church.joseph.id}/record")["party_id"]
    remove(church, church.joseph)
    join(firstname="Joseph", lastname="Fernandes", email="joseph@x.org")
    [row] = waiting(church)
    [match] = [m for m in row["matches"] if m["party_id"] == before]
    assert match["has_left"] and row["has_login"]
    approve(church, row, decision="same", same_as=before, use_new_name=False)
    church.joseph.sign_in("joseph@x.org")
    after = church.admin("GET", f"/admin/members/{church.joseph.id}/record")
    assert (after["party_id"], after["family"]) == (before, ["Husband of Anita Fernandes"])
    assert "Joseph Fernandes" in [p["name"] for p in church.admin("GET", "/admin/people")]
    assert church.joseph("GET", "/directory/me")["is_listed"] is False
