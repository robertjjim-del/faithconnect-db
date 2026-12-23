import uuid

import pytest
from sqlalchemy import text

# `client` and `db` are fixtures; pytest finds them through these names.
from tests.test_auth_security import (  # noqa: F401
    TENANT_ID,
    add_second_church,
    add_user,
    client,
    db,
    login,
    register,
)


def auth(client, username="admin@x.org"):
    return {"Authorization": f"Bearer {login(client, username).json()['token']}"}


def add_member(db, username, first, last, role_id=None, tenant_id=TENANT_ID):
    user_id = add_user(db, username)
    db.execute(
        text("UPDATE userapp SET firstname = :first, lastname = :last WHERE userid = :id"),
        {"first": first, "last": last, "id": user_id},
    )
    db.execute(
        text("INSERT INTO user_tenants VALUES (:id, :tenant, :role)"),
        {"id": user_id, "tenant": tenant_id, "role": role_id},
    )
    db.commit()
    return user_id


@pytest.fixture
def church(client, db):
    """Grace has an admin and two members. Hope has its own admin and one member."""
    admin = add_user(db, "admin@x.org", role_id=26)
    hope = add_second_church(db)
    return {
        "admin": admin,
        "hope": hope,
        "zoe": add_member(db, "zoe@x.org", "Zoe", "adams", role_id=1),
        "bob": add_member(db, "bob@x.org", "Bob", "Brown"),
        "eve": add_member(db, "eve@x.org", "Eve", "Cole", tenant_id=hope),
        "headers": auth(client),
    }


def change(client, church, who, body):
    return client.patch(f"/admin/members/{church[who]}", json=body, headers=church["headers"])


def test_admin_sees_only_their_own_church(client, church):
    response = client.get("/admin/members", headers=church["headers"])
    assert response.status_code == 200
    assert "$2b$" not in response.text and "password" not in response.text
    members = response.json()
    assert [m["username"] for m in members] == ["zoe@x.org", "bob@x.org", "admin@x.org"]
    assert [m["role_name"] for m in members] == ["Pastor", None, "Platform Admin"]
    assert [m["is_you"] for m in members] == [False, False, True]

    other = client.get("/admin/members", headers=auth(client, "admin2@x.org")).json()
    assert {m["username"] for m in other} == {"admin2@x.org", "eve@x.org"}


def test_last_login_is_empty_until_the_first_sign_in(client, church):
    register(client, church["headers"]["Authorization"].split()[1])

    def new_member():
        members = client.get("/admin/members", headers=church["headers"]).json()
        return next(m for m in members if m["username"] == "new@x.org")

    assert new_member()["registered_at"] is not None
    assert new_member()["last_login_at"] is None
    login(client, "new@x.org")
    assert new_member()["last_login_at"] is not None


@pytest.mark.parametrize("method, path", [
    ("GET", "/admin/members"),
    ("GET", "/admin/roles"),
    ("PATCH", f"/admin/members/{uuid.uuid4()}"),
])
def test_only_admins_get_in(client, church, method, path):
    assert client.request(method, path, json={}).status_code in (401, 403)
    member = auth(client, "zoe@x.org")
    assert client.request(method, path, json={}, headers=member).status_code == 403


def test_roles_mark_which_ones_give_admin_access(client, church):
    roles = client.get("/admin/roles", headers=church["headers"]).json()
    assert [(r["role_name"], r["is_admin"]) for r in roles] == [
        ("Member", False),
        ("Pastor", False),
        ("Platform Admin", True),
    ]


def test_change_and_clear_a_role(client, church):
    changed = change(client, church, "bob", {"role_id": 1})
    assert (changed.status_code, changed.json()["role_name"]) == (200, "Pastor")
    # A status change must not touch the role.
    assert change(client, church, "bob", {"status": "active"}).json()["role_name"] == "Pastor"
    assert change(client, church, "bob", {"role_id": None}).json()["role_name"] is None


def test_deactivated_member_cannot_sign_in_until_reactivated(client, church):
    assert change(client, church, "bob", {"status": "inactive"}).json()["is_active"] is False
    assert login(client, "bob@x.org").status_code == 403
    assert change(client, church, "bob", {"status": "active"}).json()["is_active"] is True
    assert login(client, "bob@x.org").status_code == 200


def test_other_churches_members_cannot_be_changed(client, church):
    for body in ({"status": "inactive"}, {"role_id": 26}):
        assert change(client, church, "eve", body).status_code == 404
    assert login(client, "eve@x.org").json()["role"] == "member"


@pytest.mark.parametrize("who, body, expected", [
    ("admin", {"role_id": None}, 409),
    ("admin", {"status": "inactive"}, 409),
    ("bob", {"role_id": 999}, 409),
    ("bob", {"status": "deleted"}, 422),
])
def test_refused_changes(client, church, who, body, expected):
    assert change(client, church, who, body).status_code == expected


def test_shared_account_cannot_be_deactivated_by_one_church(client, db, church):
    db.execute(
        text("INSERT INTO user_tenants (userid, tenantid) VALUES (:id, :tenant)"),
        {"id": church["bob"], "tenant": church["hope"]},
    )
    db.commit()
    # The role change in the same request must be dropped too.
    response = change(client, church, "bob", {"role_id": 1, "status": "inactive"})
    assert response.status_code == 409
    assert "another church" in response.json()["detail"]
    members = client.get("/admin/members", headers=church["headers"]).json()
    bob = next(m for m in members if m["username"] == "bob@x.org")
    assert (bob["is_active"], bob["role_name"]) == (True, None)
