from email.message import EmailMessage
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import text

from app.db.session import engine
from app.services import email as email_service
from tests.test_auth_security import (  # noqa: F401
    add_user,
    client,
    db,
    login,
)

NEW_PASSWORD = "brand-new-password"


@pytest.fixture(autouse=True)
def reset_table(db):  # noqa: F811
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE password_reset_tokens ("
                "token_id bigserial PRIMARY KEY, "
                "userid uuid NOT NULL REFERENCES userapp ON DELETE CASCADE, "
                "token_hash varchar(128) NOT NULL UNIQUE, expires_at timestamptz NOT NULL, "
                "used_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(), "
                "requested_ip varchar(64), createdby uuid, "
                "lastupdateddate timestamptz, lastupdatedby uuid)"
            )
        )
    yield
    db.rollback()
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE password_reset_tokens"))


@pytest.fixture
def mail(monkeypatch):
    """A pretend mail server. `mail.sent` holds the emails."""

    class Server:
        sent: list[EmailMessage] = []
        calls: list[str] = []
        fail = False

        def __init__(self, host, port, timeout, context=None):
            if Server.fail:
                raise ConnectionRefusedError
            Server.calls.append(f"connect {host}:{port}")

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def starttls(self, context):
            assert context.check_hostname
            Server.calls.append("starttls")

        def login(self, username, password):
            Server.calls.append("login")

        def send_message(self, message):
            Server.sent.append(message)

    monkeypatch.setattr(email_service.smtplib, "SMTP", Server)
    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", Server)
    monkeypatch.setenv("SMTP_HOST", "smtp.test")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "sender")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("RESET_LINK_BASE_URL", "https://app.test/reset-password")
    return Server


def forgot(client, username="member@x.org"):  # noqa: F811
    return client.post("/forgot-password", json={"username": username})


def link_token(message):
    link = next(w for w in message.get_content().split() if w.startswith("http"))
    parts = urlsplit(link)
    assert (parts.netloc, parts.path) == ("app.test", "/reset-password")
    return parse_qs(parts.query)["token"][0]


def reset(client, token, password=NEW_PASSWORD):  # noqa: F811
    return client.post("/reset-password", json={"token": token, "new_password": password})


def test_reset_from_email_to_signed_in(client, db, mail):  # noqa: F811
    add_user(db, "admin@x.org", role_id=26)
    assert forgot(client, " Admin@X.org ").status_code == 200
    assert mail.calls == ["connect smtp.test:587", "starttls", "login"]
    assert [m["To"] for m in mail.sent] == ["admin@x.org"]

    response = reset(client, link_token(mail.sent[0]))
    assert response.status_code == 200
    assert "$2b$" not in response.text
    data = response.json()
    assert (data["tenant_name"], data["role"]) == ("Grace", "admin")
    signed_in = {"Authorization": f"Bearer {data['token']}"}
    assert client.get("/admin/members", headers=signed_in).status_code == 200

    assert login(client, "admin@x.org").status_code == 401
    assert login(client, "admin@x.org", NEW_PASSWORD).status_code == 200


def test_link_works_once_and_only_the_newest(client, db, mail):  # noqa: F811
    add_user(db, "member@x.org")
    forgot(client)
    forgot(client)
    old, new = map(link_token, mail.sent)
    assert reset(client, old).status_code == 400
    assert reset(client, new).status_code == 200
    assert reset(client, new).status_code == 400


def test_reset_is_recorded_as_a_change_by_the_member(client, db, mail):  # noqa: F811
    user_id = add_user(db, "member@x.org")
    forgot(client)
    assert reset(client, link_token(mail.sent[0])).status_code == 200
    for table in ("userapp", "password_reset_tokens"):
        row = db.execute(
            text(f"SELECT lastupdateddate, lastupdatedby::text FROM {table}")
        ).one()
        assert row.lastupdateddate is not None
        assert row.lastupdatedby == user_id


def test_refused_password_does_not_use_up_the_link(client, db, mail):  # noqa: F811
    add_user(db, "member@x.org")
    forgot(client)
    token = link_token(mail.sent[0])
    assert reset(client, token, "short").status_code == 422
    assert reset(client, token).status_code == 200


@pytest.mark.parametrize("change", [
    "UPDATE password_reset_tokens SET expires_at = now() - interval '1 minute'",
    "UPDATE userapp SET status = 'inactive'",
])
def test_expired_link_or_disabled_account(client, db, mail, change):  # noqa: F811
    add_user(db, "member@x.org")
    forgot(client)
    db.execute(text(change))
    db.commit()
    assert reset(client, link_token(mail.sent[0])).status_code == 400


@pytest.mark.parametrize("username", ["nobody@x.org", "disabled@x.org", "%%%", "m_mber@x.org"])
def test_reply_does_not_reveal_who_has_an_account(client, db, mail, username):  # noqa: F811
    add_user(db, "member@x.org")
    add_user(db, "disabled@x.org", status="inactive")
    known = forgot(client)
    mail.sent.clear()
    reply = forgot(client, username)
    assert (reply.status_code, reply.json()) == (known.status_code, known.json())
    assert mail.sent == []


def test_mail_failure_is_hidden_from_the_caller(client, db, mail):  # noqa: F811
    add_user(db, "member@x.org")
    mail.fail = True
    assert forgot(client).status_code == 200


def test_port_465_uses_tls_from_the_start(client, db, mail, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SMTP_PORT", "465")
    add_user(db, "member@x.org")
    forgot(client)
    assert mail.calls == ["connect smtp.test:465", "login"]
    assert len(mail.sent) == 1


def test_hosted_without_a_mail_server_says_so(client, db, monkeypatch):  # noqa: F811
    add_user(db, "member@x.org")
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    for name in ("member@x.org", "nobody@x.org"):
        response = forgot(client, name)
        assert response.status_code == 503
        assert "not switched on" in response.json()["detail"]
    assert db.execute(text("SELECT count(*) FROM password_reset_tokens")).scalar() == 0
