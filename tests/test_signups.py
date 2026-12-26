"""Registering with a church's QR code, and approving who did."""

import re

import pytest
from email_validator import EmailUndeliverableError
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
    assert row["has_login"]
    assert "already has a login" in approve(church, row, expect=409)
    church.admin("DELETE", f"/admin/login-requests/{row['request_id']}")
    assert waiting(church) == []
    assert login(church.admin.client, "joseph@x.org").status_code == 200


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
    assert done == {"status": "waiting", "email_confirmed": True}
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
