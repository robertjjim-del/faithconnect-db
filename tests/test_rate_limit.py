import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core import rate_limit
from app.core.rate_limit import AttemptLimiter
from app.main import app as api
from app.web import VisitorAddress, app
from tests.test_auth_security import add_user, client, db, login  # noqa: F401
from tests.test_password_reset import (  # noqa: F401
    NEW_PASSWORD,
    forgot,
    link_token,
    mail,
    reset,
    reset_table,
)


def test_wrong_passwords_lock_one_account_until_the_time_is_up(client, db, monkeypatch):  # noqa: F811
    add_user(db, "member@x.org")
    add_user(db, "other@x.org")
    for _ in range(10):
        assert login(client, "member@x.org", "wrong").status_code == 401
    refused = login(client, " Member@X.org ")
    assert refused.status_code == 429
    assert "try again in 15 min" in refused.json()["detail"]
    assert login(client, "other@x.org").status_code == 200

    now = rate_limit.time.monotonic()
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now + 15 * 60 + 1)
    assert login(client, "member@x.org").status_code == 200


def test_good_sign_ins_are_not_limited(client, db):  # noqa: F811
    add_user(db, "member@x.org")
    for _ in range(5):
        assert login(client, "member@x.org", "wrong").status_code == 401
    for _ in range(12):
        assert login(client, "member@x.org").status_code == 200
    assert len(rate_limit.login_by_address._attempts["testclient"]) == 5


def test_reset_link_unlocks_the_account(client, db, mail):  # noqa: F811
    add_user(db, "member@x.org")
    forgot(client)
    for _ in range(11):
        refused = login(client, "member@x.org", "wrong")
    assert refused.status_code == 429
    assert reset(client, link_token(mail.sent[-1])).status_code == 200
    assert login(client, "member@x.org", NEW_PASSWORD).status_code == 200


def test_reset_emails_are_limited_the_same_for_unknown_accounts(client, db, mail):  # noqa: F811
    mail.sent.clear()
    add_user(db, "member@x.org")
    for name in ("member@x.org", "nobody@x.org"):
        codes = [forgot(client, name).status_code for _ in range(6)]
        assert codes == [200] * 5 + [429]
    assert len(mail.sent) == 5


def test_visitors_are_limited_by_their_own_address(db):  # noqa: F811
    hosted = TestClient(VisitorAddress(api))

    def attempt(number, **headers):
        body = {"username": f"user{number}@x.org", "password": "wrong"}
        return hosted.post("/login", json=body, headers=headers).status_code

    visitor = {"CF-Connecting-IP": "203.0.113.5"}
    assert {attempt(n, **visitor) for n in range(50)} == {401}
    assert attempt(51, **visitor) == 429
    # A made-up address does not get around the limit.
    assert attempt(52, **visitor, **{"X-Forwarded-For": "198.51.100.1"}) == 429
    # The app's own calls carry the visitor's address this way.
    assert attempt(53, **{"X-Forwarded-For": "203.0.113.5"}) == 429
    assert attempt(54, **{"X-Forwarded-For": "203.0.113.6"}) == 401
    assert attempt(55, **{"X-Forwarded-For": "not an address"}) == 401


def test_old_keys_are_removed(monkeypatch):
    limiter = AttemptLimiter(1, minutes=1)
    monkeypatch.setattr(limiter, "MAX_KEYS", 3)
    now = rate_limit.time.monotonic()
    for key in "abc":
        limiter.add(key)
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now + 61)
    limiter.add("d")
    assert list(limiter._attempts) == ["d"]
    with pytest.raises(HTTPException):
        limiter.add("d")


def test_one_service_has_the_app_and_the_backend(db):  # noqa: F811
    with TestClient(app) as hosted:
        assert hosted.get("/healthz").json() == {"status": "ok"}
        for page in ("/", "/reset-password?token=abc"):
            response = hosted.get(page)
            assert response.status_code == 200
            assert "<title>FaithConnect</title>" in response.text
        body = {"username": "nobody@x.org", "password": "wrong"}
        assert hosted.post("/api/login", json=body).status_code == 401
