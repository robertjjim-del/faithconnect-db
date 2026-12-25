"""One person, one record: new logins, possible duplicates and merging."""

from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from tests.test_auth_security import PASSWORD, add_second_church, login
from tests.test_directory import ANITA, MARIA, Person, church, db  # noqa: F401
from tests.test_password_reset import link_token, mail  # noqa: F401

NEW = {
    "username": "anita@example.com", "firstname": "Anita", "lastname": "Fernandes",
    "password": PASSWORD,
}
NAMES_ONLY = {"mobile": None, "email": None, "show_mobile": False, "address": None,
              "show_address": False, "has_no_contact": True}


@pytest.fixture
def c(church, db):  # noqa: F811
    """The church, with shorter ways to do what the admin's screens do."""

    def register(expect=None, **changes):
        return church.admin("POST", "/register", {**NEW, **changes}, expect)

    def found():
        return church.admin("GET", "/admin/duplicates")

    def compare(a, b):
        return church.admin("POST", "/admin/duplicates/compare", {"a": a, "b": b})

    def merge(a, b, expect=None, **changes):
        body = {"a": a, "b": b, "version": compare(a, b)["version"], **changes}
        return church.admin("POST", "/admin/duplicates/merge", body, expect)

    def sign_in(username, password=PASSWORD):
        person = Person.__new__(Person)
        person.client = church.admin.client
        person.headers = {"Authorization": "Bearer " + login(
            person.client, username, password).json()["token"]}
        return person

    def one(sql, **params):
        db.rollback()
        return db.execute(text(sql), params).scalar()

    def party(who):
        return {"party_id": one(
            "SELECT partyid FROM userpartymapping WHERE userid = CAST(:id AS uuid)", id=who.id)}

    return SimpleNamespace(
        register=register, found=found, compare=compare, merge=merge, sign_in=sign_in, one=one,
        party=party, admin=church.admin, joseph=church.joseph, grace=church.grace, church=church,
    )


def id_of(person):
    return {key: person[key] for key in ("party_id", "user_id") if person[key]}


# --- A new login ---
def test_a_login_for_someone_new_gets_a_person_at_once(c):
    done = c.register(mobile="07700 900187")
    assert (done["status"], done["emailed"], done["message"]) == (
        "created", False, "Register Success")
    record = c.admin("GET", f"/admin/people/{done['party_id']}")
    assert (record["name"], record["username"], record["is_listed"]) == (
        "Anita Fernandes", "anita@example.com", False)
    assert c.sign_in("anita@example.com")("GET", "/directory/me")["mobile"] == "07700 900187"
    assert c.found() == {"pairs": [], "logins": [], "decided": []}
    c.register(expect=400)


def test_the_admin_connects_the_login_to_the_person_joseph_added(c):
    c.church.add(c.joseph, ANITA)
    answer = c.register(lastname="Fernandez")
    assert answer["status"] == "match"
    [match] = answer["matches"]
    assert (match["name"], match["family_of"], match["relationship"], match["strength"]) == (
        "Anita Fernandes", "Joseph Fernandes", "wife", "very_likely")
    assert c.one("SELECT count(*) FROM userapp") == 3  # nothing was created

    done = c.register(lastname="Fernandez", decision="same", same_as=match["party_id"])
    assert (done["status"], done["party_id"]) == ("created", match["party_id"])
    assert c.one("SELECT count(*) FROM party WHERE partytypeid = 14") == 2
    assert c.found()["pairs"] == []
    anita = c.sign_in("anita@example.com")
    me = anita("GET", "/directory/me")
    assert (me["name"], me["mobile"], me["needs_confirming"], me["added_by"]) == (
        "Anita Fernandez", "07700 900187", True, "Ada Min")
    [wife] = c.joseph("GET", "/directory/my-family")["members"]
    assert (wife["has_login"], wife["is_under_18"]) == (True, False)
    # Only she can change her details now. Saving them is her own yes.
    c.joseph("PUT", f"/directory/my-family/{match['party_id']}", ANITA, expect=409)
    anita.list_me(mobile="07700 900187")
    assert anita("GET", "/directory/me")["needs_confirming"] is False
    # Someone who has a login cannot get another one.
    assert "already has" in c.register(
        expect=409, username="two@x.org", mobile="07700900187", decision="same",
        same_as=match["party_id"])


def test_the_name_in_the_record_can_be_kept(c):
    c.church.add(c.joseph, ANITA)
    [match] = c.register(lastname="Fernandez")["matches"]
    c.register(lastname="Fernandez", decision="same", same_as=match["party_id"], use_new_name=False)
    assert c.one("SELECT lastname FROM userapp WHERE username = 'anita@example.com'") == "Fernandes"


def test_connecting_approves_someone_who_was_waiting(c):
    c.joseph.list_me()
    c.church.ask(c.joseph, ANITA)
    [match] = c.register()["matches"]
    assert match["is_waiting"]
    c.register(decision="same", same_as=match["party_id"])
    assert c.church.requests() == {}
    assert "Anita Fernandes" in c.grace.names()


def test_two_people_with_one_name_are_not_asked_about_again(c):
    c.church.add(c.joseph, {**ANITA, **NAMES_ONLY})
    [match] = c.register()["matches"]
    assert match["strength"] == "possible"
    # Saying "different" about nobody is not enough, because the app shows who was found.
    assert c.register(decision="different")["status"] == "match"
    done = c.register(decision="different", different_from=[id_of(match)])
    assert done["status"] == "created"
    found = c.found()
    assert found["pairs"] == [] and len(found["decided"]) == 1
    # It can be corrected later, by merging them after all.
    c.merge({"party_id": match["party_id"]}, {"party_id": done["party_id"]}, login="b")
    assert c.found()["decided"] == []


def test_a_shared_family_email_is_shown_but_is_not_a_duplicate(c):
    c.church.add(c.joseph, ANITA)
    answer = c.register(firstname="Peter")
    [match] = answer["matches"]
    assert match["strength"] == "family"
    c.register(firstname="Peter", decision="different", different_from=[id_of(match)])
    found = c.found()
    assert found["pairs"] == [] and found["decided"] == []


def test_deciding_later(c):
    c.church.add(c.joseph, ANITA)
    assert c.register(decision="later", mobile="07700900187")["status"] == "waiting"
    assert c.register(decision="later", firstname="Annie")["status"] == "waiting"
    [waiting] = c.found()["logins"]
    assert (waiting["firstname"], waiting["username"]) == ("Annie", "anita@example.com")
    assert c.admin("GET", "/admin/home")["duplicates"] == 1
    assert c.one("SELECT count(*) FROM userapp") == 3
    [match] = c.register()["matches"]
    c.register(decision="same", same_as=match["party_id"])
    assert c.found()["logins"] == []

    c.register(decision="later", username="x@x.org")
    [waiting] = c.found()["logins"]
    c.admin("DELETE", f"/admin/login-requests/{waiting['request_id']}")
    c.admin("DELETE", f"/admin/login-requests/{waiting['request_id']}", expect=404)


@pytest.fixture
def by_email(monkeypatch):
    monkeypatch.setenv("INVITE_BY_EMAIL", "true")


def test_a_new_member_can_choose_their_own_password(c, mail, by_email):  # noqa: F811
    assert c.admin("GET", "/register/options") == {"invites_by_email": True}
    assert "email address" in c.register(username="anita", password=None, expect=409)
    assert c.register(password=None)["emailed"] is True
    [message] = mail.sent
    assert message["To"] == "anita@example.com" and "Grace" in message["Subject"]
    response = c.admin.client.post(
        "/reset-password", json={"token": link_token(message), "new_password": "chosen-by-me"})
    assert response.is_success, response.text
    assert c.sign_in("anita@example.com", "chosen-by-me")("GET", "/directory/me")


def test_the_admin_types_the_password_and_no_email_is_sent(c, mail, monkeypatch):  # noqa: F811
    assert c.admin("GET", "/register/options") == {"invites_by_email": False}
    assert "enter a password" in c.register(password=None, expect=409)
    assert c.register()["status"] == "created"
    assert mail.sent == []
    assert c.sign_in("anita@example.com")("GET", "/directory/me")
    # Asking for links makes no difference where the app cannot send email.
    monkeypatch.setenv("INVITE_BY_EMAIL", "true")
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    assert c.admin("GET", "/register/options") == {"invites_by_email": False}


# --- Invite to app ---
def test_inviting_someone_from_their_record(c, mail, by_email):  # noqa: F811
    family = c.church.add(c.joseph, {**ANITA, **NAMES_ONLY})
    anita = family["members"][0]["party_id"]
    assert [p["name"] for p in c.admin("GET", "/admin/people-without-login")] == ["Anita Fernandes"]
    path = f"/admin/people/{anita}/invite"
    assert "already a login" in c.admin("POST", path, {"email": "joseph@x.org"}, expect=400)
    record = c.admin("POST", path, {"email": "Anita@Example.com"})
    assert (record["username"], record["emailed"], record["needs_confirming"]) == (
        "anita@example.com", True, True)
    assert record["family"] == ["Wife of Joseph Fernandes"]
    assert len(mail.sent) == 1
    assert c.admin("GET", "/admin/people-without-login") == []
    assert c.found()["pairs"] == []
    assert "already has" in c.admin("POST", path, {"email": "b@x.org"}, expect=409)
    assert c.one("SELECT count(*) FROM userapp WHERE username = 'b@x.org'") == 0


# --- Merging ---
@pytest.fixture
def twice(c, db):  # noqa: F811
    """Joseph's wife Anita, and her login that was made without looking."""
    c.joseph.list_me()
    wife = c.church.add(c.joseph, {**ANITA, "email": "anita@x.org"})["members"][0]["party_id"]
    c.church.add(c.joseph, MARIA)
    c.login = Person(c.admin.client, db, "anita@x.org", "Anita", "Fernandes")
    c.wife = {"party_id": wife}
    c.mine = {"user_id": c.login.id}
    return c


def test_merging_keeps_the_family_and_the_login(twice):
    c = twice
    [pair] = c.found()["pairs"]
    assert (id_of(pair["a"]), id_of(pair["b"]), pair["strength"]) == (
        c.wife, c.mine, "very_likely")
    sides = c.compare(c.wife, c.mine)
    assert sides["a"]["family"] == ["Wife of Joseph Fernandes", "Parent of Maria Fernandes"]
    assert (sides["b"]["username"], sides["b"]["family"]) == ("anita@x.org", [])

    record = c.merge(c.wife, c.mine)
    assert (record["party_id"], record["username"]) == (c.wife["party_id"], "anita@x.org")
    assert record["merges"][0]["merged_by"] == "Ada Min"
    assert record["needs_confirming"] is True
    assert c.found()["pairs"] == []
    assert [m["name"] for m in c.login("GET", "/directory/my-family")["members"]] == [
        "Joseph Fernandes", "Maria Fernandes"]
    assert c.one("SELECT count(*) FROM party WHERE partyname = 'Anita Fernandes'") == 1
    assert c.one("SELECT createdby::text FROM party_merge") == c.admin.id


def test_her_own_choice_wins_over_what_others_chose(twice):
    c = twice
    # She has chosen for herself: listed, without a mobile number.
    c.login.list_me(mobile="07700 900199")
    mine = c.party(c.login)
    record = c.merge(c.wife, mine, mobile="b", address="a")
    assert record["needs_confirming"] is False
    me = c.login("GET", "/directory/me")
    assert (me["mobile"], me["show_mobile"], me["show_address"]) == ("07700 900199", False, False)
    assert me["address"]["postcode"] == "AB1 2CD"


def test_a_merge_never_lists_someone_who_said_no(twice):
    c = twice
    c.login.list_me(is_listed=False)
    c.merge(c.wife, c.party(c.login))
    assert "Anita Fernandes" not in c.joseph.names()


def test_roles_checks_and_rota_move(twice, db):  # noqa: F811
    c = twice
    c.login.list_me()
    mine = c.party(c.login)["party_id"]
    keep = c.wife["party_id"]
    db.execute(text(f"""
        INSERT INTO ref_role VALUES (5, 'Trustee'), (10, 'Youth Worker');
        INSERT INTO ref_compliancechecktype VALUES (1, 'DBS');
        INSERT INTO ref_individual_compliancecheck VALUES (3, 'Enhanced');
        INSERT INTO partyroleassignment (partyid, roleid, startdate) VALUES
            ({keep}, 5, '2024-01-01'), ({mine}, 5, '2023-01-01'), ({mine}, 10, '2022-01-01');
        INSERT INTO individual_compliance (partyroleassignment, partyid, roleid, checktypeid,
            checkleveld, statusid)
        SELECT partyroleassignment, partyid, roleid, 1, 3, 1 FROM partyroleassignment
        WHERE partyid = {mine};
        INSERT INTO ref_servicetype VALUES (1, 'Sunday Worship');
        INSERT INTO ref_dayofweek VALUES (7, 'Sunday');
        INSERT INTO ref_activitytype VALUES (1, 'Speaker');
    """))
    db.commit()
    sunday = date.today() + timedelta(days=(6 - date.today().weekday()) % 7 + 7)
    service = c.admin("POST", "/admin/services", {
        "service_type_id": 1, "every_week": True,
        "dates": [{"date": str(sunday), "start": "10:00", "end": "11:30"}]})["weekly"][0]["id"]
    c.admin("POST", f"/admin/services/{service}/jobs", {"activity_type_id": 1})
    job = c.admin("GET", f"/admin/services/{service}/rota/{sunday}")["jobs"][0]["id"]
    for party_id, week in ((keep, 0), (mine, 0), (mine, 1)):
        db.execute(
            text("INSERT INTO activityassignment_individual (activitiesassignmentid, partyid, "
                 "assignmentdate) VALUES (:job, :id, :day)"),
            {"job": job, "id": party_id, "day": sunday + timedelta(days=7 * week)},
        )
    db.commit()

    side = c.compare(c.wife, {"party_id": mine})["b"]
    assert (side["roles"], side["checks"], side["rota"]) == (["Trustee", "Youth Worker"], 2, 2)
    record = c.merge(c.wife, {"party_id": mine})
    assert record["roles"] == ["Trustee", "Youth Worker"]
    assert record["next_rota"] == str(sunday)
    rows = db.execute(text(
        "SELECT roleid, startdate::text, (SELECT count(*) FROM individual_compliance c "
        "WHERE c.partyroleassignment = a.partyroleassignment AND c.partyid = a.partyid) "
        "FROM partyroleassignment a ORDER BY 1")).all()
    assert [tuple(r) for r in rows] == [(5, "2023-01-01", 1), (10, "2022-01-01", 1)]
    assert c.one("SELECT count(*) FROM activityassignment_individual WHERE partyid = :id",
                 id=keep) == 2


def test_two_logins_become_one(twice, db):  # noqa: F811
    c = twice
    c.merge(c.wife, c.mine)
    second = Person(c.admin.client, db, "anita2@x.org", "Anita", "Fernandes")
    other = {"user_id": second.id}
    assert "which one to keep" in c.merge(c.wife, other, expect=409)
    record = c.merge(c.wife, other, login="b")
    assert record["username"] == "anita2@x.org"
    assert login(c.admin.client, "anita@x.org").status_code == 403
    assert second("GET", "/directory/my-family")["members"]
    # The deactivated login is not reported as a duplicate.
    assert c.found()["pairs"] == []


def test_an_admin_cannot_lock_themselves_out(c, db):  # noqa: F811
    other = Person(c.admin.client, db, "ada2@x.org", "Ada", "Min")
    a, b = {"user_id": c.admin.id}, {"user_id": other.id}
    assert "signed in" in c.merge(a, b, login="b", expect=409)
    assert c.one("SELECT count(*) FROM party WHERE partytypeid = 14") == 0  # nothing was kept
    assert c.merge(a, b, login="a")["username"] == "admin@x.org"


def test_merges_that_make_no_sense_are_refused(twice, db):  # noqa: F811
    c = twice
    husband = c.party(c.joseph)
    assert "can't be the same person" in c.merge(c.wife, husband, login="b", expect=409)
    # Two spouses: Grace has a husband of her own.
    c.grace.list_me()
    c.church.add(c.grace, {**ANITA, "relationship": "husband", "first_name": "Sam",
                           "email": "sam@x.org", "mobile": None, "show_mobile": False})
    before = c.one("SELECT count(*) FROM party")
    assert "two spouses" in c.merge(c.wife, c.party(c.grace), expect=409)
    assert c.one("SELECT count(*) FROM party") == before
    # Someone under 18 and an adult.
    maria = {"party_id": c.church.family(c.joseph)["Maria"]["party_id"]}
    assert "under 18" in c.merge(maria, c.party(c.grace), expect=409)
    # Changed since the admin looked.
    body = {"a": c.wife, "b": c.mine, "version": c.compare(c.wife, c.mine)["version"]}
    c.login.list_me(mobile="07700 900123")
    assert "just been changed" in c.admin("POST", "/admin/duplicates/merge", body, expect=409)
    assert "already the same" in c.admin(
        "POST", "/admin/duplicates/compare", {"a": c.wife, "b": c.wife}, expect=409)


def test_a_child_is_merged_without_contact_details(c, db):  # noqa: F811
    c.joseph.list_me()
    first = c.church.add(c.joseph, MARIA)["members"][0]["party_id"]
    c.grace.list_me()
    c.church.add(c.grace, MARIA)
    [pair] = c.found()["pairs"]
    record = c.merge(id_of(pair["a"]), id_of(pair["b"]))
    assert record["party_id"] == first
    assert sorted(record["family"]) == ["Child of Grace Okafor", "Child of Joseph Fernandes"]
    assert c.one("SELECT count(*) FROM partymode_of_contact WHERE partyid = :id", id=first) == 0


def test_marking_two_people_as_different(twice):
    c = twice
    pair = {"a": c.wife, "b": c.mine}
    c.admin("POST", "/admin/duplicates/different", pair)
    c.admin("POST", "/admin/duplicates/different", pair)
    found = c.found()
    assert found["pairs"] == [] and len(found["decided"]) == 1
    # Each keeps its own record, and the choice survives a change of details.
    c.login.list_me(mobile="07700 900187")
    assert c.found()["pairs"] == []


# --- Requests from members ---
def test_family_requests_show_who_it_may_be(c, db):  # noqa: F811
    c.joseph.list_me()
    c.grace.list_me(mobile="07700 900163")
    c.church.ask(c.joseph, {**ANITA, "first_name": "Grace", "last_name": "Okafor",
                            "mobile": "+44 7700 900163"})
    [pair] = c.church.requests()["Grace"]["duplicates"]
    assert (pair["b"]["username"], pair["strength"]) == ("grace@x.org", "very_likely")
    # Merging the request with the person approves it.
    c.merge(id_of(pair["a"]), id_of(pair["b"]))
    assert c.church.requests() == {}
    assert [m["name"] for m in c.grace("GET", "/directory/my-family")["members"]] == [
        "Joseph Fernandes"]


def test_a_contact_detail_is_asked_for_an_adult(c):
    c.joseph.list_me()
    nothing = {**ANITA, **NAMES_ONLY, "has_no_contact": False}
    assert "mobile" in c.church.ask(c.joseph, nothing, 409)
    c.church.ask(c.joseph, {**nothing, "has_no_contact": True})
    c.church.ask(c.joseph, {**MARIA, "mobile": None, "show_mobile": False})


# --- Who may do this ---
def test_only_admins_of_the_same_church(twice, db):  # noqa: F811
    c = twice
    pair = {"a": c.wife, "b": c.mine}
    c.joseph("GET", "/admin/duplicates", expect=403)
    c.joseph("POST", "/admin/duplicates/compare", pair, expect=403)
    c.joseph("POST", "/register", NEW, expect=403)
    c.joseph("GET", f"/admin/people/{c.wife['party_id']}", expect=403)
    add_second_church(db)
    other = Person.__new__(Person)
    other.client = c.admin.client
    other.sign_in("admin2@x.org")
    assert other("GET", "/admin/duplicates") == {"pairs": [], "logins": [], "decided": []}
    for path in ("compare", "different"):
        other("POST", f"/admin/duplicates/{path}", pair, expect=404)
    other("GET", f"/admin/people/{c.wife['party_id']}", expect=404)
    other("POST", f"/admin/people/{c.wife['party_id']}/invite", {"email": "a@x.org",
          "password": PASSWORD}, expect=404)
    # The other church has nobody like Anita, and does not hear about this one.
    assert other("POST", "/register", NEW)["status"] == "created"
