"""List and change the accounts that belong to one church.

Every function takes the church from the caller, which must pass the admin's own
church from `require_admin` and never a value sent by the app.
"""

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.roles import normalize_role


class MemberNotFoundError(Exception):
    """The account does not exist, or it belongs to another church."""


class MemberChangeRefusedError(Exception):
    """The change is not allowed. The message is safe to show to the admin."""


# Registration stores the same time in both columns, so equal values mean the
# member has never signed in.
MEMBER_SQL = """
    SELECT
        u.userid,
        u.username,
        u.firstname,
        u.lastname,
        ut.role_id,
        rr.rolename                                             AS role_name,
        COALESCE(lower(trim(u.status)) = 'active', false)       AS is_active,
        u.createdate                                            AS registered_at,
        NULLIF(u.lastlogindate, u.createdate)                   AS last_login_at,
        u.userid = CAST(:admin_id AS uuid)                      AS is_you
    FROM public.user_tenants ut
    JOIN public.userapp u ON u.userid = ut.userid
    LEFT JOIN public.ref_role rr ON rr.roleid = ut.role_id
    WHERE ut.tenantid = CAST(:tenant_id AS uuid)
"""


def list_members(db: Session, tenant_id: str, admin_id: str) -> list[dict[str, Any]]:
    """Return everyone in the church, A to Z by surname."""
    rows = db.execute(
        text(MEMBER_SQL + " ORDER BY lower(u.lastname), lower(u.firstname), u.username"),
        {"tenant_id": tenant_id, "admin_id": admin_id},
    )
    return [dict(row) for row in rows.mappings()]


def get_member(db: Session, tenant_id: str, admin_id: str, user_id: str) -> dict[str, Any]:
    """Return one member, or raise `MemberNotFoundError`."""
    row = (
        db.execute(
            text(MEMBER_SQL + " AND u.userid = CAST(:user_id AS uuid)"),
            {"tenant_id": tenant_id, "admin_id": admin_id, "user_id": user_id},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise MemberNotFoundError
    return dict(row)


def list_roles(db: Session) -> list[dict[str, Any]]:
    """Return the roles an admin can choose from, A to Z."""
    rows = db.execute(
        text(
            "SELECT roleid, rolename FROM public.ref_role "
            "WHERE rolename IS NOT NULL ORDER BY rolename"
        )
    )
    return [
        {
            "role_id": row.roleid,
            "role_name": row.rolename,
            "is_admin": normalize_role(row.rolename) == "admin",
        }
        for row in rows
    ]


def update_member(
    db: Session,
    tenant_id: str,
    admin_id: str,
    user_id: str,
    changes: dict[str, Any],
) -> dict[str, Any]:
    """Change a member's role and/or status, and return the updated member.

    `changes` holds only the fields to change: `role_id` and `status`.
    """
    member = get_member(db, tenant_id, admin_id, user_id)
    if member["is_you"]:
        # Otherwise a church could be left with no admin by accident.
        raise MemberChangeRefusedError("You cannot change your own role or status.")

    if "role_id" in changes:
        _set_role(db, tenant_id, admin_id, user_id, changes["role_id"])
    if changes.get("status") is not None:
        _set_status(db, tenant_id, admin_id, user_id, changes["status"])
    db.commit()
    return get_member(db, tenant_id, admin_id, user_id)


def _set_role(
    db: Session, tenant_id: str, admin_id: str, user_id: str, role_id: int | None
) -> None:
    if role_id is not None:
        known = db.execute(
            text("SELECT 1 FROM public.ref_role WHERE roleid = :role_id"),
            {"role_id": role_id},
        ).first()
        if known is None:
            raise MemberChangeRefusedError("That role does not exist.")
    db.execute(
        text(
            "UPDATE public.user_tenants SET role_id = :role_id, "
            "lastupdateddate = now(), lastupdatedby = CAST(:admin_id AS uuid) "
            "WHERE userid = CAST(:user_id AS uuid) AND tenantid = CAST(:tenant_id AS uuid)"
        ),
        {
            "role_id": role_id,
            "admin_id": admin_id,
            "user_id": user_id,
            "tenant_id": tenant_id,
        },
    )


def _set_status(
    db: Session, tenant_id: str, admin_id: str, user_id: str, status: str
) -> None:
    # The status belongs to the login, not to the church, so changing it would
    # also affect every other church the person belongs to.
    elsewhere = db.execute(
        text(
            "SELECT 1 FROM public.user_tenants "
            "WHERE userid = CAST(:user_id AS uuid) AND tenantid <> CAST(:tenant_id AS uuid)"
        ),
        {"user_id": user_id, "tenant_id": tenant_id},
    ).first()
    if elsewhere is not None:
        raise MemberChangeRefusedError(
            "This person also belongs to another church, so their account cannot be "
            "activated or deactivated here."
        )
    db.execute(
        text(
            "UPDATE public.userapp SET status = :status, "
            "lastupdateddate = now(), lastupdatedby = CAST(:admin_id AS uuid) "
            "WHERE userid = CAST(:user_id AS uuid)"
        ),
        {"status": status, "admin_id": admin_id, "user_id": user_id},
    )
