"""The audit columns say who added and last changed each record."""

from sqlalchemy import text

from app import create_admin
from tests.test_auth_security import TENANT_ID, login, register
from tests.test_members import change, church, client, db  # noqa: F401


def audit(db, table, user_id):  # noqa: F811
    db.rollback()
    row = db.execute(
        text(
            "SELECT createdby::text, lastupdateddate, lastupdatedby::text "
            f"FROM {table} WHERE userid = :id"
        ),
        {"id": user_id},
    ).one()
    return row.createdby, row.lastupdateddate is not None, row.lastupdatedby


def test_registering_records_the_admin(client, church, db):  # noqa: F811
    response = register(client, church["headers"]["Authorization"].split()[1])
    user_id = response.json()["user"]["userid"]
    assert audit(db, "userapp", user_id) == (church["admin"], False, None)
    assert audit(db, "user_tenants", user_id) == (church["admin"], False, None)
    assert db.execute(
        text("SELECT createddate FROM user_tenants WHERE userid = :id"), {"id": user_id}
    ).scalar()


def test_member_changes_record_the_admin(client, church, db):  # noqa: F811
    assert change(client, church, "bob", {"role_id": 1}).status_code == 200
    assert audit(db, "user_tenants", church["bob"]) == (None, True, church["admin"])
    assert audit(db, "userapp", church["bob"]) == (None, False, None)

    assert change(client, church, "bob", {"status": "inactive"}).status_code == 200
    assert audit(db, "userapp", church["bob"]) == (None, True, church["admin"])


def test_signing_in_is_not_a_change(client, church, db):  # noqa: F811
    assert login(client, "zoe@x.org").status_code == 200
    assert audit(db, "userapp", church["zoe"]) == (None, False, None)


def test_command_line_admin_has_no_name(church, db):  # noqa: F811
    create_admin.grant_admin(db, church["bob"], TENANT_ID)
    assert audit(db, "user_tenants", church["bob"]) == (None, True, None)
