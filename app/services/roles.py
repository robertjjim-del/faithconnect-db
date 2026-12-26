"""Tenant membership and role-resolution helpers.

What this file is:
    Read-only authorization query helper that resolves a user's tenant-scoped
    role from `public.user_tenants` and `public.ref_role`, plus the church name
    from `public.tenant`, and normalizes
    administrative role names into a canonical `"admin"` / `"member"` tier.

Why this file is placed here:
    Keeps role-normalization rules and membership SQL in one shared module so
    authentication/token issuance, invite-link authorization, and `require_admin`
    checks stay consistent without duplicating SQL.

How this is used:
    - Call `normalize_role(role_name)` to map raw DB role labels (e.g.,
      `"Platform Admin"`, `"owner"`) to `"admin"` or `"member"`.
    - Call `get_user_tenant_role(db, user_id, tenant_id)` to fetch the active
      tenant membership and normalized role for JWT claims or access checks.
"""

from typing import Any

from sqlalchemy import text

# ==============================================================================
# Role Normalization Constants
# ==============================================================================
# Case-insensitive role labels treated as elevated administrative access.
ADMIN_ROLE_NAMES = {"platform admin", "admin", "superadmin", "owner"}

# The `ref_role` entry given to every newly registered user.
MEMBER_ROLE_NAME = "Member"


def normalize_role(role_name: str | None) -> str:
    """Normalize a raw database role label into a canonical role string.

    What it does:
        Maps any label in `ADMIN_ROLE_NAMES` to `"admin"`, defaults missing/empty
        values to `"member"`, and otherwise returns the trimmed lowercase label.
    """
    if not role_name:
        return "member"
    cleaned = role_name.strip().lower()
    return "admin" if cleaned in ADMIN_ROLE_NAMES else cleaned


# ==============================================================================
# Membership & Role Queries
# ==============================================================================
def get_user_tenant_role(
    db: Any,
    user_id: str,
    tenant_id: str | None = None,
) -> dict[str, str | None]:
    """Resolve a user's tenant membership and normalized role.

    Returns:
        `{"tenant_id": ..., "tenant_name": ..., "role_name": ..., "role": ...}`.
        When no matching membership row exists, returns `role="member"` and
        `None` for both names. A membership without a role still returns its
        church, with `role="member"` and `role_name=None`.

    Maintenance note for graduates:
        - When `tenant_id` is omitted, `ORDER BY ut.tenantid LIMIT 1` picks a
          deterministic tenant row; multi-tenant users should pass an explicit
          `tenant_id` whenever switching workspaces.
        - `CAST(:tenant_id AS text)` is PostgreSQL-specific; update the query if
          you ever run integration tests against a non-Postgres dialect.
    """
    sql = text(
        """
        SELECT
            ut.tenantid::text AS tenant_id,
            t.tenantname      AS tenant_name,
            rr.rolename       AS role_name
        FROM public.user_tenants ut
        JOIN public.tenant t
          ON t.tenantid = ut.tenantid
        LEFT JOIN public.ref_role rr
          ON rr.roleid = ut.role_id
        WHERE ut.userid::text = :user_id
          AND (
              CAST(:tenant_id AS text) IS NULL
              OR ut.tenantid::text = CAST(:tenant_id AS text)
          )
        ORDER BY ut.tenantid
        LIMIT 1
        """
    )
    params = {
        "user_id": str(user_id),
        "tenant_id": str(tenant_id) if tenant_id is not None else None,
    }
    row = db.execute(sql, params).mappings().first()
    if not row:
        return {
            "tenant_id": tenant_id,
            "tenant_name": None,
            "role_name": None,
            "role": "member",
        }

    role_name = row["role_name"]
    return {
        "tenant_id": row["tenant_id"],
        "tenant_name": row["tenant_name"],
        "role_name": role_name,
        "role": normalize_role(role_name),
    }


def list_churches(db: Any, user_id: str) -> list[dict[str, str]]:
    """The churches that a login opens, A to Z."""
    return [dict(row) for row in db.execute(
        text(
            "SELECT t.tenantid::text AS tenant_id, trim(t.tenantname) AS tenant_name "
            "FROM public.user_tenants ut JOIN public.tenant t ON t.tenantid = ut.tenantid "
            "WHERE ut.userid = CAST(:user_id AS uuid) ORDER BY lower(t.tenantname), t.tenantid"
        ),
        {"user_id": str(user_id)},
    ).mappings()]
