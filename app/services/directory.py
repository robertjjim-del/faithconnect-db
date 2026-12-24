"""The family directory: families, privacy choices and family pages.

People are rows in `party`, with or without a login. Three rules protect them,
and every function here keeps to them:

- Nobody is shown until `party_directorychoice.islisted` is true. It needs a
  record of who agreed and when.
- Someone under 18 is shown by first name only, on their parents' page. They
  cannot be searched for and their contact details are not stored.
- A home address is shown only when both husband and wife agreed to show it.

Every function takes the church from the caller, which must pass the church from
`require_member` or `require_admin` and never a value sent by the app.

In the functions that write, `by` is the signed-in user, for the audit columns.
"""

from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.schemas.directory import (
    Address,
    Details,
    FamilyMemberDetails,
    LinkedFamilyMember,
    ListingUpdate,
    NewFamilyMember,
)
from app.services.roles import MEMBER_ROLE_NAME


class PersonNotFoundError(Exception):
    """The person does not exist, is in another church, or is not listed."""


class DirectoryRefusedError(Exception):
    """The change is not allowed. The message is safe to show in the app."""


# "Wife Of" and "Child Of" read from child_party to parent_party.
LINKS_SQL = """
    SELECT r.partyrelationshipid, t.relationshiptypename AS kind, r.parent_party, r.child_party
    FROM public.partyrelationship r
    JOIN public.ref_relationshiptype t ON t.relationshiptypeid = r.relationshiptypeid
    WHERE t.relationshiptypename IN ('Wife Of', 'Child Of')
      AND (r.validtodate IS NULL OR r.validtodate >= CURRENT_DATE)
"""

# People who may be shown. Someone who has a login is left out when the login is
# not active, or no longer belongs to this church.
VISIBLE_SQL = """
    SELECT
        p.partyid,
        COALESCE(NULLIF(trim(c.directoryname), ''), p.partyname) AS name,
        p.isunder18, c.showmobile, c.showemail, c.showaddress
    FROM public.party p
    JOIN public.party_directorychoice c ON c.partyid = p.partyid
    WHERE p.tenantid = CAST(:tenant_id AS uuid)
      AND c.islisted
      AND (p.isunder18 = false OR (p.isunder18 AND trim(c.directoryname) <> ''))
      AND NOT EXISTS (
          SELECT 1
          FROM public.userpartymapping m
          JOIN public.userapp u ON u.userid = m.userid
          LEFT JOIN public.user_tenants ut ON ut.userid = m.userid AND ut.tenantid = p.tenantid
          WHERE m.partyid = p.partyid
            AND (ut.userid IS NULL OR lower(trim(COALESCE(u.status, ''))) <> 'active')
      )
"""


# ==============================================================================
# What members see
# ==============================================================================
def listed_adults(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    """Everyone who agreed to be listed and is 18 or over, A to Z by surname."""
    people = _visible(db, tenant_id)
    spouses, children = _families(db, tenant_id)
    found = []
    for party_id, person in people.items():
        if person["isunder18"]:
            continue
        spouse = people.get(spouses.get(party_id))
        family = [spouse["name"].split()[0]] if spouse else []
        family += [child["name"] for child in _listed_children(party_id, people, spouses, children)]
        found.append({"party_id": party_id, "name": person["name"], "family": family})
    return sorted(found, key=lambda p: (p["name"].lower().split()[-1], p["name"].lower()))


def family_page(db: Session, tenant_id: str, party_id: int) -> dict[str, Any]:
    """One listed adult, with their listed husband or wife and children."""
    people = _visible(db, tenant_id)
    person = people.get(party_id)
    if person is None or person["isunder18"]:
        raise PersonNotFoundError
    spouses, children = _families(db, tenant_id)
    spouse_id = spouses.get(party_id)
    spouse = people.get(spouse_id)
    wives = {link["child_party"] for link in _links(db, tenant_id) if link["kind"] == "Wife Of"}

    adults, addresses = [], []
    for adult in filter(None, (person, spouse)):
        details = _details(db, adult["partyid"])
        adults.append({
            "party_id": adult["partyid"],
            "name": adult["name"],
            # Without a listed husband or wife, saying which one would reveal the other.
            "relationship": None if spouse is None
            else "Wife" if adult["partyid"] in wives else "Husband",
            "mobile": details["mobile"] if adult["showmobile"] else None,
            "email": details["email"] if adult["showemail"] else None,
        })
        shown = _address_text(details["address"])
        if shown and shown not in addresses:
            addresses.append(shown)

    everyone_agreed = person["showaddress"] and (
        spouse_id is None or bool(spouse and spouse["showaddress"])
    )
    return {
        "adults": adults,
        "addresses": addresses if everyone_agreed else [],
        "children": [
            child["name"] for child in _listed_children(party_id, people, spouses, children)
        ],
    }


# ==============================================================================
# A member's own listing
# ==============================================================================
def my_listing(db: Session, tenant_id: str, user_id: str) -> dict[str, Any]:
    party_id = _party_of_user(db, tenant_id, user_id)
    user = _user(db, tenant_id, user_id)
    listing = {
        "name": _user_name(user),
        "is_under_18": None,
        "has_spouse": False,
        "children": [],
        "cities": _cities(db),
        **_no_details(),
    }
    if party_id is None:
        listing["email"] = _login_email(user)
        return listing
    person = _person(db, tenant_id, party_id)
    spouses, _ = _families(db, tenant_id)
    listing |= _details(db, party_id)
    listing |= {
        "name": person["partyname"],
        "is_under_18": person["isunder18"],
        "has_spouse": party_id in spouses,
        "children": [
            {"party_id": child["partyid"], "name": child["name"], "is_listed": child["islisted"]}
            for child in _own_young_children(db, tenant_id, party_id)
        ],
    }
    listing["email"] = listing["email"] or _login_email(user)
    return listing


def save_my_listing(
    db: Session, tenant_id: str, user_id: str, update: ListingUpdate
) -> dict[str, Any]:
    party_id = _party_for_user(db, tenant_id, user_id, by=user_id)
    person = _person(db, tenant_id, party_id)
    if person["isunder18"]:
        raise DirectoryRefusedError(
            "You are under 18, so a parent chooses this. Please ask them, or your church admin."
        )
    if person["isunder18"] is None:
        if update.is_adult:
            _set_under_18(db, party_id, False, by=user_id)
        elif update.is_listed:
            raise DirectoryRefusedError("Please confirm that you are 18 or over.")

    _check_shown_details(update, has_spouse=party_id in _families(db, tenant_id)[0])
    _save_details(db, party_id, update, by=user_id)
    _save_choice(
        db, party_id, update, agreed_by=party_id, how="In the app", when=date.today(), user_id=user_id
    )

    children = {c["partyid"]: c for c in _own_young_children(db, tenant_id, party_id)}
    for choice in update.children:
        child = children.get(choice.party_id)
        if child is None:
            raise PersonNotFoundError
        # An unchanged choice keeps its record of who agreed first.
        if child["islisted"] != choice.is_listed:
            _save_choice(
                db, choice.party_id, Details(is_listed=choice.is_listed), agreed_by=party_id,
                how="In the app", when=date.today(), user_id=user_id, shown_name=child["name"],
            )
    db.commit()
    return my_listing(db, tenant_id, user_id)


# ==============================================================================
# Families, for admins
# ==============================================================================
def admin_family(db: Session, tenant_id: str, user_id: str) -> dict[str, Any]:
    """The family of one login, and what the admin's form needs."""
    user = _user(db, tenant_id, user_id)
    party_id = _party_of_user(db, tenant_id, user_id)
    members: list[dict[str, Any]] = []
    if party_id is not None:
        links = _links(db, tenant_id)
        spouses, children = _families(db, tenant_id)
        wives = {link["child_party"] for link in links if link["kind"] == "Wife Of"}
        spouse_id = spouses.get(party_id)
        if spouse_id is not None:
            members.append(
                _admin_view(db, tenant_id, spouse_id, "wife" if spouse_id in wives else "husband")
            )
        members += [
            _admin_view(db, tenant_id, child_id, "child")
            for child_id in _children_of(party_id, spouses, children)
        ]
    in_family = {member["user_id"] for member in members} | {str(user_id)}
    accounts = db.execute(
        text(
            "SELECT u.userid::text AS userid, u.username, u.firstname, u.lastname "
            "FROM public.user_tenants ut JOIN public.userapp u ON u.userid = ut.userid "
            "WHERE ut.tenantid = CAST(:tenant_id AS uuid) AND lower(trim(u.status)) = 'active' "
            "ORDER BY lower(u.lastname), lower(u.firstname), u.username"
        ),
        {"tenant_id": tenant_id},
    ).mappings()
    return {
        "name": _user_name(user),
        "members": members,
        "accounts": [
            {"user_id": a["userid"], "name": _user_name(a), "username": a["username"]}
            for a in accounts
            if a["userid"] not in in_family
        ],
        "cities": _cities(db),
    }


def add_family_member(
    db: Session,
    tenant_id: str,
    admin_id: str,
    user_id: str,
    new: NewFamilyMember | LinkedFamilyMember,
) -> dict[str, Any]:
    """Add a husband, wife or child to the family of one login."""
    party_id = _party_for_user(db, tenant_id, user_id, by=admin_id)
    spouses, children = _families(db, tenant_id)
    spouse_id = spouses.get(party_id)
    is_child = new.relationship == "child"
    under_18 = is_child and new.is_under_18
    if not is_child and spouse_id is not None:
        raise DirectoryRefusedError("This person already has a husband or wife in the directory.")
    if _person(db, tenant_id, party_id)["isunder18"]:
        raise DirectoryRefusedError("This person is under 18. Add them to a parent's family instead.")

    if isinstance(new, LinkedFamilyMember):
        if str(new.user_id) == str(user_id):
            raise DirectoryRefusedError("Choose another person's login.")
        other_id = _party_for_user(db, tenant_id, str(new.user_id), by=admin_id)
        has_parents = any(other_id in kids for kids in children.values())
        if is_child and (
            has_parents or party_id in children.get(other_id, []) or other_id == spouse_id
        ):
            raise DirectoryRefusedError("This person is already linked to a family.")
        if not is_child and (
            other_id in spouses
            or other_id in children.get(party_id, [])
            or party_id in children.get(other_id, [])
        ):
            raise DirectoryRefusedError("This person is already linked to a family.")
        if under_18 and (other_id in spouses or children.get(other_id)):
            raise DirectoryRefusedError("This person has a family of their own, so they are an adult.")
        if under_18:
            # An earlier choice was made as an adult, so a parent has to choose again.
            db.execute(
                text("DELETE FROM public.party_directorychoice WHERE partyid = :id"),
                {"id": other_id},
            )
        _set_under_18(db, other_id, under_18, by=admin_id)
    else:
        other_id = _new_party(
            db, tenant_id, f"{new.first_name} {new.last_name}", under_18, by=admin_id
        )
        _save_without_login(
            db, other_id, new, under_18,
            has_spouse=not is_child, parent_id=party_id, admin_id=admin_id,
        )

    if is_child:
        _link(db, "Child Of", child=other_id, parent=party_id, by=admin_id)
        if spouse_id is not None:
            _link(db, "Child Of", child=other_id, parent=spouse_id, by=admin_id)
    else:
        if new.relationship == "wife":
            _link(db, "Wife Of", child=other_id, parent=party_id, by=admin_id)
        else:
            _link(db, "Wife Of", child=party_id, parent=other_id, by=admin_id)
        # So that either parent can choose for the children.
        both = {*children.get(party_id, []), *children.get(other_id, [])}
        for child_id in both:
            for parent_id in (party_id, other_id):
                if child_id not in children.get(parent_id, []):
                    _link(db, "Child Of", child=child_id, parent=parent_id, by=admin_id)
    db.commit()
    return admin_family(db, tenant_id, user_id)


def update_family_member(
    db: Session, tenant_id: str, admin_id: str, party_id: int, details: FamilyMemberDetails
) -> None:
    """Change someone who has no login. People with a login change their own details."""
    _person(db, tenant_id, party_id)
    if _login_of(db, party_id):
        raise DirectoryRefusedError("This person has an app login, so they choose this themselves.")
    links = _links(db, tenant_id)
    if not any(party_id in (link["parent_party"], link["child_party"]) for link in links):
        raise PersonNotFoundError
    parent_id = next(
        (x["parent_party"] for x in links if x["kind"] == "Child Of" and x["child_party"] == party_id),
        None,
    )
    if details.is_under_18 and parent_id is None:
        raise DirectoryRefusedError("Only a child can be under 18.")
    db.execute(
        text(
            "UPDATE public.party SET partyname = :name, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        ),
        {"name": f"{details.first_name} {details.last_name}", "id": party_id, "by": admin_id},
    )
    _set_under_18(db, party_id, details.is_under_18, by=admin_id)
    _save_without_login(
        db, party_id, details, details.is_under_18,
        has_spouse=any(x["kind"] == "Wife Of" and party_id in (x["parent_party"], x["child_party"])
                       for x in links),
        parent_id=parent_id, admin_id=admin_id,
    )
    db.commit()


def hide(db: Session, tenant_id: str, admin_id: str, party_id: int) -> None:
    """Take anyone out of the directory at once, with or without a login."""
    _person(db, tenant_id, party_id)
    db.execute(
        text(
            "UPDATE public.party_directorychoice SET islisted = false, "
            "recordedby_userid = CAST(:admin_id AS uuid), updateddate = now(), "
            "lastupdatedby = CAST(:admin_id AS uuid) WHERE partyid = :id"
        ),
        {"id": party_id, "admin_id": admin_id},
    )
    db.commit()


def remove_family_member(
    db: Session, tenant_id: str, admin_id: str, user_id: str, party_id: int
) -> None:
    """Take someone out of a family.

    Someone without a login is deleted, because nothing else would lead to them.
    Someone with a login keeps it, and their own listing.
    """
    owner_id = _party_of_user(db, tenant_id, user_id)
    spouses, children = _families(db, tenant_id)
    if owner_id is None:
        raise PersonNotFoundError
    own_children = _children_of(owner_id, spouses, children)
    if party_id == spouses.get(owner_id):
        # The children stay with the person whose family this is.
        family = [owner_id, *own_children]
    elif party_id in own_children:
        family = [owner_id, *filter(None, [spouses.get(owner_id)])]
    else:
        raise PersonNotFoundError

    for link in _links(db, tenant_id):
        ends = {link["parent_party"], link["child_party"]}
        if party_id in ends and ends & set(family):
            db.execute(
                text("DELETE FROM public.partyrelationship WHERE partyrelationshipid = :id"),
                {"id": link["partyrelationshipid"]},
            )
    if _login_of(db, party_id) is None:
        params = {"id": party_id}
        # Children this person agreed for are hidden until another parent agrees.
        db.execute(
            text(
                "UPDATE public.party_directorychoice SET islisted = false, agreedby_partyid = NULL, "
                "updateddate = now(), lastupdatedby = CAST(:by AS uuid) "
                "WHERE agreedby_partyid = :id AND partyid <> :id"
            ),
            {**params, "by": admin_id},
        )
        for table in ("party_directorychoice", "partymode_of_contact", "address", "party"):
            try:
                db.execute(text(f"DELETE FROM public.{table} WHERE partyid = :id"), params)
            except IntegrityError as exc:
                db.rollback()
                raise DirectoryRefusedError(
                    "This person is used elsewhere, such as a rota or a role, so they cannot be "
                    "removed. You can hide them from the directory instead."
                ) from exc
    db.commit()


# ==============================================================================
# Reading
# ==============================================================================
def _visible(db: Session, tenant_id: str) -> dict[int, dict[str, Any]]:
    rows = db.execute(text(VISIBLE_SQL), {"tenant_id": tenant_id}).mappings()
    return {row["partyid"]: dict(row) for row in rows if (row["name"] or "").strip()}


def _links(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    """The family links between two people of this church, oldest first."""
    rows = db.execute(
        text(
            f"SELECT l.* FROM ({LINKS_SQL}) l "
            "JOIN public.party a ON a.partyid = l.parent_party "
            "JOIN public.party b ON b.partyid = l.child_party "
            "WHERE a.tenantid = CAST(:tenant_id AS uuid) AND b.tenantid = a.tenantid "
            "ORDER BY l.partyrelationshipid"
        ),
        {"tenant_id": tenant_id},
    )
    return [dict(row) for row in rows.mappings()]


def _families(db: Session, tenant_id: str) -> tuple[dict[int, int], dict[int, list[int]]]:
    """Return each person's husband or wife, and each parent's children."""
    spouses: dict[int, int] = {}
    children: dict[int, list[int]] = {}
    for link in _links(db, tenant_id):
        if link["kind"] == "Wife Of":
            spouses[link["parent_party"]] = link["child_party"]
            spouses[link["child_party"]] = link["parent_party"]
        else:
            children.setdefault(link["parent_party"], []).append(link["child_party"])
    return spouses, children


def _children_of(party_id: int, spouses: dict, children: dict) -> list[int]:
    """The children of a person and of their husband or wife, each once."""
    both = children.get(party_id, []) + children.get(spouses.get(party_id), [])
    return list(dict.fromkeys(both))


def _listed_children(party_id: int, people: dict, spouses: dict, children: dict) -> list[dict]:
    listed = [people[c] for c in _children_of(party_id, spouses, children) if c in people]
    return [{**c, "name": c["name"] if c["isunder18"] else c["name"].split()[0]} for c in listed]


def _own_young_children(db: Session, tenant_id: str, party_id: int) -> list[dict[str, Any]]:
    """The children under 18 that this person is a parent of."""
    rows = db.execute(
        text(
            f"""
            SELECT p.partyid, COALESCE(c.islisted, false) AS islisted,
                   COALESCE(NULLIF(trim(c.directoryname), ''), split_part(p.partyname, ' ', 1)) AS name
            FROM ({LINKS_SQL}) l
            JOIN public.party p ON p.partyid = l.child_party
            LEFT JOIN public.party_directorychoice c ON c.partyid = p.partyid
            WHERE l.kind = 'Child Of' AND l.parent_party = :party_id AND p.isunder18
              AND p.tenantid = CAST(:tenant_id AS uuid)
            ORDER BY l.partyrelationshipid
            """
        ),
        {"party_id": party_id, "tenant_id": tenant_id},
    )
    return [dict(row) for row in rows.mappings()]


def _person(db: Session, tenant_id: str, party_id: int) -> dict[str, Any]:
    row = db.execute(
        text(
            "SELECT p.partyid, p.partyname, p.isunder18 FROM public.party p "
            "JOIN public.ref_partytype t ON t.partytypeid = p.partytypeid "
            "WHERE p.partyid = :id AND p.tenantid = CAST(:tenant_id AS uuid) "
            "AND t.partytypename = 'Individual'"
        ),
        {"id": party_id, "tenant_id": tenant_id},
    ).mappings().first()
    if row is None:
        raise PersonNotFoundError
    return dict(row)


def _no_details() -> dict[str, Any]:
    return {
        "mobile": None, "email": None, "address": None, "is_listed": False,
        "show_mobile": False, "show_email": False, "show_address": False,
    }


def _details(db: Session, party_id: int) -> dict[str, Any]:
    """A person's stored details and choices, whether or not members may see them."""
    details = _no_details()
    contacts = db.execute(
        text(
            "SELECT lower(t.contacttype) AS kind, m.contactvalue FROM public.partymode_of_contact m "
            "JOIN public.partycontacttype t ON t.contacttypeid = m.contacttypeid "
            "WHERE m.partyid = :id AND t.contacttype IN ('Mobile', 'Email') ORDER BY m.contactid DESC"
        ),
        {"id": party_id},
    )
    details |= {row.kind: row.contactvalue for row in contacts}
    address = db.execute(
        text(
            "SELECT a.address1, a.address2, a.pincode, a.citynamecode, a.countrycode, a.statecode, "
            "c.cityname FROM public.address a "
            "JOIN public.city_lookup c USING (citynamecode, countrycode, statecode) "
            "WHERE a.partyid = :id ORDER BY a.addressid LIMIT 1"
        ),
        {"id": party_id},
    ).first()
    if address:
        details["address"] = {
            "line": ", ".join(filter(None, (address.address1, address.address2))),
            "city": f"{address.citynamecode}|{address.countrycode}|{address.statecode}",
            "city_name": address.cityname,
            "postcode": address.pincode,
        }
    choice = db.execute(
        text(
            "SELECT islisted AS is_listed, showmobile AS show_mobile, showemail AS show_email, "
            "showaddress AS show_address FROM public.party_directorychoice WHERE partyid = :id"
        ),
        {"id": party_id},
    ).mappings().first()
    return details | dict(choice or {})


def _address_text(address: dict[str, Any] | None) -> str | None:
    if not address:
        return None
    return f"{address['line']}, {address['city_name']} {address['postcode']}"


def _admin_view(db: Session, tenant_id: str, party_id: int, relationship: str) -> dict[str, Any]:
    person = _person(db, tenant_id, party_id)
    login_id = _login_of(db, party_id)
    details = _details(db, party_id)
    choice = db.execute(
        text(
            "SELECT directoryname, howagreed, agreeddate FROM public.party_directorychoice "
            "WHERE partyid = :id"
        ),
        {"id": party_id},
    ).first()
    name = person["partyname"] or ""
    if person["isunder18"] and choice and choice.directoryname and name.startswith(choice.directoryname):
        first, last = choice.directoryname, name[len(choice.directoryname):].strip()
    else:
        first, _, last = name.rpartition(" ")
    view = {
        "party_id": party_id,
        "user_id": login_id,
        "relationship": relationship,
        "name": name,
        "first_name": first,
        "last_name": last,
        "is_under_18": bool(person["isunder18"]),
        "how_agreed": (choice.howagreed if choice else None) or "",
        "agreed_date": choice.agreeddate if choice else None,
        **details,
    }
    if login_id:
        # Their own business: the admin only needs to know whether they are listed.
        view |= {**_no_details(), "is_listed": details["is_listed"]}
    return view


def _cities(db: Session) -> list[dict[str, str]]:
    rows = db.execute(
        text(
            "SELECT citynamecode || '|' || countrycode || '|' || statecode AS key, cityname AS name "
            "FROM public.city_lookup WHERE cityname IS NOT NULL ORDER BY countrycode DESC, cityname"
        )
    )
    return [dict(row) for row in rows.mappings()]


# ==============================================================================
# Logins and people
# ==============================================================================
def _user(db: Session, tenant_id: str, user_id: str, lock: bool = False) -> dict[str, Any]:
    row = db.execute(
        text(
            "SELECT u.userid::text AS userid, u.username, u.firstname, u.lastname, ut.role_id "
            "FROM public.user_tenants ut JOIN public.userapp u ON u.userid = ut.userid "
            "WHERE ut.userid = CAST(:user_id AS uuid) AND ut.tenantid = CAST(:tenant_id AS uuid)"
            + (" FOR UPDATE OF ut" if lock else "")
        ),
        {"user_id": user_id, "tenant_id": tenant_id},
    ).mappings().first()
    if row is None:
        raise PersonNotFoundError
    return dict(row)


def _user_name(user: Any) -> str:
    names = [(user[key] or "").strip() for key in ("firstname", "lastname")]
    # The part before "@", so that a login's email address never becomes a name.
    return " ".join(filter(None, names)) or user["username"].split("@")[0]


def _login_email(user: dict[str, Any]) -> str | None:
    return user["username"] if "@" in user["username"] else None


def _party_of_user(db: Session, tenant_id: str, user_id: str) -> int | None:
    """The person behind a login in this church. Each church has its own record."""
    return db.execute(
        text(
            "SELECT p.partyid FROM public.userpartymapping m "
            "JOIN public.party p ON p.partyid = m.partyid "
            "JOIN public.ref_partytype t ON t.partytypeid = p.partytypeid "
            "WHERE m.userid = CAST(:user_id AS uuid) AND p.tenantid = CAST(:tenant_id AS uuid) "
            "AND t.partytypename = 'Individual' ORDER BY p.partyid LIMIT 1"
        ),
        {"user_id": user_id, "tenant_id": tenant_id},
    ).scalar()


def _party_for_user(db: Session, tenant_id: str, user_id: str, by: str) -> int:
    """Like `_party_of_user`, but creates the person the first time."""
    # The lock stops two quick taps from creating the person twice.
    user = _user(db, tenant_id, user_id, lock=True)
    party_id = _party_of_user(db, tenant_id, user_id)
    if party_id is None:
        party_id = _new_party(db, tenant_id, _user_name(user), under_18=None, by=by)
        db.execute(
            text(
                "INSERT INTO public.userpartymapping (userid, partyid, role_id, createdby) "
                "SELECT CAST(:user_id AS uuid), :party_id, COALESCE(CAST(:role_id AS integer), "
                "(SELECT min(roleid) FROM public.ref_role WHERE rolename = :member)), CAST(:by AS uuid)"
            ),
            {
                "user_id": user_id, "party_id": party_id,
                "role_id": user["role_id"], "member": MEMBER_ROLE_NAME, "by": by,
            },
        )
    return party_id


def _login_of(db: Session, party_id: int) -> str | None:
    return db.execute(
        text("SELECT userid::text FROM public.userpartymapping WHERE partyid = :id LIMIT 1"),
        {"id": party_id},
    ).scalar()


# ==============================================================================
# Writing. None of these commit.
# ==============================================================================
def _new_party(
    db: Session, tenant_id: str, name: str, under_18: bool | None, by: str
) -> int:
    return db.execute(
        text(
            "INSERT INTO public.party "
            "(partyname, partytypeid, operation_status, tenantid, isunder18, createdby) "
            "SELECT :name, t.partytypeid, s.statusid, CAST(:tenant_id AS uuid), :under_18, "
            "CAST(:by AS uuid) "
            "FROM public.ref_partytype t, public.ref_status s "
            "WHERE t.partytypename = 'Individual' AND s.status_desc = 'Active' RETURNING partyid"
        ),
        {"name": name, "tenant_id": tenant_id, "under_18": under_18, "by": by},
    ).scalar_one()


def _set_under_18(db: Session, party_id: int, under_18: bool, by: str) -> None:
    db.execute(
        text(
            "UPDATE public.party SET isunder18 = :under_18, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        ),
        {"under_18": under_18, "id": party_id, "by": by},
    )


def _link(db: Session, kind: str, child: int, parent: int, by: str) -> None:
    db.execute(
        text(
            "INSERT INTO public.partyrelationship "
            "(relationshiptypeid, parent_party, child_party, validfromdate, createdby) "
            "SELECT relationshiptypeid, :parent, :child, CURRENT_DATE, CAST(:by AS uuid) "
            "FROM public.ref_relationshiptype WHERE relationshiptypename = :kind"
        ),
        {"kind": kind, "child": child, "parent": parent, "by": by},
    )


def _check_shown_details(details: Details, has_spouse: bool) -> None:
    """Refuse to show something that was not entered.

    A husband or wife may leave the home address to the other one.
    """
    if not details.is_listed:
        return
    for shown, value, name in (
        (details.show_mobile, details.mobile, "mobile number"),
        (details.show_email, details.email, "email"),
        (details.show_address, details.address or has_spouse, "home address"),
    ):
        if shown and not value:
            raise DirectoryRefusedError(f"Please enter the {name}, or turn off showing it.")


def _save_without_login(
    db: Session,
    party_id: int,
    details: FamilyMemberDetails,
    under_18: bool,
    has_spouse: bool,
    parent_id: int | None,
    admin_id: str,
) -> None:
    if details.is_listed:
        if not details.how_agreed or details.agreed_date is None:
            raise DirectoryRefusedError("Please enter how and when they agreed to be listed.")
        if details.agreed_date > date.today():
            raise DirectoryRefusedError("The date they agreed cannot be in the future.")
    if under_18:
        # Nothing but the name is kept about a child.
        kept = Details(is_listed=details.is_listed)
    else:
        kept = details
        _check_shown_details(kept, has_spouse)
    _save_details(db, party_id, kept, by=admin_id)
    _save_choice(
        db, party_id, kept,
        agreed_by=parent_id if under_18 else party_id,
        how=details.how_agreed or None,
        when=details.agreed_date,
        user_id=admin_id,
        shown_name=details.first_name if under_18 else None,
    )


def _save_details(db: Session, party_id: int, details: Details, by: str) -> None:
    """Store the mobile, email and address. Rows that did not change are left alone."""
    stored = _details(db, party_id)
    for kind, value in (("Mobile", details.mobile), ("Email", details.email)):
        old_value = stored[kind.lower()]
        if value == old_value:
            continue
        of_this_kind = (
            "WHERE partyid = :id AND contacttypeid IN "
            "(SELECT contacttypeid FROM public.partycontacttype WHERE contacttype = :kind)"
        )
        if not value:
            sql = f"DELETE FROM public.partymode_of_contact {of_this_kind}"
        elif old_value:
            # Changed in place, so that it keeps who added it and when.
            sql = (
                "UPDATE public.partymode_of_contact SET contactvalue = :value, "
                f"lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) {of_this_kind}"
            )
        else:
            sql = (
                "INSERT INTO public.partymode_of_contact "
                "(partyid, contacttypeid, contactvalue, isprimary__y_n_, createdby) "
                "SELECT :id, contacttypeid, :value, true, CAST(:by AS uuid) "
                "FROM public.partycontacttype WHERE contacttype = :kind"
            )
        db.execute(text(sql), {"id": party_id, "kind": kind, "value": value, "by": by})
    address = details.address.model_dump() if details.address else None
    old = stored["address"]
    if address == (old and {key: old[key] for key in ("line", "city", "postcode")}):
        return
    if details.address:
        _save_address(db, party_id, details.address, is_new=old is None, by=by)
    else:
        db.execute(text("DELETE FROM public.address WHERE partyid = :id"), {"id": party_id})


def _save_address(
    db: Session, party_id: int, address: Address, is_new: bool, by: str
) -> None:
    city, country, state = address.city.split("|")
    params = {
        "id": party_id, "line": address.line, "postcode": address.postcode,
        "city": city, "country": country, "state": state, "by": by,
    }
    known = db.execute(
        text(
            "SELECT 1 FROM public.city_lookup "
            "WHERE citynamecode = :city AND countrycode = :country AND statecode = :state"
        ),
        params,
    ).first()
    if known is None:
        raise DirectoryRefusedError("Please choose the town or city from the list.")
    # An address needs its postcode in the lookup table, which starts almost empty.
    db.execute(
        text(
            "INSERT INTO public.pincode_lookup "
            "(pincode, statecode, citynamecode, countrycode, createdby) "
            "VALUES (:postcode, :state, :city, :country, CAST(:by AS uuid)) ON CONFLICT DO NOTHING"
        ),
        params,
    )
    if is_new:
        sql = (
            "INSERT INTO public.address "
            "(partyid, address1, pincode, statecode, citynamecode, countrycode, createdby) "
            "VALUES (:id, :line, :postcode, :state, :city, :country, CAST(:by AS uuid))"
        )
    else:
        # `line` already holds both parts of the old address, so address2 is emptied.
        sql = (
            "UPDATE public.address SET address1 = :line, address2 = NULL, pincode = :postcode, "
            "statecode = :state, citynamecode = :city, countrycode = :country, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        )
    db.execute(text(sql), params)


def _save_choice(
    db: Session,
    party_id: int,
    details: Details,
    agreed_by: int | None,
    how: str | None,
    when: date | None,
    user_id: str,
    shown_name: str | None = None,
) -> None:
    db.execute(
        text(
            """
            INSERT INTO public.party_directorychoice AS c
                (partyid, directoryname, islisted, showmobile, showemail, showaddress,
                 agreedby_partyid, agreeddate, howagreed, recordedby_userid, updateddate,
                 createdby, lastupdatedby)
            VALUES (:id, :shown_name, :is_listed, :show_mobile, :show_email, :show_address,
                    :agreed_by, :when, :how, CAST(:user_id AS uuid), now(),
                    CAST(:user_id AS uuid), CAST(:user_id AS uuid))
            ON CONFLICT (partyid) DO UPDATE SET
                directoryname = EXCLUDED.directoryname, islisted = EXCLUDED.islisted,
                showmobile = EXCLUDED.showmobile, showemail = EXCLUDED.showemail,
                showaddress = EXCLUDED.showaddress, agreedby_partyid = EXCLUDED.agreedby_partyid,
                agreeddate = EXCLUDED.agreeddate, howagreed = EXCLUDED.howagreed,
                recordedby_userid = EXCLUDED.recordedby_userid, updateddate = now(),
                lastupdatedby = EXCLUDED.lastupdatedby
            """
        ),
        {
            "id": party_id, "shown_name": shown_name, "is_listed": details.is_listed,
            "show_mobile": details.show_mobile, "show_email": details.show_email,
            "show_address": details.show_address, "agreed_by": agreed_by, "when": when,
            "how": how, "user_id": user_id,
        },
    )
