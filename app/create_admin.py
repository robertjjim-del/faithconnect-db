"""Create an admin account, or make an existing account an admin.

POST /register only accepts requests from an admin, so the first admin of a new
database is created here. It needs the database password in `.env`, so nobody can
do this over the network.

Usage (from the project root):
    python -m app.create_admin --username you@example.com
    python -m app.create_admin --username you@example.com --tenant grace-london

`--tenant` is the church's slug or id. It can be left out when there is only one.
A new account asks for a name and password. An existing one keeps its password.
"""

import argparse
import getpass
import sys

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.repositories.user_repository import UserRepository
from app.schemas.auth import RegisterRequest
from app.services.auth_service import AuthService

ADMIN_ROLE_NAME = "Platform Admin"


def find_tenant_id(db: Session, tenant: str | None) -> str:
    """Return the id of the named church, or of the only church."""
    rows = db.execute(
        text(
            "SELECT tenantid::text AS id, tenantname FROM public.tenant "
            "WHERE CAST(:tenant AS text) IS NULL "
            "OR lower(slug) = lower(:tenant) OR tenantid::text = lower(:tenant)"
        ),
        {"tenant": tenant},
    ).mappings().all()
    if not rows:
        raise ValueError("No matching church found in the tenant table.")
    if len(rows) > 1:
        raise ValueError("There is more than one church. Choose one with --tenant.")
    return rows[0]["id"]


def grant_admin(db: Session, user_id: str, tenant_id: str) -> None:
    """Give the user the admin role in one church."""
    role_id = db.execute(
        text("SELECT roleid FROM public.ref_role WHERE rolename = :name"),
        {"name": ADMIN_ROLE_NAME},
    ).scalar()
    if role_id is None:
        raise ValueError(f"The ref_role table has no '{ADMIN_ROLE_NAME}' role.")

    db.execute(
        text(
            "INSERT INTO public.user_tenants (userid, tenantid, role_id) "
            "VALUES (CAST(:user_id AS uuid), CAST(:tenant_id AS uuid), :role_id) "
            "ON CONFLICT (userid, tenantid) DO UPDATE SET role_id = EXCLUDED.role_id, "
            # Run from the command line, so there is no signed-in user to record.
            "lastupdateddate = now(), lastupdatedby = NULL"
        ),
        {"user_id": user_id, "tenant_id": tenant_id, "role_id": role_id},
    )
    db.commit()


def prompt_new_account(username: str) -> RegisterRequest:
    """Ask for the details of a new account."""
    firstname = input("First name: ")
    lastname = input("Last name: ")
    password = getpass.getpass("Password (at least 8 characters): ")
    if password != getpass.getpass("Confirm password: "):
        raise ValueError("Passwords do not match.")
    try:
        return RegisterRequest(
            username=username,
            password=password,
            firstname=firstname,
            lastname=lastname,
        )
    except ValidationError as exc:
        # The full error would print the password, so name only the fields.
        fields = ", ".join(str(error["loc"][0]) for error in exc.errors())
        raise ValueError(f"Not valid: {fields}") from None


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or promote an admin account.")
    parser.add_argument("--username", required=True, help="Email address to log in with")
    parser.add_argument("--tenant", help="Church slug or id")
    args = parser.parse_args()

    with SessionLocal() as db:
        try:
            tenant_id = find_tenant_id(db, args.tenant)
            user = UserRepository(db).get_by_username(args.username)
            if user is None:
                user = AuthService(db).register(prompt_new_account(args.username))
            grant_admin(db, str(user.userid), tenant_id)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    print(f"{user.username} is now an admin.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
