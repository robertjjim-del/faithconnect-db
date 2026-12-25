"""The church's own record in `party`, and the people an admin can choose from.

As in `app/services/directory.py`, the church always comes from the signed-in
user, `by` is that user, and nothing here commits.
"""

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.people import PersonChoice
from app.services.directory import _party_for_user, _user_name
from app.services.errors import RefusedError


def church_party(db: Session, tenant_id: str) -> int | None:
    """The record of the church itself. A trust can be in the same account."""
    return db.execute(
        text(
            "SELECT p.partyid FROM public.party p "
            "JOIN public.tenant t ON t.tenantid = p.tenantid "
            "JOIN public.ref_partytype k ON k.partytypeid = p.partytypeid "
            "WHERE p.tenantid = CAST(:tenant_id AS uuid) AND k.partytypename <> 'Individual' "
            "ORDER BY p.partyname = t.tenantname DESC, k.partytypename = 'Church' DESC, p.partyid "
            "LIMIT 1"
        ),
        {"tenant_id": tenant_id},
    ).scalar()


def church_party_for_change(db: Session, tenant_id: str, by: str) -> int:
    """Like `church_party`, but creates the record the first time."""
    # The lock stops two quick taps from creating the church twice.
    db.execute(
        text("SELECT 1 FROM public.tenant WHERE tenantid = CAST(:id AS uuid) FOR UPDATE"),
        {"id": tenant_id},
    )
    return church_party(db, tenant_id) or db.execute(
        text(
            "INSERT INTO public.party (partyname, partytypeid, operation_status, tenantid, createdby) "
            "SELECT t.tenantname, k.partytypeid, s.statusid, t.tenantid, CAST(:by AS uuid) "
            "FROM public.tenant t, public.ref_partytype k, public.ref_status s "
            "WHERE t.tenantid = CAST(:tenant_id AS uuid) AND k.partytypename = 'Church' "
            "AND s.status_desc = 'Active' RETURNING partyid"
        ),
        {"tenant_id": tenant_id, "by": by},
    ).scalar_one()


def people_to_choose(
    db: Session, tenant_id: str, under_18s: bool = False
) -> list[dict[str, Any]]:
    """Everyone who can be given a job or a role, A to Z.

    Left out: people waiting for approval, logins that are not active, and under
    18s unless `under_18s` is true, which is only for a job that is open to them.
    A login without a person record has `user_id` instead of `party_id`.
    """
    people = db.execute(
        text(
            """
            SELECT p.partyid AS party_id, NULL AS user_id, p.partyname AS name,
                   p.isunder18 IS TRUE AS is_under_18
            FROM public.party p
            JOIN public.ref_partytype k ON k.partytypeid = p.partytypeid
            JOIN public.ref_status s ON s.statusid = p.operation_status
            WHERE p.tenantid = CAST(:tenant_id AS uuid)
              AND k.partytypename = 'Individual' AND s.status_desc = 'Active'
              AND (:under_18s OR p.isunder18 IS NOT TRUE)
              AND NOT EXISTS (
                  SELECT 1
                  FROM public.userpartymapping m
                  JOIN public.userapp u ON u.userid = m.userid
                  LEFT JOIN public.user_tenants ut
                    ON ut.userid = m.userid AND ut.tenantid = p.tenantid
                  WHERE m.partyid = p.partyid
                    AND (ut.userid IS NULL OR lower(trim(COALESCE(u.status, ''))) <> 'active')
              )
            """
        ),
        {"tenant_id": tenant_id, "under_18s": under_18s},
    ).mappings()
    logins = db.execute(
        text(
            """
            SELECT u.userid::text AS userid, u.username, u.firstname, u.lastname
            FROM public.user_tenants ut JOIN public.userapp u ON u.userid = ut.userid
            WHERE ut.tenantid = CAST(:tenant_id AS uuid) AND lower(trim(u.status)) = 'active'
              AND NOT EXISTS (
                  SELECT 1 FROM public.userpartymapping m
                  JOIN public.party p ON p.partyid = m.partyid
                  WHERE m.userid = u.userid AND p.tenantid = ut.tenantid
              )
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings()
    found = [dict(p) for p in people] + [
        {"party_id": None, "user_id": u["userid"], "name": _user_name(u), "is_under_18": False}
        for u in logins
    ]
    return sorted(found, key=lambda p: (p["name"] or "").lower())


def chosen_person(
    db: Session, tenant_id: str, choice: PersonChoice, by: str, under_18s: bool = False
) -> int:
    """The `partyid` of the person an admin chose, created for a login that has none."""
    user_id = str(choice.user_id) if choice.user_id else None
    for person in people_to_choose(db, tenant_id, under_18s):
        if choice.party_id is not None and person["party_id"] == choice.party_id:
            return choice.party_id
        if user_id is not None and person["user_id"] == user_id:
            return _party_for_user(db, tenant_id, user_id, by)
    raise RefusedError("This person can't be chosen. Go back and choose from the list again.")
