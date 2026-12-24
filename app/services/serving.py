"""Who serves in which role, and the safeguarding checks for those roles.

A role here, such as Pastor or Trustee, says what someone does in the church. It
is stored in `partyroleassignment` and gives no access to the app. That comes
from `user_tenants`, which `app/services/members.py` changes.

Checks are for admins only. Do not write their details to the log.

Every function takes the church from the caller, which must pass the church from
`require_admin` and never a value sent by the app. In the functions that write,
`by` is the signed-in user, for the audit columns.
"""

from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.serving import CheckDetails, NewCheck, NewRole, RoleDates
from app.services.errors import NotFoundError, RefusedError
from app.services.people import chosen_person
from app.services.roles import MEMBER_ROLE_NAME, normalize_role

ROLES_SQL = """
    SELECT a.partyroleassignment AS id, a.partyid AS party_id, a.roleid AS role_id,
           p.partyname AS name, r.rolename AS role, a.startdate AS start, a.enddate AS end
    FROM public.partyroleassignment a
    JOIN public.party p ON p.partyid = a.partyid
    JOIN public.ref_partytype k ON k.partytypeid = p.partytypeid
    JOIN public.ref_role r ON r.roleid = a.roleid
    WHERE p.tenantid = CAST(:tenant_id AS uuid) AND k.partytypename = 'Individual'
"""


# ==============================================================================
# Roles
# ==============================================================================
def roles(db: Session, tenant_id: str) -> dict[str, Any]:
    rows = db.execute(
        text(f"{ROLES_SQL} ORDER BY lower(p.partyname), a.startdate, a.partyroleassignment"),
        {"tenant_id": tenant_id},
    ).mappings().all()
    keys = ("id", "name", "role", "start", "end")
    return {
        "now": [{key: r[key] for key in keys} for r in rows if not _has_ended(r)],
        "past": [{key: r[key] for key in keys} for r in rows if _has_ended(r)],
    }


def count_serving(db: Session, tenant_id: str) -> int:
    """How many people have a role now. Someone with two roles counts once."""
    rows = db.execute(text(ROLES_SQL), {"tenant_id": tenant_id}).mappings()
    return len({r["party_id"] for r in rows if not _has_ended(r)})


def role_options(db: Session) -> list[dict[str, Any]]:
    """The roles people can serve in, without the ones that are about using the app."""
    rows = db.execute(
        text("SELECT roleid AS id, rolename AS name FROM public.ref_role "
             "WHERE rolename IS NOT NULL ORDER BY rolename")
    ).mappings()
    return [
        dict(r) for r in rows
        if normalize_role(r["name"]) != "admin" and r["name"] != MEMBER_ROLE_NAME
    ]


def give_role(db: Session, tenant_id: str, by: str, new: NewRole) -> dict[str, Any]:
    if new.role_id not in [r["id"] for r in role_options(db)]:
        raise RefusedError("Please choose the role from the list.")
    party_id = chosen_person(db, tenant_id, new, by)
    # The lock stops two quick taps from giving the role twice.
    name = db.execute(
        text("SELECT partyname FROM public.party WHERE partyid = :id FOR UPDATE"), {"id": party_id}
    ).scalar()
    for role in db.execute(
        text(f"{ROLES_SQL} AND a.partyid = :party_id AND a.roleid = :role_id"),
        {"tenant_id": tenant_id, "party_id": party_id, "role_id": new.role_id},
    ).mappings():
        if not _has_ended(role):
            raise RefusedError(f"{name} already has the role {role['role']}.")
    db.execute(
        text(
            "INSERT INTO public.partyroleassignment (partyid, roleid, startdate, createdby) "
            "VALUES (:party_id, :role_id, :start, CAST(:by AS uuid))"
        ),
        {"party_id": party_id, "role_id": new.role_id, "start": new.start, "by": by},
    )
    db.commit()
    return roles(db, tenant_id)


def change_role_dates(
    db: Session, tenant_id: str, by: str, assignment_id: int, dates: RoleDates
) -> dict[str, Any]:
    _role(db, tenant_id, assignment_id)
    db.execute(
        text(
            "UPDATE public.partyroleassignment SET startdate = :start, enddate = :end, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE partyroleassignment = :id"
        ),
        {"start": dates.start, "end": dates.end, "by": by, "id": assignment_id},
    )
    db.commit()
    return roles(db, tenant_id)


def delete_role(db: Session, tenant_id: str, assignment_id: int) -> dict[str, Any]:
    """Delete a role that was given by mistake."""
    _role(db, tenant_id, assignment_id)
    params = {"id": assignment_id}
    if db.execute(
        text("SELECT 1 FROM public.individual_compliance WHERE partyroleassignment = :id LIMIT 1"),
        params,
    ).first():
        raise RefusedError(
            "This role has a safeguarding check, so it can't be deleted. Enter a last day instead."
        )
    db.execute(
        text("DELETE FROM public.partyroleassignment WHERE partyroleassignment = :id"), params
    )
    db.commit()
    return roles(db, tenant_id)


# ==============================================================================
# Safeguarding checks
# ==============================================================================
def checks(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    """Every check, with its status worked out from its dates."""
    rows = db.execute(
        text(
            """
            SELECT c.individualcomplianceid AS id, p.partyname AS name, r.rolename AS role,
                   a.startdate AS start, a.enddate AS end,
                   c.checktypeid AS type_id, t.checktypename AS type,
                   c.checkleveld AS level_id, l.checklevel AS level,
                   c.issuedate AS issued, c.expirydate AS expires,
                   c.issuingauthority AS authority, s.status_desc AS stored_status
            FROM public.individual_compliance c
            JOIN public.partyroleassignment a ON a.partyroleassignment = c.partyroleassignment
            JOIN public.party p ON p.partyid = c.partyid
            JOIN public.ref_role r ON r.roleid = c.roleid
            JOIN public.ref_compliancechecktype t ON t.checktypeid = c.checktypeid
            JOIN public.ref_individual_compliancecheck l ON l.checkleveld = c.checkleveld
            JOIN public.ref_status s ON s.statusid = c.statusid
            WHERE p.tenantid = CAST(:tenant_id AS uuid)
            ORDER BY lower(p.partyname), t.checktypename, c.individualcomplianceid
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings()
    found = []
    for row in map(dict, rows):
        stored = row.pop("stored_status")
        status = _status(row["issued"], row["expires"])
        # A status that someone set in the database, such as Suspended, is not hidden.
        if status != "Expired" and stored not in ("Active", "Pending", "Expired"):
            status = stored
        ended = _has_ended(row)
        found.append({
            **{key: value for key, value in row.items() if key not in ("start", "end")},
            "status": status, "role_ended": ended,
            "needs_action": status != "Active" and not ended,
        })
    return found


def check_options(db: Session, tenant_id: str) -> dict[str, Any]:
    """The choices in the form: the roles people have now, and the kinds of check."""
    types = db.execute(
        text("SELECT checktypeid AS id, checktypename AS name FROM public.ref_compliancechecktype "
             "ORDER BY checktypeid")
    ).mappings()
    levels = db.execute(
        text("SELECT checkleveld AS id, checklevel AS name "
             "FROM public.ref_individual_compliancecheck ORDER BY checkleveld")
    ).mappings()
    return {
        "roles": [
            {"id": r["id"], "name": f"{r['name']}, {r['role']}"} for r in roles(db, tenant_id)["now"]
        ],
        "types": [dict(t) for t in types],
        "levels": [dict(x) for x in levels],
    }


def add_check(db: Session, tenant_id: str, by: str, new: NewCheck) -> list[dict[str, Any]]:
    role = _role(db, tenant_id, new.role_assignment_id)
    db.execute(
        text(
            "INSERT INTO public.individual_compliance "
            "(partyroleassignment, partyid, roleid, checktypeid, checkleveld, issuedate, "
            "expirydate, statusid, issuingauthority, createdby) "
            "VALUES (:role, :party_id, :role_id, :type_id, :level_id, :issued, :expires, "
            ":status_id, :authority, CAST(:by AS uuid))"
        ),
        {
            **_check_params(db, new, by),
            "role": role["id"], "party_id": role["party_id"], "role_id": role["role_id"],
        },
    )
    db.commit()
    return checks(db, tenant_id)


def change_check(
    db: Session, tenant_id: str, by: str, check_id: int, new: CheckDetails
) -> list[dict[str, Any]]:
    _find_check(db, tenant_id, check_id)
    db.execute(
        text(
            "UPDATE public.individual_compliance SET checktypeid = :type_id, "
            "checkleveld = :level_id, issuedate = :issued, expirydate = :expires, "
            "statusid = :status_id, issuingauthority = :authority, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) WHERE individualcomplianceid = :id"
        ),
        {**_check_params(db, new, by), "id": check_id},
    )
    db.commit()
    return checks(db, tenant_id)


def delete_check(db: Session, tenant_id: str, check_id: int) -> list[dict[str, Any]]:
    _find_check(db, tenant_id, check_id)
    db.execute(
        text("DELETE FROM public.individual_compliance WHERE individualcomplianceid = :id"),
        {"id": check_id},
    )
    db.commit()
    return checks(db, tenant_id)


# ==============================================================================
# Helpers. None of these commit.
# ==============================================================================
def _has_ended(role: Any) -> bool:
    return role["end"] is not None and role["end"] < date.today()


def _status(issued: date | None, expires: date | None) -> str:
    if expires is not None and expires < date.today():
        return "Expired"
    return "Active" if issued else "Pending"


def _role(db: Session, tenant_id: str, assignment_id: int) -> dict[str, Any]:
    """One role of one person, locked so that it can't be deleted while a check is added."""
    row = db.execute(
        text(f"{ROLES_SQL} AND a.partyroleassignment = :id FOR UPDATE OF a"),
        {"tenant_id": tenant_id, "id": assignment_id},
    ).mappings().first()
    if row is None:
        raise NotFoundError("Role not found")
    return dict(row)


def _find_check(db: Session, tenant_id: str, check_id: int) -> None:
    if db.execute(
        text(
            "SELECT 1 FROM public.individual_compliance c "
            "JOIN public.party p ON p.partyid = c.partyid "
            "WHERE c.individualcomplianceid = :id AND p.tenantid = CAST(:tenant_id AS uuid)"
        ),
        {"id": check_id, "tenant_id": tenant_id},
    ).first() is None:
        raise NotFoundError("Check not found")


def _check_params(db: Session, new: CheckDetails, by: str) -> dict[str, Any]:
    known = db.execute(
        text(
            "SELECT s.statusid FROM public.ref_compliancechecktype t, "
            "public.ref_individual_compliancecheck l, public.ref_status s "
            "WHERE t.checktypeid = :type_id AND l.checkleveld = :level_id "
            "AND s.status_desc = :status"
        ),
        {
            "type_id": new.type_id, "level_id": new.level_id,
            "status": _status(new.issued, new.expires),
        },
    ).scalar()
    if known is None:
        raise RefusedError("Please choose the check and its level from the lists.")
    return {
        "type_id": new.type_id, "level_id": new.level_id, "issued": new.issued,
        "expires": new.expires, "status_id": known, "authority": new.authority or None, "by": by,
    }
