"""Registering with a church's QR code, and approving who did."""

import re
from datetime import timedelta

import pytest
from email_validator import EmailUndeliverableError
from jose import jwt
from sqlalchemy import text

from app.core.security import create_token
from app.services import signups
from tests.test_auth_security import PASSWORD, add_second_church, login
from tests.test_directory import ANITA, church, db  # noqa: F401
from tests.test_password_reset import mail  # noqa: F401

NEW = {"firstname": "Sam", "lastname": "Trial", "email": " Sam@Example.com ",
       "mobile": "07700 900123", "password": PASSWORD, "is_adult": True}
WAITING = {"status": "waiting", "email_confirmed": False}


@pytest.fixture(autouse=True)
def lookups(monkeypatch):
    """No test looks up a real domain."""
    real = signups.validate_email

    def check(address, check_deliverability, timeout):
        found = real(address, check_deliverability=False)
        if address.endswith("@nowhere.org"):
            raise EmailUndeliverableError("no such domain")
        return found

    monkeypatch.setattr(signups, "validate_email", check)


@pytest.fixture
def code(church):  # noqa: F811
    return church.admin("PUT", "/admin/join-code", {"is_open": True})["code"]


@pytest.fixture
def join(church, code):  # noqa: F811
    def join(expect=200, path="", body=None, **changes):
        response = church.admin.client.post(f"/join/{code}{path}", json=body or {**NEW, **changes})
        assert response.status_code == expect, response.text
        return response.json() if expect == 200 else response.json()["detail"]

    return join


def one(db, sql, **params):  # noqa: F811
    db.rollback()
    return db.execute(text(sql), params).scalar()


def waiting(church):  # noqa: F811
    return church.admin("GET", "/admin/sign-ups")


def approve(church, row, expect=None, **decision):  # noqa: F811
    return church.admin("POST", f"/admin/sign-ups/{row['request_id']}/approve", decision, expect)


# --- The code ---
def test_the_code_is_off_until_an_admin_turns_it_on(church):  # noqa: F811
    client = church.admin.client
    before = church.admin("GET", "/admin/join-code")
    assert (before["church"], before["code"], before["is_open"]) == ("Grace", None, False)
    on = church.admin("PUT", "/admin/join-code", {"is_open": True})
    assert re.fullmatch(r"grace-[a-z2-9]{8}", on["code"])
    assert client.get(f"/join/{on['code'].upper()}").json() == {"church": "Grace"}

    off = church.admin("PUT", "/admin/join-code", {"is_open": False})
    assert (off["code"], off["is_open"]) == (on["code"], False)
    assert client.get(f"/join/{on['code']}").status_code == 404
    assert client.post(f"/join/{on['code']}", json=NEW).status_code == 404

    church.admin("PUT", "/admin/join-code", {"is_open": True})
    new = church.admin("POST", "/admin/join-code/replace")
    assert new["is_open"] and new["code"] != on["code"]
    assert client.get(f"/join/{on['code']}").status_code == 404
    assert client.get(f"/join/{new['code']}").status_code == 200


def test_members_cannot_see_or_change_any_of_it(church, join):  # noqa: F811
    join()
    [row] = waiting(church)
    for method, path, body in (
        ("GET", "/admin/join-code", None), ("PUT", "/admin/join-code", {"is_open": False}),
        ("POST", "/admin/join-code/replace", None), ("GET", "/admin/sign-ups", None),
        ("POST", f"/admin/sign-ups/{row['request_id']}/approve", {}),
    ):
        church.joseph(method, path, body, expect=403)


def test_the_web_address_comes_from_the_settings(church, monkeypatch):  # noqa: F811
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    assert church.admin("GET", "/admin/join-code")["app_url"] is None
    monkeypatch.setenv("APP_URL", "https://app.test/")
    assert church.admin("GET", "/admin/join-code")["app_url"] == "https://app.test"


# --- Registering without email ---
def test_from_the_code_to_signed_in(church, db, join):  # noqa: F811
    client = church.admin.client
    assert join() == WAITING
    assert login(client, "sam@example.com").status_code == 401
    assert church.admin("GET", "/admin/home")["signups"] == 1
    # It is not among the logins that an admin put off.
    assert church.admin("GET", "/admin/duplicates")["logins"] == []
    [row] = waiting(church)
    assert (row["username"], row["email_confirmed"], row["has_login"], row["matches"]) == (
        "sam@example.com", False, False, [])
    assert "password" not in row

    done = approve(church, row)
    assert (done["status"], done["emailed"]) == ("created", False)
    assert waiting(church) == [] and church.admin("GET", "/admin/home")["signups"] == 0
    session = login(client, "sam@example.com").json()
    assert (session["role"], session["tenant_name"]) == ("member", "Grace")
    church.joseph.headers = {"Authorization": f"Bearer {session['token']}"}
    me = church.joseph("GET", "/directory/me")
    assert (me["name"], me["mobile"], me["is_under_18"], me["is_listed"]) == (
        "Sam Trial", "07700 900123", False, False)
    assert (me["needs_confirming"], me["is_own_entry"]) == (True, True)
    church.joseph.list_me()
    assert church.joseph("GET", "/directory/me")["needs_confirming"] is False
    approve(church, row, expect=404)


@pytest.mark.parametrize("email", ["sam", "sam@", "sam@gmail", "a b@x.org", "sam@nowhere.org"])
def test_an_email_that_cannot_be_right_is_refused(join, email):
    assert join(409, email=email) == "Please enter a valid email address."


def test_what_has_to_be_filled_in(join):
    for wrong in ({"password": "short"}, {"firstname": " "}, {"is_adult": False}, {"mobile": "x"}):
        join(422, **wrong)


def test_nobody_replaces_a_sign_up_without_confirming_the_email(church, db, join):  # noqa: F811
    join()
    assert join(firstname="Mallory", password="another-password") == WAITING
    [row] = waiting(church)
    assert row["firstname"] == "Sam"
    approve(church, row)
    assert login(church.admin.client, "sam@example.com").status_code == 200


def test_an_email_with_a_login_is_told_only_to_the_admin(church, join):  # noqa: F811
    assert join(email="joseph@x.org") == WAITING
    [row] = waiting(church)
    assert row["is_member"]
    assert "already has a login" in approve(church, row, expect=409)
    church.admin("DELETE", f"/admin/login-requests/{row['request_id']}")
    assert waiting(church) == []
    assert login(church.admin.client, "joseph@x.org").status_code == 200


def second_church_code(db, client):  # noqa: F811
    """Turn on the code of Hope, and return it with a way to act as its admin."""
    hope = add_second_church(db)
    headers = {"Authorization": f"Bearer {login(client, 'admin2@x.org').json()['token']}"}

    def admin(method, path, body=None, expect=200):
        response = client.request(method, path, json=body, headers=headers)
        assert response.status_code == expect, response.text
        return response.json()

    return hope, admin("PUT", "/admin/join-code", {"is_open": True})["code"], admin


def test_a_login_from_another_church_opens_both(church, db):  # noqa: F811
    client = church.admin.client
    hope, code, admin = second_church_code(db, client)
    new = {**NEW, "firstname": "Joe", "email": "joseph@x.org", "password": "typed-by-anyone"}
    assert client.post(f"/join/{code}", json=new).json() == WAITING
    [row] = admin("GET", "/admin/sign-ups")
    assert (row["has_login"], row["is_member"], row["matches"]) == (True, False, [])
    path = f"/admin/sign-ups/{row['request_id']}/approve"
    before = one(db, "SELECT password FROM userapp WHERE username = 'joseph@x.org'")

    db.execute(text("UPDATE userapp SET status = 'inactive' WHERE username = 'joseph@x.org'"))
    db.commit()
    assert "deactivated at another church" in admin("POST", path, {}, 409)["detail"]
    db.execute(text("UPDATE userapp SET status = 'active' WHERE username = 'joseph@x.org'"))
    db.commit()
    assert admin("POST", path, {}, 201)["user"]["userid"] == str(church.joseph.id)
    assert admin("GET", "/admin/sign-ups") == []

    # The password and the name at the first church stay as they were.
    assert one(db, "SELECT password FROM userapp WHERE username = 'joseph@x.org'") == before
    assert login(client, "joseph@x.org", "typed-by-anyone").status_code == 401
    session = login(client, "joseph@x.org").json()
    assert session["user"]["firstname"] == "Joseph"
    assert [c["tenant_name"] for c in session["churches"]] == ["Grace", "Hope"]

    def me(token):
        return client.get("/directory/me", headers={"Authorization": f"Bearer {token}"}).json()

    def switch(token, tenant_id):
        return client.post("/switch-church", json={"tenant_id": tenant_id},
                           headers={"Authorization": f"Bearer {token}"})

    there = switch(session["token"], hope).json()
    assert (there["tenant_name"], there["role"]) == ("Hope", "member")
    assert (me(there["token"])["name"], me(there["token"])["needs_confirming"]) == (
        "Joe Trial", True)
    grace = next(c["tenant_id"] for c in session["churches"] if c["tenant_name"] == "Grace")
    back = switch(there["token"], grace).json()
    assert back["tenant_name"] == "Grace"
    assert me(back["token"])["name"] == "Joseph Fernandes"

    # Nobody opens a church they do not belong to.
    grace_only = login(client, "admin@x.org").json()
    assert len(grace_only["churches"]) == 1
    assert switch(grace_only["token"], hope).status_code == 403


def test_changing_church_does_not_make_a_session_longer(church):  # noqa: F811
    token = church.admin.headers["Authorization"].split()[1]
    old = jwt.get_unverified_claims(token)
    short = create_token({k: old[k] for k in ("sub", "tid")}, timedelta(minutes=5))
    new = church.admin.client.post("/switch-church", json={"tenant_id": old["tid"]},
                                   headers={"Authorization": f"Bearer {short}"}).json()["token"]
    ends = [jwt.get_unverified_claims(t)["exp"] for t in (short, new)]
    assert abs(ends[0] - ends[1]) <= 1


def test_someone_from_another_church_gets_a_code(church, db, mail):  # noqa: F811
    client = church.admin.client
    _, code, admin = second_church_code(db, client)
    new = {**NEW, "email": "joseph@x.org"}
    answer = client.post(f"/join/{code}", json=new).json()
    assert set(answer) == {"status", "ticket"}
    assert "already have a FaithConnect login" in mail.sent[-1].get_content()
    body = {"ticket": answer["ticket"], "number": number_in(mail.sent[-1])}
    assert client.post(f"/join/{code}/confirm", json=body).json() == {
        "status": "waiting", "email_confirmed": True, "has_login": True}
    [row] = admin("GET", "/admin/sign-ups")
    admin("POST", f"/admin/sign-ups/{row['request_id']}/approve", {}, 201)
    assert "password you already have" in mail.sent[-1].get_content().replace("\n", " ")


def test_the_admin_decides_whether_it_is_the_same_person(church, db, join):  # noqa: F811
    church.add(church.joseph, ANITA)
    join(firstname="Anita", lastname="Fernandez", email="anita@example.com", mobile=None)
    [row] = waiting(church)
    [match] = row["matches"]
    assert (match["strength"], match["family_of"]) == ("very_likely", "Joseph Fernandes")
    assert approve(church, row)["status"] == "match"
    assert len(waiting(church)) == 1
    done = approve(church, row, decision="same", same_as=match["party_id"], use_new_name=False)
    assert done["party_id"] == match["party_id"]
    assert login(church.admin.client, "anita@example.com").json()["user"]["lastname"] == "Fernandes"

    join(firstname="Anita", lastname="Fernandes", email="other@example.com", mobile=None)
    [row] = waiting(church)
    apart = [{"party_id": m["party_id"]} for m in row["matches"]]
    assert approve(church, row, decision="different", different_from=apart)["status"] == "created"
    assert church.admin("GET", "/admin/duplicates")["pairs"] == []


def test_a_login_the_admin_put_off_becomes_a_sign_up(church, join):  # noqa: F811
    church.admin("POST", "/register", {
        "username": "sam@example.com", "firstname": "S", "lastname": "T", "password": PASSWORD,
        "decision": "later"})
    join()
    assert church.admin("GET", "/admin/duplicates")["logins"] == []
    assert waiting(church)[0]["firstname"] == "Sam"


def test_each_church_has_its_own_list(church, db, join):  # noqa: F811
    join()
    [row] = waiting(church)
    other = add_second_church(db)
    db.execute(text("UPDATE user_tenants SET tenantid = :t WHERE userid = :u"),
               {"t": other, "u": church.admin.id})
    db.commit()
    church.admin.sign_in("admin@x.org")
    assert waiting(church) == []
    approve(church, row, expect=404)


def test_too_many_tries(join):
    for _ in range(5):
        join()
    assert "Too many attempts" in join(429)


# --- Registering with email ---
def number_in(message):
    return re.search(r"(?m)^\d{6}$", message.get_content())[0]


def test_the_email_has_to_be_confirmed(church, db, join, mail):  # noqa: F811
    mail.sent.clear()
    answer = join()
    assert answer["status"] == "check_email"
    # The browser keeps the ticket, so nobody can read the hashed password from it.
    assert not jwt.get_unverified_claims(answer["ticket"])["password"].startswith("$2")
    assert waiting(church) == []
    assert mail.sent[0]["To"] == "sam@example.com"
    number = number_in(mail.sent[0])
    wrong = f"{(int(number) + 1) % 10**6:06}"
    assert "not the code" in join(409, "/confirm", {"ticket": answer["ticket"], "number": wrong})
    assert "expired" in join(409, "/confirm", {"ticket": "nonsense", "number": number})
    # Another token that the app signed is not a ticket, and a ticket signs nobody in.
    session = create_token({"sub": "x"})
    assert "expired" in join(409, "/confirm", {"ticket": session, "number": number})
    assert church.admin.client.get(
        "/directory", headers={"Authorization": f"Bearer {answer['ticket']}"}).status_code == 401

    done = join(200, "/confirm", {"ticket": answer["ticket"], "number": number})
    assert done == {"status": "waiting", "email_confirmed": True, "has_login": False}
    [row] = waiting(church)
    assert row["email_confirmed"]
    assert approve(church, row)["emailed"]
    assert "You can now sign in" in mail.sent[-1]["Subject"]
    assert login(church.admin.client, "sam@example.com").status_code == 200


def test_a_confirmed_email_replaces_one_that_was_not(church, join, mail, monkeypatch):  # noqa: F811
    monkeypatch.delenv("SMTP_HOST")
    join(firstname="Mallory", password="another-password")
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    ticket = join()["ticket"]
    join(200, "/confirm", {"ticket": ticket, "number": number_in(mail.sent[-1])})
    [row] = waiting(church)
    assert (row["firstname"], row["email_confirmed"]) == ("Sam", True)


def test_someone_with_a_login_is_told_by_email(church, join, mail):  # noqa: F811
    answer = join(email="joseph@x.org")
    assert set(answer) == {"status", "ticket"}
    assert "already have" in mail.sent[-1]["Subject"]
    for number in ("000000", "123456"):
        join(409, "/confirm", {"ticket": answer["ticket"], "number": number})
    assert waiting(church) == []


def test_a_mail_server_that_fails(join, mail, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mail, "fail", True)
    assert "could not send an email" in join(409)


def test_guessing_the_number_is_limited(join, mail):  # noqa: F811
    ticket = join()["ticket"]
    number = f"{(int(number_in(mail.sent[-1])) + 1) % 10**6:06}"
    for _ in range(10):
        join(409, "/confirm", {"ticket": ticket, "number": number})
    assert "Too many attempts" in join(429, "/confirm", {"ticket": ticket, "number": number})
