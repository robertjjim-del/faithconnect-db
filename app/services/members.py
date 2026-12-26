"""List and change the accounts that belong to one church.

Every function takes the church from the caller, which must pass the admin's own
church from `require_admin` and never a value sent by the app.
"""

from datetime import date, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.roles import get_user_tenant_role, normalize_role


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
        u.userid = CAST(:admin_id AS uuid)                      AS is_you,
        EXISTS (
            SELECT 1 FROM public.user_tenants other
            WHERE other.userid = u.userid AND other.tenantid <> ut.tenantid
        )                                                       AS in_other_church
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


def remove_member(db: Session, tenant_id: str, admin_id: str, user_id: str) -> dict[str, int]:
    """End someone's access to this church, and take them out of what is still to come.

    Only for someone who belongs to another church too. Their login, password and other
    churches stay as they are. Anyone else is deactivated instead, because a login without
    a church is of no use.

    Their record stays, with its history and family links, but is Inactive and has no
    login. If they register again, `duplicates.connect_login` brings it back.
    Returns how many coming rota jobs they no longer do.
    """
    # One at a time in each church, so that two admins cannot remove each other.
    db.execute(
        text("SELECT 1 FROM public.tenant WHERE tenantid = CAST(:id AS uuid) FOR UPDATE"),
        {"id": tenant_id},
    )
    if get_user_tenant_role(db, admin_id, tenant_id)["role"] != "admin":
        raise MemberChangeRefusedError("You are no longer an admin of this church.")
    # This lock stops two churches from removing the same person at once, which would
    # leave the login without any church.
    db.execute(
        text("SELECT 1 FROM public.userapp WHERE userid = CAST(:id AS uuid) FOR NO KEY UPDATE"),
        {"id": user_id},
    )
    member = get_member(db, tenant_id, admin_id, user_id)
    if member["is_you"]:
        # So the church always keeps at least one admin.
        raise MemberChangeRefusedError(
            "You cannot remove yourself. Please ask another admin of your church."
        )
    if not member["in_other_church"]:
        raise MemberChangeRefusedError(
            "This person belongs only to your church. Deactivate their account instead."
        )

    party_ids = db.execute(
        text(
            "SELECT p.partyid FROM public.userpartymapping m "
            "JOIN public.party p ON p.partyid = m.partyid "
            "JOIN public.ref_partytype t ON t.partytypeid = p.partytypeid "
            "WHERE m.userid = CAST(:user_id AS uuid) AND p.tenantid = CAST(:tenant_id AS uuid) "
            "AND t.partytypename = 'Individual'"
        ),
        {"user_id": user_id, "tenant_id": tenant_id},
    ).scalars().all()
    rota_jobs = sum(_retire_person(db, party_id, admin_id) for party_id in party_ids)
    params = {"user_id": user_id, "tenant_id": tenant_id}
    db.execute(
        text(
            "DELETE FROM public.userpartymapping m USING public.party p "
            "WHERE p.partyid = m.partyid AND m.userid = CAST(:user_id AS uuid) "
            "AND p.tenantid = CAST(:tenant_id AS uuid)"
        ),
        params,
    )
    db.execute(
        text(
            "DELETE FROM public.user_tenants "
            "WHERE userid = CAST(:user_id AS uuid) AND tenantid = CAST(:tenant_id AS uuid)"
        ),
        params,
    )
    db.commit()
    return {"rota_jobs": rota_jobs}


def _retire_person(db: Session, party_id: int, by: str) -> int:
    """Take a person out of the directory, the coming rotas and their roles.

    Returns how many coming jobs they were going to do.
    """
    today = date.today()
    params = {"id": party_id, "by": by, "today": today, "yesterday": today - timedelta(days=1)}
    db.execute(
        text(
            "UPDATE public.party SET operation_status = "
            "(SELECT statusid FROM public.ref_status WHERE status_desc = 'Inactive'), "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        ),
        params,
    )
    # Children they agreed for are hidden too, until another parent agrees.
    db.execute(
        text(
            "UPDATE public.party_directorychoice SET islisted = false, updateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) "
            "WHERE islisted AND :id IN (partyid, agreedby_partyid)"
        ),
        params,
    )
    db.execute(text("DELETE FROM public.party_changerequest WHERE partyid = :id"), params)
    db.execute(
        text(
            "DELETE FROM public.activityassignment_offer "
            "WHERE partyid = :id AND assignmentdate >= :today"
        ),
        params,
    )
    jobs = db.execute(
        text(
            "DELETE FROM public.activityassignment_individual "
            "WHERE partyid = :id AND assignmentdate >= :today RETURNING isaccepted"
        ),
        params,
    ).scalars().all()
    # A role that has not started, and has no safeguarding check, never took place.
    db.execute(
        text(
            "DELETE FROM public.partyroleassignment a WHERE a.partyid = :id "
            "AND a.startdate >= :today AND NOT EXISTS (SELECT 1 FROM public.individual_compliance c "
            "WHERE c.partyroleassignment = a.partyroleassignment)"
        ),
        params,
    )
    # A role counts as current on its last day, so that is yesterday.
    db.execute(
        text(
            "UPDATE public.partyroleassignment SET enddate = :yesterday, "
            "startdate = CASE WHEN startdate > :yesterday THEN :yesterday ELSE startdate END, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE partyid = :id AND (enddate IS NULL OR enddate >= :today)"
        ),
        params,
    )
    return sum(accepted is not False for accepted in jobs)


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
            "activated or deactivated here. You can remove them from your church instead."
        )
    db.execute(
        text(
            "UPDATE public.userapp SET status = :status, "
            "lastupdateddate = now(), lastupdatedby = CAST(:admin_id AS uuid) "
            "WHERE userid = CAST(:user_id AS uuid)"
        ),
        {"status": status, "admin_id": admin_id, "user_id": user_id},
    )
