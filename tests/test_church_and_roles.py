"""Church details, roles and safeguarding checks, tested on the tables in schema.sql."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from tests.test_auth_security import TENANT_ID, add_second_church
from tests.test_directory import ADDRESS, Person, church, db  # noqa: F401

LOOKUPS = """
INSERT INTO partycontacttype VALUES (2, 'Phone'), (4, 'Website');
INSERT INTO ref_partytype VALUES (6, 'Trust');
INSERT INTO ref_relationshiptype VALUES (5, 'Part Of');
INSERT INTO ref_religion VALUES (1, 'Christian'), (2, 'Muslim');
INSERT INTO religious_denomination VALUES (105, 1, 'Evangelical'), (201, 2, 'Sunni');
INSERT INTO ref_role VALUES (5, 'Trustee'), (10, 'Youth Worker');
INSERT INTO ref_status VALUES (4, 'Suspended'), (12, 'Expired');
INSERT INTO ref_compliancechecktype VALUES (1, 'DBS'), (2, 'Safeguarding Training');
INSERT INTO ref_individual_compliancecheck VALUES (1, 'Basic'), (3, 'Enhanced');
"""
TODAY = date.today()
DETAILS = {
    "religion_id": 1, "denomination_id": 105, "founded": 1999, "charity_number": " 123456 ",
    "email": "office@grace.org", "phone": "020 7946 0001", "website": "grace.org",
    "address": ADDRESS, "vision": "See", "mission": "Go", "statement_of_faith": "Believe",
}


def ago(days):
    return str(TODAY - timedelta(days=days))


@pytest.fixture
def admin(church, db):  # noqa: F811
    db.execute(text(LOOKUPS))
    db.commit()
    return church.admin


@pytest.fixture
def other(admin, db):  # noqa: F811
    add_second_church(db)
    person = Person.__new__(Person)
    person.client = admin.client
    person.sign_in("admin2@x.org")
    return person


def person(admin, name):
    found = {p["name"]: p for p in admin("GET", "/admin/people")}[name]
    return {key: found[key] for key in ("party_id", "user_id")}


def give(admin, name, role_id=5, start="2023-01-01"):
    return admin("POST", "/admin/serving", {**person(admin, name), "role_id": role_id, "start": start})


# --- Church details ---
def test_church_details_start_empty_and_can_be_saved(admin, db):  # noqa: F811
    empty = admin("GET", "/admin/church")
    assert empty["name"] == "Grace" and not any(
        value for key, value in empty.items() if key != "name")

    saved = admin("PUT", "/admin/church", DETAILS)
    assert (saved["religion"], saved["denomination"], saved["founded"]) == (
        "Christian", "Evangelical", 1999)
    assert (saved["charity_number"], saved["website"]) == ("123456", "https://grace.org")
    assert saved["address_text"] == "12 Example Street, London AB1 2CD"
    assert admin("GET", "/admin/church") == saved

    fewer = admin("PUT", "/admin/church", {"religion_id": 2, "phone": "020 7946 0002"})
    assert (fewer["religion"], fewer["denomination"], fewer["phone"]) == (
        "Muslim", None, "020 7946 0002")
    assert not any(fewer[key] for key in ("email", "website", "address", "vision", "founded"))
    for table in ("party_religiousprofile", "partymode_of_contact"):
        row = db.execute(
            text(f"SELECT createdby::text, lastupdatedby::text FROM {table}")).one()
        assert tuple(row) == (admin.id, admin.id)
    db.commit()


def test_saving_the_church_keeps_what_the_screen_does_not_show(admin, db):  # noqa: F811
    admin("PUT", "/admin/church", DETAILS)
    db.execute(text("UPDATE party_religiousprofile SET trustregistrationnumber = 'T1'"))
    db.execute(text(
        "WITH trust AS (INSERT INTO party (partyname, partytypeid, operation_status, tenantid) "
        "VALUES ('A Trust', 6, 1, :t) RETURNING partyid) INSERT INTO partyrelationship "
        "(relationshiptypeid, child_party, parent_party) SELECT 5, c.partyid, trust.partyid "
        "FROM trust, party c WHERE c.partyname = 'Grace'"), {"t": TENANT_ID})
    db.commit()
    assert admin("PUT", "/admin/church", {**DETAILS, "founded": 2000})["part_of"] == ["A Trust"]
    assert db.execute(text(
        "SELECT trustregistrationnumber, legalname FROM party_religiousprofile")).one() == (
        "T1", "Grace")
    db.commit()


def test_church_details_are_checked(admin, church, other):  # noqa: F811
    assert "denomination" in admin("PUT", "/admin/church", {**DETAILS, "denomination_id": 201}, 409)
    assert "religion" in admin("PUT", "/admin/church", {"religion_id": 9}, 409)
    for wrong in ({"website": "not a site"}, {"founded": TODAY.year + 1}, {"phone": "x"}):
        response = admin.client.put(
            "/admin/church", json={**DETAILS, **wrong}, headers=admin.headers)
        assert response.status_code == 422
    admin("PUT", "/admin/church", DETAILS)
    assert other("GET", "/admin/church")["email"] is None
    for path in ("church", "home", "serving", "checks"):
        church.joseph("GET", f"/admin/{path}", expect=403)


# --- Roles ---
def test_giving_and_ending_a_role(admin, church):  # noqa: F811
    names = [r["name"] for r in admin("GET", "/admin/serving/options")]
    assert names == ["Pastor", "Trustee", "Youth Worker"]  # Not the two app roles.

    found = give(admin, "Joseph Fernandes")
    assert [(r["name"], r["role"], r["start"], r["end"]) for r in found["now"]] == [
        ("Joseph Fernandes", "Trustee", "2023-01-01", None)]
    joseph = {**person(admin, "Joseph Fernandes"), "role_id": 5, "start": str(TODAY)}
    assert "already has" in admin("POST", "/admin/serving", joseph, 409)
    assert "from the list" in admin("POST", "/admin/serving", {**joseph, "role_id": 26}, 409)

    path = f"/admin/serving/{found['now'][0]['id']}"
    still = admin("PUT", path, {"start": "2023-01-01", "end": str(TODAY)})
    assert len(still["now"]) == 1  # Today is the last day.
    ended = admin("PUT", path, {"start": "2023-01-01", "end": ago(1)})
    assert (len(ended["now"]), len(ended["past"])) == (0, 1)
    assert len(admin("POST", "/admin/serving", joseph)["now"]) == 1
    assert admin("DELETE", path)["past"] == []
    # A role in the church gives no access to the app.
    church.joseph("GET", "/admin/members", expect=403)


# --- Safeguarding checks ---
def test_the_status_of_a_check_follows_its_dates(admin, db):  # noqa: F811
    role = give(admin, "Joseph Fernandes")["now"][0]["id"]
    new = {"role_assignment_id": role, "type_id": 1, "level_id": 3}
    check = admin("POST", "/admin/checks", new)[0]
    assert (check["status"], check["needs_action"], check["role"]) == ("Pending", True, "Trustee")

    path = f"/admin/checks/{check['id']}"
    dates = {"type_id": 1, "level_id": 3, "issued": ago(400), "authority": "DBS"}
    assert admin("PUT", path, {**dates, "expires": str(TODAY)})[0]["status"] == "Active"
    assert admin("PUT", path, dates)[0]["status"] == "Active"
    assert admin("PUT", path, {**dates, "expires": ago(1)})[0]["status"] == "Expired"
    # Nobody updates the stored status when a date passes, so the date decides.
    db.execute(text("UPDATE individual_compliance SET statusid = 1"))
    db.commit()
    assert admin("GET", "/admin/checks")[0]["status"] == "Expired"
    todo, = admin("GET", "/admin/home")["checks"]
    assert todo["status"] == "Expired" and set(todo) == {"id", "name", "type", "status"}
    db.execute(text("UPDATE individual_compliance SET statusid = 4, expirydate = NULL"))
    db.commit()
    assert admin("GET", "/admin/checks")[0]["status"] == "Suspended"

    assert "Enter a last day" in admin("DELETE", f"/admin/serving/{role}", expect=409)
    admin("PUT", f"/admin/serving/{role}", {"start": "2023-01-01", "end": ago(1)})
    ended = admin("GET", "/admin/checks")[0]
    assert (ended["role_ended"], ended["needs_action"]) == (True, False)
    assert admin("DELETE", path) == []
    for wrong in ({"issued": str(TODAY + timedelta(days=1))}, {"issued": None, "expires": ago(1)},
                  {"expires": ago(500)}):
        response = admin.client.post(
            "/admin/checks", json={**new, **dates, **wrong}, headers=admin.headers)
        assert response.status_code == 422


def test_roles_and_checks_belong_to_one_church(admin, other):
    joseph = person(admin, "Joseph Fernandes")
    role = give(admin, "Joseph Fernandes")["now"][0]["id"]
    body = {"type_id": 1, "level_id": 3}
    check = admin("POST", "/admin/checks", {**body, "role_assignment_id": role})[0]["id"]

    assert other("GET", "/admin/serving") == {"now": [], "past": []}
    assert other("GET", "/admin/checks") == []
    assert other("GET", "/admin/checks/options")["roles"] == []
    other("POST", "/admin/serving", {**joseph, "role_id": 5, "start": str(TODAY)}, 409)
    other("PUT", f"/admin/serving/{role}", {"start": str(TODAY)}, 404)
    other("DELETE", f"/admin/serving/{role}", expect=404)
    other("POST", "/admin/checks", {**body, "role_assignment_id": role}, 404)
    other("PUT", f"/admin/checks/{check}", body, 404)
    other("DELETE", f"/admin/checks/{check}", expect=404)


def test_nothing_waits_in_a_new_church(admin):
    assert admin("GET", "/admin/home") == {
        "answers": [], "to_fill": [], "requests": [], "checks": [], "duplicates": 0, "signups": 0}
