"""The family directory, tested on the tables in schema.sql."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db.session import SessionLocal, engine
from app.main import app
from tests.test_auth_security import TENANT_ID, add_second_church, add_user, login

SCHEMA = (Path(__file__).parents[1] / "schema.sql").read_text(encoding="utf-8")
# Settings and commands that belong to pg_dump and psql, not to the tables.
SCHEMA = re.sub(r"(?m)^(SET |SELECT pg_catalog|CREATE SCHEMA|COMMENT ON SCHEMA|\\).*$", "", SCHEMA)
LOOKUPS = """
INSERT INTO ref_status VALUES (1, 'Active');
INSERT INTO ref_role VALUES (1, 'Pastor'), (26, 'Platform Admin'), (27, 'Member');
INSERT INTO ref_partytype VALUES (1, 'Church'), (14, 'Individual');
INSERT INTO ref_relationshiptype VALUES (3, 'Branch Of'), (19, 'Wife Of'), (20, 'Child Of');
INSERT INTO partycontacttype VALUES (1, 'Email'), (3, 'Mobile');
INSERT INTO country_lookup VALUES ('UK', 'United Kingdom');
INSERT INTO state_lookup VALUES ('LND', 'London', 'UK');
INSERT INTO city_lookup VALUES ('LON', 'UK', 'LND', 'London');
"""
ADDRESS = {"line": "12 Example Street", "city": "LON|UK|LND", "postcode": "ab1 2cd"}
SHOWN = "12 Example Street, London AB1 2CD"
AGREED = {"is_listed": True, "how_agreed": "In person", "agreed_date": "2026-12-20"}
ANITA = {
    "relationship": "wife", "first_name": "Anita", "last_name": "Fernandes",
    "mobile": "07700 900187", "email": "anita@example.com", "address": ADDRESS,
    "show_mobile": True, "show_address": True, **AGREED,
}
MARIA = {
    "relationship": "child", "first_name": "Maria", "last_name": "Fernandes",
    "is_under_18": True, "mobile": "07700 900111", "show_mobile": True, **AGREED,
}


@pytest.fixture
def db():
    with engine.begin() as conn:
        conn.exec_driver_sql(SCHEMA)
        conn.execute(text(LOOKUPS))
        conn.execute(
            text("INSERT INTO tenant (tenantid, tenantname, slug) VALUES (:id, 'Grace', 'grace')"),
            {"id": TENANT_ID},
        )
    try:
        with SessionLocal() as session:
            yield session
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))


class Person:
    """Someone signed in to the app."""

    def __init__(self, client, db, username, first, last, role_id=27):
        self.client = client
        self.id = add_user(db, username, role_id=role_id)
        db.execute(
            text("UPDATE userapp SET firstname = :f, lastname = :l WHERE userid = :id"),
            {"f": first, "l": last, "id": self.id},
        )
        db.commit()
        self.sign_in(username)

    def sign_in(self, username):
        token = login(self.client, username).json()["token"]
        self.headers = {"Authorization": f"Bearer {token}"}

    def __call__(self, method, path, body=None, expect=None):
        response = self.client.request(method, path, json=body, headers=self.headers)
        if expect:
            assert response.status_code == expect, response.text
            return response.json()["detail"]
        assert response.is_success, response.text
        return response.json()

    def list_me(self, **changes):
        body = {"is_listed": True, "is_adult": True, "children": [], **changes}
        return self("PUT", "/directory/me", body)

    def names(self):
        return [p["name"] for p in self("GET", "/directory")]


@pytest.fixture
def church(db):
    client = TestClient(app)

    class Church:
        admin = Person(client, db, "admin@x.org", "Ada", "Min", role_id=26)
        joseph = Person(client, db, "joseph@x.org", "Joseph", "Fernandes")
        grace = Person(client, db, "grace@x.org", "Grace", "Okafor")

        def add(self, who, body, expect=None):
            return self.admin("POST", f"/admin/members/{who.id}/family", body, expect)

        def family(self, who):
            return {
                m["first_name"]: m
                for m in self.admin("GET", f"/admin/members/{who.id}/family")["members"]
            }

        def page(self, name="Joseph Fernandes"):
            found = [p for p in self.grace("GET", "/directory") if p["name"] == name]
            return self.grace("GET", f"/directory/{found[0]['party_id']}")

    return Church()


def test_finding_a_wife_without_a_login_through_her_husband(church):
    church.add(church.joseph, ANITA)
    church.add(church.joseph, MARIA)
    assert church.grace.names() == ["Anita Fernandes"]  # Joseph has not agreed yet

    church.joseph.list_me(mobile="07700 900142", show_mobile=True, email="joseph@x.org",
                          show_address=True)
    listed = church.grace("GET", "/directory")
    assert [(p["name"], p["family"]) for p in listed] == [
        ("Anita Fernandes", ["Joseph", "Maria"]), ("Joseph Fernandes", ["Anita", "Maria"]),
    ]
    page = church.page()
    joseph, anita = page["adults"]
    assert (joseph["relationship"], joseph["mobile"], joseph["email"]) == (
        "Husband", "07700 900142", None)
    assert (anita["relationship"], anita["mobile"], anita["email"]) == ("Wife", "07700 900187", None)
    assert page["addresses"] == [SHOWN]
    assert page["children"] == ["Maria"]


def test_nobody_is_listed_without_agreeing(church):
    church.add(church.joseph, {**ANITA, "is_listed": False})
    assert church.grace.names() == []
    assert "how and when" in church.add(church.joseph, {**MARIA, "how_agreed": " "}, 409)
    assert "how and when" in church.add(church.joseph, {**MARIA, "agreed_date": None}, 409)
    tomorrow = str(date.today() + timedelta(days=1))
    assert "future" in church.add(church.joseph, {**MARIA, "agreed_date": tomorrow}, 409)
    assert "18 or over" in church.joseph(
        "PUT", "/directory/me", {"is_listed": True}, expect=409)
    assert church.grace.names() == []
    # Refused changes leave nothing behind.
    assert list(church.family(church.joseph)) == ["Anita"]


def test_address_needs_both_husband_and_wife(church):
    church.joseph.list_me(address=ADDRESS, show_address=True)
    assert church.page()["addresses"] == [SHOWN]
    church.add(church.joseph, {**ANITA, "show_address": False})
    assert church.page()["addresses"] == []
    assert church.page("Anita Fernandes")["addresses"] == []


def test_an_unlisted_wife_is_not_revealed(church):
    church.joseph.list_me(address=ADDRESS, show_address=True)
    church.add(church.joseph, {**ANITA, "is_listed": False})
    page = church.page()
    assert [(a["name"], a["relationship"]) for a in page["adults"]] == [("Joseph Fernandes", None)]
    assert page["addresses"] == []
    anita = church.family(church.joseph)["Anita"]["party_id"]
    church.grace("GET", f"/directory/{anita}", expect=404)


def test_only_a_childs_first_name_is_kept_and_shown(church, db):
    church.joseph.list_me()
    church.add(church.joseph, MARIA)
    maria = church.family(church.joseph)["Maria"]
    assert (maria["first_name"], maria["last_name"], maria["mobile"]) == ("Maria", "Fernandes", None)
    assert db.execute(text("SELECT count(*) FROM partymode_of_contact WHERE partyid = :id"),
                      {"id": maria["party_id"]}).scalar() == 0
    assert church.grace.names() == ["Joseph Fernandes"]
    church.grace("GET", f"/directory/{maria['party_id']}", expect=404)
    assert "Maria Fernandes" not in str(church.page())


def test_either_parent_chooses_for_the_children(church):
    church.add(church.joseph, {**MARIA, "is_listed": False})
    # Grace is added after the child, and has her own login.
    church.add(church.joseph, {"relationship": "wife", "user_id": church.grace.id})
    child = church.grace("GET", "/directory/me")["children"][0]
    assert (child["name"], child["is_listed"]) == ("Maria", False)
    church.grace.list_me(children=[{"party_id": child["party_id"], "is_listed": True}])
    assert church.page("Grace Okafor")["children"] == ["Maria"]
    church.joseph.list_me(children=[{"party_id": child["party_id"], "is_listed": False}])
    assert church.page()["children"] == []


def test_nobody_chooses_for_another_family(church):
    church.add(church.joseph, MARIA)
    maria = church.family(church.joseph)["Maria"]["party_id"]
    body = {"is_adult": True, "children": [{"party_id": maria, "is_listed": False}]}
    church.grace("PUT", "/directory/me", body, expect=404)


def test_admin_cannot_choose_for_someone_with_a_login(church):
    church.grace.list_me(mobile="07700 900163", show_mobile=False)
    family = church.add(church.joseph, {"relationship": "wife", "user_id": church.grace.id})
    grace = family["members"][0]
    assert grace["is_listed"] and grace["mobile"] is None and "07700 900163" not in str(family)
    details = {k: v for k, v in ANITA.items() if k != "relationship"}
    path = f"/admin/family/{grace['party_id']}"
    assert "app login" in church.admin("PUT", path, details, expect=409)
    church.admin("POST", f"{path}/hide")
    assert "Grace Okafor" not in church.grace.names()


def test_a_child_with_a_login_cannot_list_themselves(church):
    church.grace.list_me()
    church.add(church.joseph, {"relationship": "child", "user_id": church.grace.id,
                               "is_under_18": True})
    assert church.grace.names() == []
    assert "under 18" in church.grace("PUT", "/directory/me", {"is_adult": True}, expect=409)
    church.add(church.grace, ANITA, expect=409)


def test_families_stay_simple(church):
    church.add(church.joseph, ANITA)
    church.add(church.joseph, {**ANITA, "first_name": "Eve"}, 409)
    church.add(church.joseph, {"relationship": "child", "user_id": church.joseph.id}, 409)
    church.add(church.grace, {"relationship": "husband", "user_id": church.joseph.id}, 409)
    church.add(church.joseph, {"relationship": "child", "user_id": church.grace.id})
    church.add(church.grace, {"relationship": "child", "user_id": church.joseph.id}, 409)
    church.add(church.admin, {"relationship": "child", "user_id": church.grace.id}, 409)


def test_changing_and_removing_someone_without_a_login(church, db):
    church.joseph.list_me()
    church.add(church.joseph, ANITA)
    church.add(church.joseph, MARIA)
    anita = church.family(church.joseph)["Anita"]
    changed = {**ANITA, "last_name": "Dias", "mobile": None, "show_mobile": False}
    church.admin("PUT", f"/admin/family/{anita['party_id']}", changed)
    page = church.page("Anita Dias")
    assert page["adults"][0]["mobile"] is None

    # Anita agreed for Maria, so Maria is hidden once Anita's record is gone.
    db.execute(text("UPDATE party_directorychoice SET agreedby_partyid = :a WHERE directoryname = 'Maria'"),
               {"a": anita["party_id"]})
    db.commit()
    path = f"/admin/members/{church.joseph.id}/family/{anita['party_id']}"
    church.admin("DELETE", path)
    church.admin("DELETE", path, expect=404)
    page = church.page()
    assert (len(page["adults"]), page["children"]) == (1, [])
    assert list(church.family(church.joseph)) == ["Maria"]
    for table in ("party", "address", "partymode_of_contact", "party_directorychoice"):
        assert db.execute(text(f"SELECT count(*) FROM {table} WHERE partyid = :id"),
                          {"id": anita["party_id"]}).scalar() == 0


def test_removing_a_husband_or_wife_with_a_login_keeps_their_listing(church):
    church.grace.list_me()
    church.add(church.joseph, MARIA)
    church.add(church.joseph, {"relationship": "wife", "user_id": church.grace.id})
    grace = church.admin("GET", f"/admin/members/{church.joseph.id}/family")["members"][0]
    church.admin("DELETE", f"/admin/members/{church.joseph.id}/family/{grace['party_id']}")
    assert church.grace.names() == ["Grace Okafor"]
    assert church.grace("GET", "/directory/me")["children"] == []
    assert list(church.family(church.joseph)) == ["Maria"]


def test_shown_details_must_be_entered(church):
    assert "mobile number" in church.joseph(
        "PUT", "/directory/me", {"is_listed": True, "is_adult": True, "show_mobile": True}, 409)
    bad_city = {"is_adult": True, "address": {**ADDRESS, "city": "X|Y|Z"}}
    assert "from the list" in church.joseph("PUT", "/directory/me", bad_city, 409)
    for wrong in ({"mobile": "call me"}, {"email": "nope"}, {"address": {**ADDRESS, "postcode": "?"}}):
        response = church.joseph.client.put(
            "/directory/me", json=wrong, headers=church.joseph.headers)
        assert response.status_code == 422


def test_saving_again_keeps_unchanged_details(church, db):
    rows = text("SELECT contactid, 0 FROM partymode_of_contact UNION ALL SELECT 0, addressid FROM address")
    details = {"mobile": "07700 900142", "email": "joseph@x.org", "address": ADDRESS}
    church.joseph.list_me(**details)
    before = db.execute(rows).all()
    db.commit()
    church.joseph.list_me(**details)
    assert len(before) == 3 and db.execute(rows).all() == before
    db.commit()
    saved = church.joseph.list_me(mobile="07700 900143")
    assert (saved["mobile"], saved["address"]) == ("07700 900143", None)


def test_deactivated_members_disappear(church, db):
    church.joseph.list_me()
    assert church.grace.names() == ["Joseph Fernandes"]
    db.execute(text("UPDATE userapp SET status = 'inactive' WHERE username = 'joseph@x.org'"))
    db.commit()
    assert church.grace.names() == []


def test_each_church_sees_only_its_own_people(church, db):
    church.joseph.list_me()
    church.add(church.joseph, ANITA)
    joseph = church.grace("GET", "/directory")[1]["party_id"]
    anita = church.family(church.joseph)["Anita"]["party_id"]
    add_second_church(db)
    other = Person.__new__(Person)
    other.client = church.joseph.client
    other.sign_in("admin2@x.org")
    assert other.names() == []
    other("GET", f"/directory/{joseph}", expect=404)
    other("GET", f"/admin/members/{church.joseph.id}/family", expect=404)
    other("POST", f"/admin/members/{church.joseph.id}/family", ANITA, expect=404)
    other("POST", f"/admin/family/{anita}/hide", expect=404)
    details = {k: v for k, v in ANITA.items() if k != "relationship"}
    other("PUT", f"/admin/family/{anita}", details, expect=404)
    assert "admin2" not in str(church.admin("GET", f"/admin/members/{church.joseph.id}/family"))


def test_who_gets_in(church, db):
    client = church.joseph.client
    for path in ("/directory", "/directory/me", "/directory/1"):
        assert client.get(path).status_code in (401, 403)
    church.joseph("GET", f"/admin/members/{church.grace.id}/family", expect=403)
    church.joseph("POST", f"/admin/members/{church.joseph.id}/family", ANITA, expect=403)
    church.joseph("POST", "/admin/family/1/hide", expect=403)
    add_user(db, "nochurch@x.org")
    church.joseph.sign_in("nochurch@x.org")
    church.joseph("GET", "/directory", expect=403)


def test_audit_fields_say_who_added_and_changed_what(church, db):
    def stamps(table, party_id, changed="lastupdateddate"):
        rows = db.execute(
            text(f"SELECT createddate, createdby::text AS by, {changed} AS changed, "
                 f"lastupdatedby::text AS changed_by FROM {table} WHERE partyid = :id"),
            {"id": party_id},
        ).all()
        db.commit()
        assert rows and all(row.createddate for row in rows)
        return rows

    admin, joseph = church.admin.id, church.joseph.id
    church.add(church.joseph, ANITA)
    anita = church.family(church.joseph)["Anita"]["party_id"]
    tables = ("party", "address", "partymode_of_contact")
    before = {table: stamps(table, anita) for table in tables}
    assert {(r.by, r.changed, r.changed_by) for rows in before.values() for r in rows} == {
        (admin, None, None)}
    assert stamps("party_directorychoice", anita, "updateddate")[0].by == admin
    for table in ("partyrelationship", "userpartymapping", "pincode_lookup"):
        assert db.execute(text(f"SELECT DISTINCT createdby::text FROM {table}")).scalars().all() == [admin]
    db.commit()

    # A change keeps who added the record, and when.
    changed = {**ANITA, "mobile": "07700 900188", "email": "new@example.com",
               "address": {**ADDRESS, "line": "14 Example Street"}}
    church.admin("PUT", f"/admin/family/{anita}", changed)
    for table in tables:
        after = stamps(table, anita)
        assert [r.createddate for r in after] == [r.createddate for r in before[table]]
        assert all(r.changed and (r.by, r.changed_by) == (admin, admin) for r in after)
    assert church.family(church.joseph)["Anita"]["address"]["line"] == "14 Example Street"

    # The admin created Joseph's record above, and Joseph fills it in.
    church.joseph.list_me(mobile="07700 900142")
    me = db.execute(text("SELECT partyid FROM userpartymapping")).scalar_one()
    assert [(r.by, r.changed_by) for r in stamps("party", me)] == [(admin, joseph)]
    assert [(r.by, r.changed_by) for r in stamps("partymode_of_contact", me)] == [(joseph, None)]
    church.admin("POST", f"/admin/family/{me}/hide")
    row = stamps("party_directorychoice", me, "updateddate")[0]
    assert (row.by, row.changed_by) == (joseph, admin)
