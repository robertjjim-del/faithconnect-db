"""The family directory, tested on the tables in schema.sql."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from tests.test_auth_security import (  # noqa: F401
    TENANT_ID,
    add_second_church,
    add_user,
    db,
    login,
)

ADDRESS = {"line": "12 Example Street", "town": "London", "country": "UK", "postcode": "ab1 2cd"}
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

        def ask(self, who, body, expect=None):
            return who("POST", "/directory/my-family", body, expect)

        def requests(self):
            found = self.admin("GET", "/admin/family-requests")["requests"]
            return {r["first_name"]: r for r in found}

        def approve(self, name, login=None, expect=None):
            request = self.requests()[name]
            return self.admin(
                "POST", f"/admin/family-requests/{request['party_id']}/approve",
                {"changed_at": request["changed_at"], "user_id": login and login.id}, expect)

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
    bad_country = {"is_adult": True, "address": {**ADDRESS, "country": "ZZ"}}
    assert "from the list" in church.joseph("PUT", "/directory/me", bad_country, 409)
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


# --- Members add their own family, and an admin approves ---
def test_nobody_added_by_a_member_is_shown_before_an_admin_approves(church, db):
    church.joseph.list_me(address=ADDRESS, show_address=True)
    church.ask(church.joseph, {**ANITA, "show_address": False})
    young = {k: v for k, v in MARIA.items() if k not in ("how_agreed", "agreed_date")}
    mine = church.ask(church.joseph, young)["members"]
    assert [(m["name"], m["relationship"], m["is_waiting"]) for m in mine] == [
        ("Anita Fernandes", "wife", True), ("Maria Fernandes", "child", True)]
    for who in (church.joseph, church.grace):
        assert who("GET", "/directory") == [
            {"party_id": who("GET", "/directory")[0]["party_id"], "name": "Joseph Fernandes", "family": []}]
    page = church.page()
    assert (len(page["adults"]), page["children"], page["addresses"]) == (1, [], [SHOWN])
    church.grace("GET", f"/directory/{mine[0]['party_id']}", expect=404)
    assert church.joseph("GET", "/directory/me")["children"] == []

    anita, maria = church.requests().values()
    assert (anita["family_of"], anita["requested_by"], anita["relationship"], anita["mobile"],
            anita["how_agreed"], anita["agreed_date"]) == (
        "Joseph Fernandes", "Joseph Fernandes", "wife", "07700 900187", "In person", "2026-12-20")
    assert (maria["how_agreed"], maria["agreed_date"]) == ("In the app", str(date.today()))
    church.approve("Maria")
    assert church.page()["children"] == ["Maria"]
    church.approve("Anita")
    page = church.page()
    assert [a["name"] for a in page["adults"]] == ["Joseph Fernandes", "Anita Fernandes"]
    assert page["addresses"] == []  # Anita did not agree to that.
    assert church.requests() == {}
    db.commit()
    assert db.execute(text("SELECT createdby::text, lastupdatedby::text FROM party WHERE partyname = "
                           "'Anita Fernandes'")).one() == (church.joseph.id, church.admin.id)


def test_an_admin_approves_only_what_they_looked_at(church):
    church.ask(church.joseph, ANITA)
    seen = church.requests()["Anita"]
    path = f"/directory/my-family/{seen['party_id']}"
    changed = {**ANITA, "mobile": "07700 900188"}
    assert church.joseph("PUT", path, changed)["members"][0]["mobile"] == "07700 900188"
    # The admin had the old details on the screen.
    approve = f"/admin/family-requests/{seen['party_id']}/approve"
    assert "changed" in church.admin("POST", approve, {"changed_at": seen["changed_at"]}, expect=409)
    church.grace("PUT", path, changed, expect=404)
    church.grace("DELETE", path, expect=404)

    church.approve("Anita")
    assert "no longer waiting" in church.admin(
        "POST", f"/admin/family-requests/{seen['party_id']}/decline", expect=409)


def test_a_cancelled_or_declined_request_leaves_nothing_behind(church, db):
    church.ask(church.joseph, MARIA)
    church.approve("Maria")
    for by_admin in (True, False):
        church.ask(church.joseph, ANITA)
        anita = church.requests()["Anita"]["party_id"]
        if by_admin:
            church.admin("POST", f"/admin/family-requests/{anita}/decline")
        else:
            church.joseph("DELETE", f"/directory/my-family/{anita}")
        for table in ("party", "address", "partymode_of_contact", "party_directorychoice"):
            assert db.execute(text(f"SELECT count(*) FROM {table} WHERE partyid = :id"),
                              {"id": anita}).scalar() == 0
        assert db.execute(text("SELECT count(*) FROM partyrelationship")).scalar() == 1
        db.commit()
    assert [m["name"] for m in church.joseph("GET", "/directory/my-family")["members"]] == [
        "Maria Fernandes"]


def test_approving_someone_who_has_a_login(church):
    church.joseph.list_me()
    church.grace.list_me(mobile="07700 900163")
    church.ask(church.joseph, MARIA)
    church.ask(church.joseph, {**ANITA, "first_name": "Grace", "last_name": "Okafor",
                              "email": "Grace@x.org"})
    assert church.requests()["Grace"]["suggested_user_id"] == church.grace.id
    # Refused, and the request is still there.
    church.approve("Grace", login=church.joseph, expect=409)
    church.approve("Grace", login=church.grace)
    page = church.page()
    # Her own choices count, not what Joseph entered.
    assert [(a["name"], a["mobile"]) for a in page["adults"]] == [
        ("Joseph Fernandes", None), ("Grace Okafor", None)]
    assert church.grace.names().count("Grace Okafor") == 1
    church.approve("Maria")
    assert [c["name"] for c in church.grace("GET", "/directory/me")["children"]] == ["Maria"]
    # Now the family is hers as well.
    assert [m["name"] for m in church.grace("GET", "/directory/my-family")["members"]] == [
        "Joseph Fernandes", "Maria Fernandes"]


def test_what_a_member_may_ask_for(church, db):
    # Agreement is needed, and an existing login cannot be claimed.
    assert "how and when" in church.ask(church.joseph, {**ANITA, "how_agreed": ""}, 409)
    response = church.joseph.client.post(
        "/directory/my-family", headers=church.joseph.headers,
        json={"relationship": "wife", "user_id": church.grace.id})
    assert response.status_code == 422
    church.ask(church.joseph, ANITA)
    church.ask(church.joseph, {**ANITA, "first_name": "Eve"}, 409)
    for method, path in (("GET", ""), ("POST", "/1/approve"), ("POST", "/1/decline")):
        body = {"changed_at": "2026-12-24T00:00:00Z"} if "approve" in path else None
        church.joseph(method, f"/admin/family-requests{path}", body, expect=403)
    church.add(church.joseph, {"relationship": "child", "user_id": church.grace.id,
                               "is_under_18": True})
    assert "under 18" in church.ask(church.grace, MARIA, 409)

    request = church.requests()["Anita"]
    add_second_church(db)
    other = Person.__new__(Person)
    other.client = church.joseph.client
    other.sign_in("admin2@x.org")
    assert other("GET", "/admin/family-requests")["requests"] == []
    path = f"/admin/family-requests/{request['party_id']}"
    other("POST", f"{path}/approve", {"changed_at": request["changed_at"]}, expect=404)
    other("POST", f"{path}/decline", expect=404)


# --- Members change and remove people who were approved ---
def approved_family(church):
    church.joseph.list_me(address=ADDRESS, show_address=True)
    church.add(church.joseph, ANITA)
    church.add(church.joseph, MARIA)
    family = church.joseph("GET", "/directory/my-family")["members"]
    return {m["first_name"]: f"/directory/my-family/{m['party_id']}" for m in family}


def test_a_change_waits_for_an_admin(church, db):
    path = approved_family(church)["Anita"]
    changed = {**ANITA, "last_name": "Dias", "mobile": "07700 900188", "email": "new@example.com",
               "show_email": True, "show_address": False}
    mine = church.joseph("PUT", path, changed)["members"][0]
    assert (mine["name"], mine["last_name"], mine["mobile"], mine["request"]) == (
        "Anita Fernandes", "Dias", "07700 900188", "change")
    # Nothing new is shown. The address she took off is hidden already.
    page = church.page()
    assert [(a["name"], a["mobile"], a["email"]) for a in page["adults"]][1] == (
        "Anita Fernandes", "07700 900187", None)
    assert page["addresses"] == []

    request = church.requests()["Anita"]
    assert (request["kind"], request["mobile"], request["new"]["mobile"], request["requested_by"],
            request["new"]["address"]["town"]) == (
        "change", "07700 900187", "07700 900188", "Joseph Fernandes", "London")
    # A second change replaces the first, and the admin has to look again.
    church.joseph("PUT", path, {**changed, "mobile": "07700 900189"})
    approve = f"/admin/family-requests/{request['party_id']}/approve"
    church.admin("POST", approve, {"changed_at": request["changed_at"]}, expect=409)
    church.approve("Anita")
    assert church.requests() == {}
    anita = church.page()["adults"][1]
    assert (anita["name"], anita["mobile"], anita["email"]) == (
        "Anita Dias", "07700 900189", "new@example.com")
    assert church.joseph("GET", "/directory/my-family")["members"][0]["request"] is None


def test_a_removal_hides_at_once_and_deletes_after_approval(church, db):
    paths = approved_family(church)
    for path in paths.values():
        church.joseph("DELETE", path)
    assert church.grace.names() == ["Joseph Fernandes"]
    assert church.page()["children"] == []
    requests = church.requests()
    assert [r["kind"] for r in requests.values()] == ["remove", "remove"]

    # Kept after all, by the member and by the admin.
    church.joseph("DELETE", f"{paths['Maria']}/change")
    assert "no longer waiting" in church.joseph("DELETE", f"{paths['Maria']}/change", expect=409)
    assert church.page()["children"] == ["Maria"]
    church.admin("POST", f"/admin/family-requests/{requests['Anita']['party_id']}/decline")
    assert church.grace.names() == ["Anita Fernandes", "Joseph Fernandes"]

    church.joseph("DELETE", paths["Anita"])
    church.approve("Anita")
    assert church.grace.names() == ["Joseph Fernandes"]
    for table in ("party", "address", "partymode_of_contact", "party_directorychoice",
                  "party_changerequest"):
        assert db.execute(text(f"SELECT count(*) FROM {table} WHERE partyid = :id"),
                          {"id": requests["Anita"]["party_id"]}).scalar() == 0
    db.commit()
    assert [m["name"] for m in church.joseph("GET", "/directory/my-family")["members"]] == [
        "Maria Fernandes"]


def test_removing_someone_who_has_a_login(church):
    church.grace.list_me()
    church.add(church.joseph, {"relationship": "wife", "user_id": church.grace.id})
    grace = church.joseph("GET", "/directory/my-family")["members"][0]
    assert (grace["has_login"], "mobile" in grace) == (True, False)
    path = f"/directory/my-family/{grace['party_id']}"
    assert "app login" in church.joseph("PUT", path, ANITA, expect=409)
    church.joseph("DELETE", path)
    # A husband cannot hide his wife's own listing.
    assert church.grace.names() == ["Grace Okafor"]
    church.approve("Grace")
    assert church.joseph("GET", "/directory/my-family")["members"] == []
    assert church.grace.names() == ["Grace Okafor"]


def test_who_may_change_a_family(church, db):
    path = approved_family(church)["Anita"]
    church.grace("PUT", path, ANITA, expect=404)
    church.grace("DELETE", path, expect=404)
    church.grace("DELETE", f"{path}/change", expect=404)
    # A mistake is shown to the member, and nothing is sent.
    assert "how and when" in church.joseph("PUT", path, {**ANITA, "how_agreed": ""}, expect=409)
    bad_country = {**ANITA, "address": {**ADDRESS, "country": "ZZ"}}
    assert "from the list" in church.joseph("PUT", path, bad_country, expect=409)
    assert church.requests() == {}
    # An admin does not need a request, and removing someone closes an open one.
    church.joseph("PUT", path, ANITA)
    church.admin("DELETE", f"/admin/members/{church.joseph.id}/family/{path.split('/')[-1]}")
    assert church.requests() == {}


def test_an_admin_finds_the_family_of_someone_without_a_login(church, db):
    paths = approved_family(church)
    for path in paths.values():
        found = church.admin("GET", f"/admin/family/{path.split('/')[-1]}/login")
        assert found == {"user_id": church.joseph.id}
    church.joseph("GET", f"/admin/family/{path.split('/')[-1]}/login", expect=403)
    # Anita gets a login later, which is a second record without a family.
    client = church.joseph.client
    anita = Person(client, db, "anita@x.org", "Anita", "Fernandes")
    family = church.admin("GET", f"/admin/members/{anita.id}/family")
    assert family["members"] == []
    [pair] = family["duplicates"]
    assert (pair["a"]["username"], pair["strength"]) == ("anita@x.org", "possible")
    assert (pair["b"]["name"], pair["b"]["relationship"], pair["b"]["family_of"]) == (
        "Anita Fernandes", "wife", "Joseph Fernandes")
    # It is shown from her husband's side as well.
    [pair] = church.admin("GET", f"/admin/members/{church.joseph.id}/family")["duplicates"]
    assert (pair["a"]["family_of"], pair["b"]["username"]) == ("Joseph Fernandes", "anita@x.org")
    add_second_church(db)
    other = Person.__new__(Person)
    other.client = client
    other.sign_in("admin2@x.org")
    other("GET", f"/admin/family/{path.split('/')[-1]}/login", expect=404)
    other("POST", f"/admin/family-requests/{path.split('/')[-1]}/decline", expect=404)


THOMAS = {
    "relationship": "father", "first_name": "Thomas", "last_name": "Fernandes",
    "mobile": "07700 900133", "show_mobile": True, **AGREED,
}


def test_a_member_adds_a_father_and_other_relatives(church, db):
    aunt = {**THOMAS, "relationship": "other", "relationship_name": "Aunt", "first_name": "Rosa",
            "mobile": "07700 900134"}
    church.ask(church.joseph, THOMAS)
    church.ask(church.joseph, aunt)
    request = church.requests()["Rosa"]
    assert (request["relationship"], request["relationship_name"], request["family_of"]) == (
        "other", "Aunt", "Joseph Fernandes")
    assert church.grace.names() == []
    church.approve("Thomas")
    church.approve("Rosa")
    church.joseph.list_me()
    members = church.joseph("GET", "/directory/my-family")["members"]
    assert [(m["relationship"], m["relationship_name"], m["is_waiting"]) for m in members] == [
        ("father", None, False), ("other", "Aunt", False)]
    # They are listed as themselves, and not on the page of Joseph's family.
    assert sorted(church.grace.names()) == [
        "Joseph Fernandes", "Rosa Fernandes", "Thomas Fernandes"]
    page = church.page()
    assert ([a["name"] for a in page["adults"]], page["children"]) == (["Joseph Fernandes"], [])
    # An admin finds the family through the member who added them.
    found = church.admin("GET", f"/admin/family/{church.family(church.joseph)['Rosa']['party_id']}/login")
    assert found["user_id"] == church.joseph.id


def test_what_relatives_may_be_added(church):
    assert "under 18" in church.ask(church.joseph, {**THOMAS, "is_under_18": True}, 409)
    assert "how they are related" in church.ask(
        church.joseph, {**THOMAS, "relationship": "other", "relationship_name": " "}, 409)
    church.ask(church.joseph, THOMAS)
    assert "already a father" in church.ask(church.joseph, THOMAS, 409)
    for name in ("Paul", "Peter"):
        church.ask(church.joseph, {**THOMAS, "relationship": "brother", "first_name": name})
    # A father does not stand in the way of a wife, or become a parent of the children.
    church.add(church.joseph, ANITA)
    church.add(church.joseph, MARIA)
    assert list(church.family(church.joseph)) == ["Anita", "Maria", "Thomas", "Paul", "Peter"]


def test_a_relative_with_a_login(church):
    sister = {"relationship": "sister", "user_id": church.grace.id}
    church.add(church.joseph, sister)
    assert "already in this family" in church.add(church.joseph, sister, 409)
    assert "already in this family" in church.add(
        church.joseph, {**sister, "relationship": "wife"}, 409)
    assert "adult" in church.add(
        church.admin, {"relationship": "child", "user_id": church.grace.id, "is_under_18": True}, 409)
    # It goes one way: Grace has not added Joseph.
    assert church.grace("GET", "/directory/my-family")["members"] == []

    church.ask(church.joseph, THOMAS)
    church.approve("Thomas", login=church.admin)
    linked = church.family(church.joseph)["Ada"]
    assert (linked["relationship"], linked["user_id"]) == ("father", church.admin.id)


def test_a_child_is_never_added_as_a_relative(church):
    church.add(church.joseph, {"relationship": "child", "user_id": church.grace.id, "is_under_18": True})
    assert "under 18" in church.add(
        church.admin, {"relationship": "sister", "user_id": church.grace.id}, 409)


def merge(church, first, second, expect=None):
    pair = {"a": {"party_id": first}, "b": {"party_id": second}}
    version = church.admin("POST", "/admin/duplicates/compare", pair)["version"]
    return church.admin("POST", "/admin/duplicates/merge", {**pair, "version": version}, expect)


def test_a_mother_of_two_members(church, db):
    """Two records of her are merged, and she stays while one of them has her."""
    mother = {**THOMAS, "relationship": "mother", "first_name": "Rosa"}
    church.add(church.joseph, mother)
    church.add(church.grace, mother)
    first, second = (church.family(who)["Rosa"]["party_id"] for who in (church.joseph, church.grace))
    merge(church, first, second)
    assert church.family(church.grace)["Rosa"]["party_id"] == first
    church.admin("DELETE", f"/admin/members/{church.joseph.id}/family/{first}")
    assert church.family(church.joseph) == {}
    assert list(church.family(church.grace)) == ["Rosa"]
    church.admin("DELETE", f"/admin/members/{church.grace.id}/family/{first}")
    assert db.execute(text("SELECT count(*) FROM party WHERE partyname LIKE 'Rosa%'")).scalar() == 0


def test_a_merge_keeps_a_family_possible(church):
    church.joseph.list_me()
    church.add(church.joseph, {**THOMAS, "is_listed": False})
    church.add(church.joseph, {**THOMAS, "relationship": "brother", "first_name": "Tom",
                               "is_listed": False})
    family = church.family(church.joseph)
    assert "in one family" in merge(church, family["Thomas"]["party_id"],
                                    church.joseph("GET", "/directory")[0]["party_id"], 409)
    assert "two different ways" in merge(
        church, family["Thomas"]["party_id"], family["Tom"]["party_id"], 409)
