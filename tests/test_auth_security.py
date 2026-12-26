import re
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import create_admin
from app.core.security import create_token, pwd_context
from app.db.session import SessionLocal, engine
from app.main import app
from app.schemas.auth import RegisterRequest
from app.services.auth_service import AuthService

TENANT_ID = str(uuid.uuid4())
PASSWORD = "correct-horse"
# Fewer rounds than the app uses, so that each of many sign-ins is quick.
PASSWORD_HASH = pwd_context.using(bcrypt__rounds=4).hash(PASSWORD)

SCHEMA = (Path(__file__).parents[1] / "schema.sql").read_text(encoding="utf-8")
# Settings and commands that belong to pg_dump and psql, not to the tables.
SCHEMA = re.sub(r"(?m)^(SET |SELECT pg_catalog|CREATE SCHEMA|COMMENT ON SCHEMA|\\).*$", "", SCHEMA)
LOOKUPS = """
INSERT INTO ref_status VALUES (1, 'Active'), (2, 'Inactive'), (3, 'Pending');
INSERT INTO ref_role VALUES (1, 'Pastor'), (26, 'Platform Admin'), (27, 'Member');
INSERT INTO ref_partytype VALUES (1, 'Church'), (14, 'Individual');
INSERT INTO ref_relationshiptype VALUES (3, 'Branch Of'), (19, 'Wife Of'), (20, 'Child Of'),
    (21, 'Father Of'), (22, 'Mother Of'), (23, 'Brother Of'), (24, 'Sister Of'), (25, 'Relative Of');
INSERT INTO partycontacttype VALUES (1, 'Email'), (3, 'Mobile');
INSERT INTO country_lookup VALUES ('UK', 'United Kingdom');
INSERT INTO state_lookup VALUES ('LND', 'London', 'UK');
INSERT INTO city_lookup VALUES ('LON', 'UK', 'LND', 'London');
"""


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


@pytest.fixture
def client(db):
    return TestClient(app)


def add_user(db, username, status="active", role_id=None):
    user_id = str(uuid.uuid4())
    db.execute(
        text(
            "INSERT INTO userapp (userid, username, password, status) "
            "VALUES (:id, :username, :password, :status)"
        ),
        {"id": user_id, "username": username, "password": PASSWORD_HASH, "status": status},
    )
    if role_id:
        db.execute(
            text("INSERT INTO user_tenants VALUES (:id, :tenant, :role)"),
            {"id": user_id, "tenant": TENANT_ID, "role": role_id},
        )
    db.commit()
    return user_id


def login(client, username, password=PASSWORD):
    return client.post("/login", json={"username": username, "password": password})


def register(client, token=None, username="new@x.org", **extra):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    body = {"username": username, "password": PASSWORD, "firstname": "New", "lastname": "User", **extra}
    return client.post("/register", json=body, headers=headers)


def user_count(db):
    return db.execute(text("SELECT count(*) FROM userapp")).scalar()


def test_register_refuses_strangers(client, db):
    assert register(client).status_code in (401, 403)
    assert register(client, "not-a-token").status_code == 401
    assert user_count(db) == 0


@pytest.mark.parametrize("role_id", [None, 1])
def test_register_refuses_members(client, db, role_id):
    add_user(db, "member@x.org", role_id=role_id)
    assert register(client, login(client, "member@x.org").json()["token"]).status_code == 403
    assert user_count(db) == 1


def test_admin_can_register_a_user_who_can_log_in(client, db):
    add_user(db, "admin@x.org", role_id=26)
    token = login(client, "admin@x.org").json()["token"]
    assert register(client, token).status_code == 201
    assert login(client, "new@x.org").json()["role"] == "member"
    duplicate = register(client, token)
    assert (duplicate.status_code, duplicate.json()["detail"]) == (400, "Username already exists")


def add_second_church(db):
    """Add another church with its own admin, and return the church's id."""
    tenant_id = str(uuid.uuid4())
    user_id = add_user(db, "admin2@x.org")
    db.execute(
        text("INSERT INTO tenant (tenantid, tenantname, slug) VALUES (:id, 'Hope', 'hope')"),
        {"id": tenant_id},
    )
    db.execute(
        text("INSERT INTO user_tenants VALUES (:user, :tenant, 26)"),
        {"user": user_id, "tenant": tenant_id},
    )
    db.commit()
    return tenant_id


def memberships(db, username):
    rows = db.execute(
        text(
            "SELECT ut.tenantid::text, ut.role_id FROM user_tenants ut "
            "JOIN userapp u USING (userid) WHERE u.username = :username"
        ),
        {"username": username},
    )
    return [tuple(row) for row in rows]


def test_new_users_join_only_the_church_of_their_admin(client, db):
    add_user(db, "admin@x.org", role_id=26)
    second_id = add_second_church(db)
    first = login(client, "admin@x.org").json()["token"]
    second = login(client, "admin2@x.org").json()["token"]

    # A church sent by the client must be ignored.
    created = register(client, first, "a@x.org", tenant_id=second_id, tenantid=second_id)
    assert (created.status_code, created.json()["tenant_name"]) == (201, "Grace")
    assert register(client, second, "b@x.org").json()["tenant_name"] == "Hope"

    assert memberships(db, "a@x.org") == [(TENANT_ID, 27)]
    assert memberships(db, "b@x.org") == [(second_id, 27)]
    data = login(client, "b@x.org").json()
    assert (data["tenant_name"], data["role"]) == ("Hope", "member")
    assert data["role_name"] == "Member"
    assert register(client, data["token"], "c@x.org").status_code == 403


def test_register_works_without_a_member_role(client, db):
    db.execute(text("DELETE FROM ref_role WHERE rolename = 'Member'"))
    db.commit()
    add_user(db, "admin@x.org", role_id=26)
    assert register(client, login(client, "admin@x.org").json()["token"]).status_code == 201
    assert memberships(db, "new@x.org") == [(TENANT_ID, None)]
    assert login(client, "new@x.org").json()["role"] == "member"


def test_admin_cannot_register_into_a_church_they_do_not_belong_to(client, db):
    user_id = add_user(db, "admin@x.org", role_id=26)
    second_id = add_second_church(db)
    token = create_token({"sub": user_id, "tid": second_id, "role": "admin"})
    assert register(client, token).status_code == 403
    assert memberships(db, "new@x.org") == []


def test_no_account_is_left_behind_when_the_church_link_fails(db):
    request = RegisterRequest(
        username="new@x.org", password=PASSWORD, firstname="New", lastname="User"
    )
    with pytest.raises(IntegrityError):
        AuthService(db).register(request, tenant_id=str(uuid.uuid4()))
    db.rollback()
    assert user_count(db) == 0


def test_role_in_token_is_not_trusted(client, db):
    user_id = add_user(db, "member@x.org")
    token = create_token({"sub": user_id, "tid": TENANT_ID, "role": "admin"})
    assert register(client, token).status_code == 403


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ("UPDATE userapp SET status = 'disabled'", 401),
        ("UPDATE user_tenants SET role_id = 1", 403),
        ("DELETE FROM userapp", 401),
    ],
)
def test_admin_loses_access_at_once(client, db, change, expected):
    add_user(db, "admin@x.org", role_id=26)
    token = login(client, "admin@x.org").json()["token"]
    db.execute(text(change))
    db.commit()
    assert register(client, token).status_code == expected
    assert client.post("/admin/invite-link", headers={"Authorization": f"Bearer {token}"}).status_code == expected


def test_login_returns_role_but_no_password(client, db):
    user_id = add_user(db, "admin@x.org", role_id=26)
    response = login(client, "Admin@X.org")
    assert response.status_code == 200
    assert "password" not in response.text
    assert "$2b$" not in response.text
    data = response.json()
    assert data["user"]["userid"] == user_id
    assert (data["role"], data["tenant_id"]) == ("admin", TENANT_ID)


def test_login_returns_names_for_the_home_screen(client, db):
    add_user(db, "pastor@x.org", role_id=1)
    db.execute(text("UPDATE userapp SET firstname = 'Ann', lastname = 'Lee'"))
    db.commit()
    data = login(client, "pastor@x.org").json()
    assert (data["user"]["firstname"], data["user"]["lastname"]) == ("Ann", "Lee")
    assert (data["tenant_name"], data["role_name"]) == ("Grace", "Pastor")


def test_login_returns_church_when_member_has_no_role(client, db):
    user_id = add_user(db, "member@x.org")
    db.execute(
        text("INSERT INTO user_tenants (userid, tenantid) VALUES (:id, :tenant)"),
        {"id": user_id, "tenant": TENANT_ID},
    )
    db.commit()
    data = login(client, "member@x.org").json()
    assert (data["tenant_name"], data["role_name"], data["role"]) == ("Grace", None, "member")


def test_login_works_without_a_church(client, db):
    add_user(db, "member@x.org")
    data = login(client, "member@x.org").json()
    assert (data["tenant_name"], data["role_name"], data["role"]) == (None, None, "member")


@pytest.mark.parametrize("status", ["disabled", "pending", "", None])
def test_inactive_accounts_cannot_log_in(client, db, status):
    add_user(db, "member@x.org", status=status)
    assert login(client, "member@x.org").status_code == 403
    assert login(client, "member@x.org", "wrong-password").status_code == 401


def test_invite_link_still_works(client, db):
    add_user(db, "admin@x.org", role_id=26)
    token = login(client, "admin@x.org").json()["token"]
    response = client.post("/admin/invite-link", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["tenant_name"] == "Grace"


def run_create_admin(monkeypatch, username, password=PASSWORD):
    monkeypatch.setattr("sys.argv", ["create_admin", "--username", username])
    monkeypatch.setattr("builtins.input", lambda _: "Name")
    monkeypatch.setattr("getpass.getpass", lambda _: password)
    return create_admin.main()


def test_create_admin_makes_a_new_admin(client, db, monkeypatch):
    assert run_create_admin(monkeypatch, "first@x.org") == 0
    assert register(client, login(client, "first@x.org").json()["token"]).status_code == 201


def test_create_admin_promotes_and_keeps_the_password(client, db, monkeypatch):
    add_user(db, "member@x.org", role_id=1)
    assert run_create_admin(monkeypatch, "member@x.org", "ignored-password") == 0
    assert login(client, "member@x.org").json()["role"] == "admin"


def test_create_admin_does_not_print_a_bad_password(client, db, monkeypatch, capsys):
    assert run_create_admin(monkeypatch, "first@x.org", "short") == 1
    output = capsys.readouterr()
    assert "password" in output.err and "short" not in output.err + output.out
    assert user_count(db) == 0
