"""The family directory: families, privacy choices and family pages.

People are rows in `party`, with or without a login. These rules protect them,
and every function here keeps to them:

- Nobody is shown until `party_directorychoice.islisted` is true. It needs a
  record of who agreed and when.
- Someone under 18 is shown by first name only, on their parents' page. They
  cannot be searched for and their contact details are not stored.
- A home address is shown only when both husband and wife agreed to show it.
- Someone added by a member has the status Pending until an admin approves them.
  Until then only their family and the admins see them, and nothing changes for
  the rest of the family.
- A father, mother, brother, sister or other relative is an adult. They are in the
  family of the member who added them, and on nobody's family page.
- A member asks an admin to change or remove someone approved. What they take off
  the directory is hidden at once. Anything new is shown only after approval.
- Two adults who each have a login see each other's jobs in Family rota only when both
  agreed. Adding someone is agreeing. A husband and wife are not asked.

Every function takes the church from the caller, which must pass the church from
`require_member` or `require_admin` and never a value sent by the app.

In the functions that write, `by` is the signed-in user, for the audit columns.
"""

from datetime import date
from typing import Any, NamedTuple

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.schemas.directory import (
    Address,
    Approval,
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


ADULTS_ONLY = "Someone under 18 can only be added by their own parent."
NOT_WAITING = "This person is no longer waiting for approval."

# The links to a relative who is not a husband, wife or child, and what each is called.
# They go one way: `parent_party` is the member whose family it is.
RELATIVES = {
    "Father Of": "father", "Mother Of": "mother", "Brother Of": "brother", "Sister Of": "sister",
    "Relative Of": "other",
}
# How many of these someone can have. Any number of the others.
ONLY_ONE = ("father", "mother")

# All links read from child_party to parent_party, such as "Wife Of" and "Father Of".
# `relationname` says what a "Relative Of" is, such as "Grandmother".
LINKS_SQL = """
    SELECT r.partyrelationshipid, t.relationshiptypename AS kind, r.parent_party, r.child_party,
           r.relationname, r.isparentsharing, r.ischildsharing
    FROM public.partyrelationship r
    JOIN public.ref_relationshiptype t ON t.relationshiptypeid = r.relationshiptypeid
    WHERE t.relationshiptypename IN ('Wife Of', 'Child Of', 'Father Of', 'Mother Of',
                                     'Brother Of', 'Sister Of', 'Relative Of')
      AND (r.validtodate IS NULL OR r.validtodate >= CURRENT_DATE)
"""


class FamilyMember(NamedTuple):
    """Someone in a family. `relationship_name` is only for the relationship "other"."""

    party_id: int
    relationship: str
    relationship_name: str | None = None


# People who may be shown. Someone who has a login is left out when the login is
# not active, or no longer belongs to this church. `q` is what a member asked to
# change. It can hide something, but not show it. Someone with a login decides for
# themselves, so a request to remove them from a family does not hide them.
VISIBLE_SQL = """
    SELECT
        p.partyid,
        COALESCE(NULLIF(trim(c.directoryname), ''), p.partyname) AS name,
        p.isunder18,
        c.showmobile AND COALESCE((q.details ->> 'show_mobile')::boolean, true) AS showmobile,
        c.showemail AND COALESCE((q.details ->> 'show_email')::boolean, true) AS showemail,
        c.showaddress AND COALESCE((q.details ->> 'show_address')::boolean, true) AS showaddress
    FROM public.party p
    JOIN public.party_directorychoice c ON c.partyid = p.partyid
    JOIN public.ref_status s ON s.statusid = p.operation_status
    LEFT JOIN public.party_changerequest q ON q.partyid = p.partyid
      AND NOT EXISTS (SELECT 1 FROM public.userpartymapping m WHERE m.partyid = p.partyid)
    WHERE p.tenantid = CAST(:tenant_id AS uuid)
      AND s.status_desc = 'Active'
      AND c.islisted
      AND q.isremoval IS NOT TRUE
      AND COALESCE((q.details ->> 'is_listed')::boolean, true)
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
    spouses, children = _families(db, tenant_id, approved_only=True)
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
    spouses, children = _families(db, tenant_id, approved_only=True)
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
        # Whether someone else entered these details, and the login has not checked them yet.
        "needs_confirming": False,
        "added_by": None,
        # They registered with the QR code, so nobody else entered anything.
        "is_own_entry": False,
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
    if needs_confirming(db, party_id):
        listing |= {
            "needs_confirming": True, "added_by": _added_by(db, party_id),
            "is_own_entry": db.execute(
                text("SELECT createdby::text FROM public.party WHERE partyid = :id"),
                {"id": party_id},
            ).scalar() == str(user_id),
        }
    return listing


def needs_confirming(db: Session, party_id: int) -> bool:
    """Whether someone with a login still has to check what others chose for them."""
    return bool(db.execute(
        text("SELECT needsconfirming FROM public.party_directorychoice WHERE partyid = :id"),
        {"id": party_id},
    ).scalar())


def _added_by(db: Session, party_id: int) -> str | None:
    user = db.execute(
        text(
            "SELECT u.username, u.firstname, u.lastname FROM public.party p "
            "JOIN public.userapp u ON u.userid = p.createdby WHERE p.partyid = :id"
        ),
        {"id": party_id},
    ).mappings().first()
    return _user_name(user) if user else None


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
    members = [
        _admin_view(db, tenant_id, member) for member in _family_of(db, tenant_id, party_id)
    ]
    in_family = {member["user_id"] for member in members} | {str(user_id)}
    return {
        "name": _user_name(user),
        "party_id": party_id,
        "members": members,
        "accounts": [a for a in _accounts(db, tenant_id) if a["user_id"] not in in_family],
        "cities": _cities(db),
    }


def add_family_member(
    db: Session,
    tenant_id: str,
    admin_id: str,
    user_id: str,
    new: NewFamilyMember | LinkedFamilyMember,
) -> dict[str, Any]:
    """Add a husband, wife, child or other relative to the family of one login."""
    party_id = _party_for_user(db, tenant_id, user_id, by=admin_id)
    _add(db, tenant_id, party_id, new, by=admin_id)
    db.commit()
    return admin_family(db, tenant_id, user_id)


def update_family_member(
    db: Session, tenant_id: str, admin_id: str, party_id: int, details: FamilyMemberDetails
) -> None:
    """Change someone who has no login. People with a login change their own details."""
    _update(db, tenant_id, party_id, details, by=admin_id)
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

    Someone without a login is deleted, unless they are in another family too, because
    nothing else would lead to them.
    Someone with a login keeps it, and their own listing.
    """
    _person(db, tenant_id, party_id, lock=True)
    _remove(db, tenant_id, _party_of_user(db, tenant_id, user_id), party_id, by=admin_id)
    db.commit()


# ==============================================================================
# Family members added by a member, which an admin approves
# ==============================================================================
def my_family(db: Session, tenant_id: str, user_id: str) -> dict[str, Any]:
    """A member's own husband or wife, children and other relatives.

    Someone without a login comes with their details, because the family keeps
    these up to date for them. If a change is waiting, those are the new details.
    """
    party_id = _party_of_user(db, tenant_id, user_id)
    members = []
    for member in _family_of(db, tenant_id, party_id):
        view = _admin_view(db, tenant_id, member)
        if view["user_id"]:
            view = {
                key: view[key]
                for key in ("party_id", "relationship", "relationship_name", "name",
                            "is_under_18", "is_waiting", "request")
            } | {"has_login": True}
        else:
            change = _change_of(db, member.party_id)
            view |= (change and change["details"]) or {}
            view["has_login"] = False
        members.append(view)
    return {
        "name": _user_name(_user(db, tenant_id, user_id)),
        "is_under_18": party_id is not None and _person(db, tenant_id, party_id)["isunder18"],
        "members": members,
        "sharing": sharing(db, tenant_id, user_id),
        "cities": _cities(db),
    }


def sharing(db: Session, tenant_id: str, user_id: str) -> list[dict[str, Any]]:
    """The adults with a login that a member can share jobs with, and who agreed.

    Each is in the member's family (`relationship`), has the member in theirs
    (`has_me_as`), or both. `i_share` is empty until the member answers. `is_asked` says
    that the answer is needed. `they_share` does not tell "no" from "no answer yet".
    """
    party_id = _party_of_user(db, tenant_id, user_id)
    return [] if party_id is None else _sharing(db, tenant_id, party_id)


def share_jobs(
    db: Session, tenant_id: str, user_id: str, party_id: int, is_sharing: bool
) -> dict[str, Any]:
    """Agree or refuse to share jobs with one of `sharing`. It can be changed at any time."""
    if all(p["party_id"] != party_id for p in sharing(db, tenant_id, user_id)):
        raise PersonNotFoundError
    me = _party_of_user(db, tenant_id, user_id)
    for mine, other, answer in (
        ("parent_party", "child_party", "isparentsharing"),
        ("child_party", "parent_party", "ischildsharing"),
    ):
        db.execute(
            text(
                f"UPDATE public.partyrelationship SET {answer} = :is_sharing, "
                "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
                f"WHERE {mine} = :me AND {other} = :party_id"
            ),
            {"is_sharing": is_sharing, "by": user_id, "me": me, "party_id": party_id},
        )
    db.commit()
    return my_family(db, tenant_id, user_id)


def request_family_member(
    db: Session, tenant_id: str, user_id: str, new: NewFamilyMember
) -> dict[str, Any]:
    """Add someone to the member's own family. Nobody else sees them before an admin approves."""
    party_id = _party_for_user(db, tenant_id, user_id, by=user_id)
    if _person(db, tenant_id, party_id)["isunder18"]:
        raise DirectoryRefusedError("You are under 18. Please ask a parent to add your family.")
    if new.relationship == "child":
        new = _agreed_by_parent(new)
    if not (new.is_under_18 or new.mobile or new.email or new.has_no_contact):
        # It helps an admin to see whether this person is in the church already.
        raise DirectoryRefusedError(
            "Please enter their mobile or email, or choose “I don’t have it”."
        )
    _add(db, tenant_id, party_id, new, by=user_id, waiting=True, owner_agrees=True)
    db.commit()
    return my_family(db, tenant_id, user_id)


def change_family_member(
    db: Session, tenant_id: str, user_id: str, party_id: int, details: FamilyMemberDetails
) -> dict[str, Any]:
    """Change someone who is waiting, or ask an admin to change someone approved."""
    owner_id = _check_own_family(db, tenant_id, user_id, party_id)
    details = _agreed_by_parent(details)
    if _person(db, tenant_id, party_id, lock=True)["waiting"]:
        _update(db, tenant_id, party_id, details, by=user_id, agreed_by=owner_id)
    else:
        # A trial run, so that mistakes are shown to the member and not to the admin.
        trial = db.begin_nested()
        _update(db, tenant_id, party_id, details, by=user_id, agreed_by=owner_id)
        trial.rollback()
        _save_change(db, party_id, details, by=user_id)
    db.commit()
    return my_family(db, tenant_id, user_id)


def leave_family(db: Session, tenant_id: str, user_id: str, party_id: int) -> dict[str, Any]:
    """Take back someone who is waiting, or ask an admin to remove someone approved."""
    _check_own_family(db, tenant_id, user_id, party_id)
    if _person(db, tenant_id, party_id, lock=True)["waiting"]:
        _delete_waiting(db, party_id, by=user_id)
    else:
        _save_change(db, party_id, None, by=user_id)
    db.commit()
    return my_family(db, tenant_id, user_id)


def cancel_change(db: Session, tenant_id: str, user_id: str, party_id: int) -> dict[str, Any]:
    """Take back a change or removal that is waiting for an admin."""
    _check_own_family(db, tenant_id, user_id, party_id)
    _person(db, tenant_id, party_id, lock=True)
    _delete_change(db, party_id)
    db.commit()
    return my_family(db, tenant_id, user_id)


def family_requests(db: Session, tenant_id: str) -> dict[str, Any]:
    """Everything waiting for approval, the oldest first, and what the admin's screen needs.

    `kind` says what a member asked for: to "add" someone, to "change" their
    details to the ones in `new`, or to "remove" them from the family.
    """
    rows = db.execute(
        text(
            """
            SELECT w.partyid, w.asked_on, w.asked_by, u.username, u.firstname, u.lastname
            FROM (
                SELECT p.partyid, p.createddate AS asked_on, p.createdby AS asked_by, p.tenantid
                FROM public.party p
                JOIN public.ref_partytype t ON t.partytypeid = p.partytypeid
                JOIN public.ref_status s ON s.statusid = p.operation_status
                WHERE s.status_desc = 'Pending' AND t.partytypename = 'Individual'
                UNION ALL
                SELECT q.partyid, COALESCE(q.lastupdateddate, q.createddate), q.createdby, p.tenantid
                FROM public.party_changerequest q JOIN public.party p ON p.partyid = q.partyid
            ) w
            LEFT JOIN public.userapp u ON u.userid = w.asked_by
            WHERE w.tenantid = CAST(:tenant_id AS uuid) ORDER BY w.asked_on, w.partyid
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings().all()
    links = _links(db, tenant_id)
    accounts = _accounts(db, tenant_id)
    city_names = {city["key"]: city["name"] for city in _cities(db)}
    requests = []
    for row in rows:
        asked_by = row["asked_by"] and _party_of_user(db, tenant_id, str(row["asked_by"]))
        place = _place_in_family(links, row["partyid"], asked_by)
        if place is None:
            continue
        owner_id, member = place
        view = _admin_view(db, tenant_id, member)
        change = _change_of(db, row["partyid"])
        if change:
            view["changed_at"] = change["changed_at"]
        new = change and change["details"]
        if new and new["address"]:
            new["address"]["city_name"] = city_names.get(new["address"]["city"], "")
        requests.append({
            **view,
            "kind": "add" if change is None else "change" if new else "remove",
            "new": new,
            "family_of": _person(db, tenant_id, owner_id)["partyname"],
            "requested_by": _user_name(row) if row["username"] else None,
            "requested_on": row["asked_on"],
        })
    return {"requests": requests, "accounts": accounts}


def approve(
    db: Session, tenant_id: str, admin_id: str, party_id: int, approval: Approval
) -> None:
    """Do what a member asked for."""
    waiting = _person(db, tenant_id, party_id, lock=True)["waiting"]
    change = _change_of(db, party_id)
    if not waiting and change is None:
        raise DirectoryRefusedError(NOT_WAITING)
    changed_at = change["changed_at"] if change else db.execute(
        text("SELECT updateddate FROM public.party_directorychoice WHERE partyid = :id"),
        {"id": party_id},
    ).scalar()
    if changed_at != approval.changed_at:
        raise DirectoryRefusedError("This request has just been changed. Please look at it again.")
    if waiting:
        _approve_new(db, tenant_id, admin_id, party_id, approval)
    else:
        asked_by = _party_of_user(db, tenant_id, change["asked_by"])
        if not _is_in_family(db, tenant_id, asked_by, party_id):
            raise DirectoryRefusedError(
                "This person is no longer in the family of the member who asked. "
                "Please decline the request."
            )
        _delete_change(db, party_id)
        if change["details"]:
            details = FamilyMemberDetails(**change["details"])
            _update(db, tenant_id, party_id, details, by=admin_id, agreed_by=asked_by)
        else:
            _remove(db, tenant_id, asked_by, party_id, by=admin_id)
    db.commit()


def _approve_new(
    db: Session, tenant_id: str, admin_id: str, party_id: int, approval: Approval
) -> None:
    """Let someone into the directory, as far as they agreed to be shown.

    With a login, the login's own person takes this one's place in the family,
    and they keep choosing for themselves.
    """
    if approval.user_id is None:
        activate(db, party_id, by=admin_id)
        return
    place = _place_in_family(_links(db, tenant_id), party_id)
    if place is None:
        raise PersonNotFoundError
    owner_id, member = place
    under_18 = bool(_person(db, tenant_id, party_id)["isunder18"])
    _delete_waiting(db, party_id, by=admin_id)
    linked = LinkedFamilyMember(
        relationship=member.relationship, relationship_name=member.relationship_name,
        user_id=approval.user_id, is_under_18=under_18,
    )
    # The member who asked agreed to share jobs. This person is still asked.
    _add(db, tenant_id, owner_id, linked, by=admin_id, owner_agrees=True)


def activate(db: Session, party_id: int, by: str) -> None:
    """Approve someone who is waiting, or bring back someone who left. Does not commit."""
    db.execute(
        text(
            "UPDATE public.party SET operation_status = "
            "(SELECT statusid FROM public.ref_status WHERE status_desc = 'Active'), "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        ),
        {"id": party_id, "by": by},
    )


def decline(db: Session, tenant_id: str, admin_id: str, party_id: int) -> None:
    """Refuse a request. For a new person, what was entered about them is deleted."""
    if _person(db, tenant_id, party_id, lock=True)["waiting"]:
        _delete_waiting(db, party_id, by=admin_id)
    else:
        _delete_change(db, party_id)
    db.commit()


def _agreed_by_parent(details: FamilyMemberDetails) -> FamilyMemberDetails:
    """A parent agrees for a child by sending the form, so how and when are known."""
    if not details.is_under_18:
        return details
    return details.model_copy(update={"how_agreed": "In the app", "agreed_date": date.today()})


def _check_own_family(db: Session, tenant_id: str, user_id: str, party_id: int) -> int:
    """Check that someone is in the member's own family. Returns the member's own person."""
    owner_id = _party_of_user(db, tenant_id, user_id)
    if not _is_in_family(db, tenant_id, owner_id, party_id):
        raise PersonNotFoundError
    return owner_id


def _place_in_family(
    links: list[dict[str, Any]], party_id: int, asked_by: int | None = None
) -> tuple[int, FamilyMember] | None:
    """Whose family someone is in, and as what. Prefers the family of `asked_by`."""
    places = []
    for link in links:
        if link["child_party"] == party_id:
            relationship = {"Wife Of": "wife", "Child Of": "child", **RELATIVES}[link["kind"]]
            places.append((
                link["parent_party"], FamilyMember(party_id, relationship, link["relationname"])))
        elif link["parent_party"] == party_id and link["kind"] == "Wife Of":
            places.append((link["child_party"], FamilyMember(party_id, "husband")))
    return next((p for p in places if p[0] == asked_by), places[0] if places else None)


def _change_of(db: Session, party_id: int) -> dict[str, Any] | None:
    """The change or removal that a member asked for. A removal has no details."""
    row = db.execute(
        text(
            "SELECT details, createdby::text AS asked_by, "
            "COALESCE(lastupdateddate, createddate) AS changed_at "
            "FROM public.party_changerequest WHERE partyid = :id"
        ),
        {"id": party_id},
    ).mappings().first()
    return dict(row) if row else None


def _save_change(
    db: Session, party_id: int, details: FamilyMemberDetails | None, by: str
) -> None:
    """Keep a change, or a removal without details, until an admin decides."""
    db.execute(
        text(
            """
            INSERT INTO public.party_changerequest (partyid, isremoval, details, createdby)
            VALUES (:id, :is_removal, CAST(:details AS jsonb), CAST(:by AS uuid))
            ON CONFLICT (partyid) DO UPDATE SET
                isremoval = EXCLUDED.isremoval, details = EXCLUDED.details,
                createdby = EXCLUDED.createdby,
                lastupdateddate = now(), lastupdatedby = EXCLUDED.createdby
            """
        ),
        {
            "id": party_id, "is_removal": details is None,
            "details": details and details.model_dump_json(), "by": by,
        },
    )


def _delete_change(db: Session, party_id: int) -> None:
    deleted = db.execute(
        text("DELETE FROM public.party_changerequest WHERE partyid = :id"), {"id": party_id}
    )
    if deleted.rowcount == 0:
        raise DirectoryRefusedError(NOT_WAITING)


def _delete_waiting(db: Session, party_id: int, by: str) -> None:
    db.execute(
        text("DELETE FROM public.partyrelationship WHERE :id IN (parent_party, child_party)"),
        {"id": party_id},
    )
    _delete_person(db, party_id, by)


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
            "SELECT l.*, 'Pending' IN (sa.status_desc, sb.status_desc) AS waiting "
            f"FROM ({LINKS_SQL}) l "
            "JOIN public.party a ON a.partyid = l.parent_party "
            "JOIN public.party b ON b.partyid = l.child_party "
            "JOIN public.ref_status sa ON sa.statusid = a.operation_status "
            "JOIN public.ref_status sb ON sb.statusid = b.operation_status "
            "WHERE a.tenantid = CAST(:tenant_id AS uuid) AND b.tenantid = a.tenantid "
            "ORDER BY l.partyrelationshipid"
        ),
        {"tenant_id": tenant_id},
    )
    return [dict(row) for row in rows.mappings()]


def _families(
    db: Session, tenant_id: str, approved_only: bool = False
) -> tuple[dict[int, int], dict[int, list[int]]]:
    """Return each person's husband or wife, and each parent's children."""
    spouses: dict[int, int] = {}
    children: dict[int, list[int]] = {}
    for link in _links(db, tenant_id):
        if approved_only and link["waiting"]:
            continue
        if link["kind"] == "Wife Of":
            spouses[link["parent_party"]] = link["child_party"]
            spouses[link["child_party"]] = link["parent_party"]
        elif link["kind"] == "Child Of":
            children.setdefault(link["parent_party"], []).append(link["child_party"])
    return spouses, children


def _children_of(party_id: int | None, spouses: dict, children: dict) -> list[int]:
    """The children of a person and of their husband or wife, each once."""
    both = children.get(party_id, []) + children.get(spouses.get(party_id), [])
    return list(dict.fromkeys(both))


def _family_of(db: Session, tenant_id: str, party_id: int | None) -> list[FamilyMember]:
    """The husband or wife of a person, their children and then their other relatives."""
    spouses, children = _families(db, tenant_id)
    links = _links(db, tenant_id)
    family = [
        FamilyMember(child_id, "child") for child_id in _children_of(party_id, spouses, children)
    ]
    spouse_id = spouses.get(party_id)
    if spouse_id is not None:
        wives = {x["child_party"] for x in links if x["kind"] == "Wife Of"}
        family.insert(0, FamilyMember(spouse_id, "wife" if spouse_id in wives else "husband"))
    return family + _relatives_of(party_id, links)


def _relatives_of(party_id: int | None, links: list[dict[str, Any]]) -> list[FamilyMember]:
    """The father, mother, brothers, sisters and others that someone added, in that order."""
    order = list(RELATIVES)
    found = [x for x in links if x["parent_party"] == party_id and x["kind"] in RELATIVES]
    return [
        FamilyMember(x["child_party"], RELATIVES[x["kind"]], x["relationname"])
        for x in sorted(found, key=lambda x: order.index(x["kind"]))
    ]


def _is_in_family(db: Session, tenant_id: str, owner_id: int | None, party_id: int) -> bool:
    return any(member.party_id == party_id for member in _family_of(db, tenant_id, owner_id))


def _listed_children(party_id: int, people: dict, spouses: dict, children: dict) -> list[dict]:
    listed = [people[c] for c in _children_of(party_id, spouses, children) if c in people]
    return [{**c, "name": c["name"] if c["isunder18"] else c["name"].split()[0]} for c in listed]


def _own_young_children(db: Session, tenant_id: str, party_id: int) -> list[dict[str, Any]]:
    """The approved children under 18 that this person is a parent of."""
    rows = db.execute(
        text(
            f"""
            SELECT p.partyid, COALESCE(c.islisted, false) AS islisted,
                   COALESCE(NULLIF(trim(c.directoryname), ''), split_part(p.partyname, ' ', 1)) AS name
            FROM ({LINKS_SQL}) l
            JOIN public.party p ON p.partyid = l.child_party
            JOIN public.ref_status s ON s.statusid = p.operation_status AND s.status_desc = 'Active'
            LEFT JOIN public.party_directorychoice c ON c.partyid = p.partyid
            WHERE l.kind = 'Child Of' AND l.parent_party = :party_id AND p.isunder18
              AND p.tenantid = CAST(:tenant_id AS uuid)
            ORDER BY l.partyrelationshipid
            """
        ),
        {"party_id": party_id, "tenant_id": tenant_id},
    )
    return [dict(row) for row in rows.mappings()]


def _adults_in_family(db: Session, tenant_id: str, party_id: int) -> list[dict[str, Any]]:
    """The approved adults whose jobs this person sees, and whether each has a login.

    They are their husband or wife, the adults without a login in their family, and those
    with a login if both agreed to share jobs.
    """
    rows = db.execute(
        text(
            f"""
            SELECT p.partyid,
                   split_part(COALESCE(NULLIF(trim(c.directoryname), ''), p.partyname), ' ', 1) AS name,
                   EXISTS (
                       SELECT 1 FROM public.userpartymapping m WHERE m.partyid = p.partyid
                   ) AS has_login
            FROM ({LINKS_SQL}) l
            JOIN public.party p ON p.partyid IN (l.parent_party, l.child_party)
            JOIN public.ref_status s ON s.statusid = p.operation_status AND s.status_desc = 'Active'
            LEFT JOIN public.party_directorychoice c ON c.partyid = p.partyid
            WHERE (l.kind = 'Wife Of' AND :party_id IN (l.parent_party, l.child_party)
                   OR l.parent_party = :party_id AND NOT EXISTS (
                       SELECT 1 FROM public.userpartymapping m WHERE m.partyid = p.partyid))
              AND p.partyid <> :party_id AND p.isunder18 IS NOT TRUE
              AND p.tenantid = CAST(:tenant_id AS uuid)
            ORDER BY l.partyrelationshipid
            """
        ),
        {"party_id": party_id, "tenant_id": tenant_id},
    )
    return [
        *(dict(row) for row in rows.mappings()),
        *({"partyid": p["party_id"], "name": p["first_name"], "has_login": True}
          for p in _sharing(db, tenant_id, party_id) if p["i_share"] and p["they_share"]),
    ]


def _sharing(db: Session, tenant_id: str, party_id: int) -> list[dict[str, Any]]:
    """See `sharing`. Someone who is linked twice, once by each of the two, is there once."""
    rows = db.execute(
        text(
            f"""
            SELECT p.partyid AS party_id, p.partyname AS name,
                   COALESCE(NULLIF(trim(c.directoryname), ''), p.partyname) AS shown_name,
                   l.kind, l.relationname, l.parent_party = me.partyid AS is_mine,
                   l.isparentsharing, l.ischildsharing
            FROM ({LINKS_SQL}) l
            JOIN public.party me ON me.partyid IN (l.parent_party, l.child_party)
            JOIN public.party p ON p.partyid IN (l.parent_party, l.child_party)
                               AND p.partyid <> me.partyid AND p.tenantid = me.tenantid
            JOIN public.ref_status s ON s.statusid = p.operation_status AND s.status_desc = 'Active'
            LEFT JOIN public.party_directorychoice c ON c.partyid = p.partyid
            WHERE me.partyid = :party_id AND me.tenantid = CAST(:tenant_id AS uuid)
              AND l.kind <> 'Wife Of'
              AND me.isunder18 IS NOT TRUE AND p.isunder18 IS NOT TRUE
              AND EXISTS (SELECT 1 FROM public.userpartymapping m WHERE m.partyid = p.partyid)
              AND EXISTS (SELECT 1 FROM public.userpartymapping m WHERE m.partyid = me.partyid)
            ORDER BY lower(p.partyname), p.partyid, l.partyrelationshipid
            """
        ),
        {"party_id": party_id, "tenant_id": tenant_id},
    ).mappings()
    found: dict[int, dict[str, Any]] = {}
    for row in rows:
        person = found.setdefault(row["party_id"], {
            "party_id": row["party_id"], "name": row["name"],
            "first_name": row["shown_name"].split()[0],
            "relationship": None, "has_me_as": None, "relationship_name": None,
            "mine": [], "theirs": [],
        })
        kind = {"Child Of": "child", **RELATIVES}[row["kind"]]
        person["relationship" if row["is_mine"] else "has_me_as"] = kind
        if not row["is_mine"]:
            person["relationship_name"] = row["relationname"]
        answers = row["isparentsharing"], row["ischildsharing"]
        person["mine"].append(answers[0 if row["is_mine"] else 1])
        person["theirs"].append(answers[1 if row["is_mine"] else 0])
    for person in found.values():
        mine, theirs = (_one_answer(person.pop(key)) for key in ("mine", "theirs"))
        person |= {"i_share": mine, "they_share": theirs is True,
                   "is_asked": mine is None and theirs is not False}
    return list(found.values())


def _one_answer(answers: list[bool | None]) -> bool | None:
    """A "no" counts most, and no answer least."""
    given = [a for a in answers if a is not None]
    return all(given) if given else None


def _person(
    db: Session, tenant_id: str, party_id: int, lock: bool = False
) -> dict[str, Any]:
    row = db.execute(
        text(
            "SELECT p.partyid, p.partyname, p.isunder18, s.status_desc = 'Pending' AS waiting, "
            # An admin removed them from this church.
            "s.status_desc = 'Inactive' AS has_left "
            "FROM public.party p "
            "JOIN public.ref_partytype t ON t.partytypeid = p.partytypeid "
            "JOIN public.ref_status s ON s.statusid = p.operation_status "
            "WHERE p.partyid = :id AND p.tenantid = CAST(:tenant_id AS uuid) "
            "AND t.partytypename = 'Individual'"
            + (" FOR UPDATE OF p" if lock else "")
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


def _admin_view(db: Session, tenant_id: str, member: FamilyMember) -> dict[str, Any]:
    party_id = member.party_id
    person = _person(db, tenant_id, party_id)
    login_id = _login_of(db, party_id)
    details = _details(db, party_id)
    change = _change_of(db, party_id)
    choice = db.execute(
        text(
            "SELECT directoryname, howagreed, agreeddate, updateddate FROM public.party_directorychoice "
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
        "relationship": member.relationship,
        "relationship_name": member.relationship_name,
        "name": name,
        "first_name": first,
        "last_name": last,
        "is_under_18": bool(person["isunder18"]),
        "is_waiting": person["waiting"],
        # What a member asked for, if an admin has not decided yet.
        "request": change and ("change" if change["details"] else "remove"),
        "changed_at": choice.updateddate if choice else None,
        "how_agreed": (choice.howagreed if choice else None) or "",
        "agreed_date": choice.agreeddate if choice else None,
        **details,
    }
    if login_id:
        # Their own business: the admin only needs to know whether they are listed.
        view |= {**_no_details(), "is_listed": details["is_listed"]}
    return view


def family_login(db: Session, tenant_id: str, party_id: int) -> dict[str, str]:
    """The login through which an admin opens someone's family.

    It is their own or, for someone without a login, that of their husband,
    wife or parent, or of the member who added them as a relative.
    """
    _person(db, tenant_id, party_id)
    spouses, children = _families(db, tenant_id)
    parents = [parent for parent, kids in children.items() if party_id in kids]
    added_by = [
        x["parent_party"] for x in _links(db, tenant_id)
        if x["child_party"] == party_id and x["kind"] in RELATIVES
    ]
    for relative_id in (party_id, spouses.get(party_id), *parents, *added_by):
        login_id = relative_id and _login_of(db, relative_id)
        if login_id:
            return {"user_id": login_id}
    raise PersonNotFoundError


def _accounts(db: Session, tenant_id: str) -> list[dict[str, str]]:
    """The active logins of the church, for an admin to choose from."""
    rows = db.execute(
        text(
            "SELECT u.userid::text AS userid, u.username, u.firstname, u.lastname "
            "FROM public.user_tenants ut JOIN public.userapp u ON u.userid = ut.userid "
            "WHERE ut.tenantid = CAST(:tenant_id AS uuid) AND lower(trim(u.status)) = 'active' "
            "ORDER BY lower(u.lastname), lower(u.firstname), u.username"
        ),
        {"tenant_id": tenant_id},
    ).mappings()
    return [
        {"user_id": a["userid"], "name": _user_name(a), "username": a["username"]} for a in rows
    ]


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
        attach_login(db, party_id, user, by=by)
    return party_id


def attach_login(db: Session, party_id: int, user: dict[str, Any], by: str) -> None:
    """Make a login, as returned by `_user`, the login of a person. Does not commit."""
    db.execute(
        text(
            "INSERT INTO public.userpartymapping (userid, partyid, role_id, createdby) "
            "SELECT CAST(:user_id AS uuid), :party_id, COALESCE(CAST(:role_id AS integer), "
            "(SELECT min(roleid) FROM public.ref_role WHERE rolename = :member)), CAST(:by AS uuid)"
        ),
        {
            "user_id": user["userid"], "party_id": party_id,
            "role_id": user["role_id"], "member": MEMBER_ROLE_NAME, "by": by,
        },
    )


def _login_of(db: Session, party_id: int) -> str | None:
    return db.execute(
        text("SELECT userid::text FROM public.userpartymapping WHERE partyid = :id LIMIT 1"),
        {"id": party_id},
    ).scalar()


# ==============================================================================
# Writing. None of these commit.
# ==============================================================================
def _add(
    db: Session,
    tenant_id: str,
    party_id: int,
    new: NewFamilyMember | LinkedFamilyMember,
    by: str,
    waiting: bool = False,
    owner_agrees: bool = False,
) -> None:
    """Add someone to the family of `party_id`. `waiting` is for a member's request.

    `owner_agrees` says that `party_id` asked for it, and so agreed to share jobs.
    """
    spouses, children = _families(db, tenant_id)
    spouse_id = spouses.get(party_id)
    links = _links(db, tenant_id)
    is_child = new.relationship == "child"
    is_relative = new.relationship in RELATIVES.values()
    under_18 = is_child and new.is_under_18
    if is_relative:
        _check_relative(party_id, new, links)
    elif not is_child and spouse_id is not None:
        raise DirectoryRefusedError("There is already a husband or wife in this family.")
    if _person(db, tenant_id, party_id)["isunder18"]:
        raise DirectoryRefusedError("This person is under 18. Add them to a parent's family instead.")

    if isinstance(new, LinkedFamilyMember):
        other_id = _party_for_user(db, tenant_id, str(new.user_id), by=by)
        if other_id == party_id:
            raise DirectoryRefusedError("Choose another person's login.")
        if is_relative and (
            other_id == spouse_id or other_id in _children_of(party_id, spouses, children)
        ) or any(member.party_id == other_id for member in _relatives_of(party_id, links)):
            raise DirectoryRefusedError("This person is already in this family.")
        if is_relative and _person(db, tenant_id, other_id)["isunder18"]:
            raise DirectoryRefusedError(ADULTS_ONLY)
        has_parents = any(other_id in kids for kids in children.values())
        if is_child and (
            has_parents or party_id in children.get(other_id, []) or other_id == spouse_id
        ):
            raise DirectoryRefusedError("This person is already in a family, or in a request that is waiting.")
        if not is_child and not is_relative and (
            other_id in spouses
            or other_id in children.get(party_id, [])
            or party_id in children.get(other_id, [])
        ):
            raise DirectoryRefusedError("This person is already in a family, or in a request that is waiting.")
        has_relatives = any(
            x["kind"] in RELATIVES and other_id in (x["parent_party"], x["child_party"])
            for x in links
        )
        if under_18 and (other_id in spouses or children.get(other_id) or has_relatives):
            raise DirectoryRefusedError("This person has a family of their own, so they are an adult.")
        if under_18:
            # An earlier choice was made as an adult, so a parent has to choose again.
            db.execute(
                text("DELETE FROM public.party_directorychoice WHERE partyid = :id"),
                {"id": other_id},
            )
        _set_under_18(db, other_id, under_18, by=by)
    else:
        other_id = _new_party(
            db, tenant_id, f"{new.first_name} {new.last_name}", under_18, by=by, waiting=waiting
        )
        _save_without_login(
            db, other_id, new, under_18,
            has_spouse=not is_child and not is_relative, parent_id=party_id, by=by,
        )

    if is_relative:
        kind = next(kind for kind, name in RELATIVES.items() if name == new.relationship)
        _link(db, kind, child=other_id, parent=party_id, by=by, name=new.relationship_name
              if new.relationship == "other" else None, owner_agrees=owner_agrees)
    elif is_child:
        _link(db, "Child Of", child=other_id, parent=party_id, by=by, owner_agrees=owner_agrees)
        if spouse_id is not None:
            _link(db, "Child Of", child=other_id, parent=spouse_id, by=by)
    else:
        if new.relationship == "wife":
            _link(db, "Wife Of", child=other_id, parent=party_id, by=by)
        else:
            _link(db, "Wife Of", child=party_id, parent=other_id, by=by)
        # So that either parent can choose for the children.
        both = {*children.get(party_id, []), *children.get(other_id, [])}
        for child_id in both:
            for parent_id in (party_id, other_id):
                if child_id not in children.get(parent_id, []):
                    _link(db, "Child Of", child=child_id, parent=parent_id, by=by)


def _check_relative(
    party_id: int, new: NewFamilyMember | LinkedFamilyMember, links: list[dict[str, Any]]
) -> None:
    if new.is_under_18:
        raise DirectoryRefusedError(ADULTS_ONLY)
    if new.relationship == "other" and not new.relationship_name:
        raise DirectoryRefusedError("Please enter how they are related, such as grandmother.")
    if new.relationship in ONLY_ONE and any(
        member.relationship == new.relationship for member in _relatives_of(party_id, links)
    ):
        raise DirectoryRefusedError(f"There is already a {new.relationship} in this family.")


def _update(
    db: Session, tenant_id: str, party_id: int, details: FamilyMemberDetails, by: str,
    agreed_by: int | None = None,
) -> None:
    """`agreed_by` is the parent who agreed for a child, when it is known."""
    _person(db, tenant_id, party_id)
    if _login_of(db, party_id):
        raise DirectoryRefusedError("This person has an app login, so they choose this themselves.")
    links = _links(db, tenant_id)
    if not any(party_id in (link["parent_party"], link["child_party"]) for link in links):
        raise PersonNotFoundError
    parents = [
        x["parent_party"] for x in links if x["kind"] == "Child Of" and x["child_party"] == party_id
    ]
    if details.is_under_18 and not parents:
        raise DirectoryRefusedError("Only a child can be under 18.")
    db.execute(
        text(
            "UPDATE public.party SET partyname = :name, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        ),
        {"name": f"{details.first_name} {details.last_name}", "id": party_id, "by": by},
    )
    _set_under_18(db, party_id, details.is_under_18, by=by)
    _save_without_login(
        db, party_id, details, details.is_under_18,
        has_spouse=any(x["kind"] == "Wife Of" and party_id in (x["parent_party"], x["child_party"])
                       for x in links),
        parent_id=agreed_by or next(iter(parents), None), by=by,
    )


def _remove(
    db: Session, tenant_id: str, owner_id: int | None, party_id: int, by: str
) -> None:
    """Take someone out of the family of `owner_id`."""
    spouses, children = _families(db, tenant_id)
    if owner_id is None:
        raise PersonNotFoundError
    own_children = _children_of(owner_id, spouses, children)
    if party_id == spouses.get(owner_id):
        # The children stay with the person whose family this is.
        family = [owner_id, *own_children]
    elif party_id in own_children:
        family = [owner_id, *filter(None, [spouses.get(owner_id)])]
    elif _is_in_family(db, tenant_id, owner_id, party_id):
        family = [owner_id]
    else:
        raise PersonNotFoundError

    for link in _links(db, tenant_id):
        ends = {link["parent_party"], link["child_party"]}
        if party_id in ends and ends & set(family):
            db.execute(
                text("DELETE FROM public.partyrelationship WHERE partyrelationshipid = :id"),
                {"id": link["partyrelationshipid"]},
            )
    db.execute(
        text("DELETE FROM public.party_changerequest WHERE partyid = :id"), {"id": party_id}
    )
    # Someone can be in more than one family, such as the mother of two members.
    is_in_another = any(
        party_id in (link["parent_party"], link["child_party"]) for link in _links(db, tenant_id)
    )
    # The history of someone who was removed from the church is kept.
    has_left = _person(db, tenant_id, party_id)["has_left"]
    if _login_of(db, party_id) is None and not is_in_another and not has_left:
        _delete_person(db, party_id, by=by)


def _delete_person(db: Session, party_id: int, by: str) -> None:
    params = {"id": party_id}
    # Children this person agreed for are hidden until another parent agrees.
    db.execute(
        text(
            "UPDATE public.party_directorychoice SET islisted = false, agreedby_partyid = NULL, "
            "updateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE agreedby_partyid = :id AND partyid <> :id"
        ),
        {**params, "by": by},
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


def _new_party(
    db: Session, tenant_id: str, name: str, under_18: bool | None, by: str, waiting: bool = False
) -> int:
    return db.execute(
        text(
            "INSERT INTO public.party "
            "(partyname, partytypeid, operation_status, tenantid, isunder18, createdby) "
            "SELECT :name, t.partytypeid, s.statusid, CAST(:tenant_id AS uuid), :under_18, "
            "CAST(:by AS uuid) "
            "FROM public.ref_partytype t, public.ref_status s "
            "WHERE t.partytypename = 'Individual' AND s.status_desc = :status RETURNING partyid"
        ),
        {"status": "Pending" if waiting else "Active", "name": name, "tenant_id": tenant_id, "under_18": under_18, "by": by},
    ).scalar_one()


def _set_under_18(db: Session, party_id: int, under_18: bool, by: str) -> None:
    db.execute(
        text(
            "UPDATE public.party SET isunder18 = :under_18, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        ),
        {"under_18": under_18, "id": party_id, "by": by},
    )


def _link(
    db: Session, kind: str, child: int, parent: int, by: str, name: str | None = None,
    owner_agrees: bool = False,
) -> None:
    db.execute(
        text(
            "INSERT INTO public.partyrelationship "
            "(relationshiptypeid, parent_party, child_party, relationname, isparentsharing, "
            "validfromdate, createdby) "
            "SELECT relationshiptypeid, :parent, :child, :name, :agrees, CURRENT_DATE, "
            "CAST(:by AS uuid) "
            "FROM public.ref_relationshiptype WHERE relationshiptypename = :kind"
        ),
        {"kind": kind, "child": child, "parent": parent, "name": name, "by": by,
         "agrees": owner_agrees or None},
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
    by: str,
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
    _save_details(db, party_id, kept, by=by)
    _save_choice(
        db, party_id, kept,
        agreed_by=parent_id if under_18 else party_id,
        how=details.how_agreed or None,
        when=details.agreed_date,
        user_id=by,
        shown_name=details.first_name if under_18 else None,
    )


def _save_details(db: Session, party_id: int, details: Details, by: str) -> None:
    """Store the mobile, email and address. Rows that did not change are left alone."""
    stored = _details(db, party_id)
    for kind, value in (("Mobile", details.mobile), ("Email", details.email)):
        save_contact(db, party_id, kind, stored[kind.lower()], value, by)
    address = details.address.model_dump() if details.address else None
    old = stored["address"]
    if address == (old and {key: old[key] for key in ("line", "city", "postcode")}):
        return
    if details.address:
        _save_address(db, party_id, details.address, is_new=old is None, by=by)
    else:
        db.execute(text("DELETE FROM public.address WHERE partyid = :id"), {"id": party_id})


def save_contact(
    db: Session, party_id: int, kind: str, old_value: str | None, value: str | None, by: str
) -> None:
    """Store one contact, such as the "Mobile". An empty value deletes it."""
    if value == old_value:
        return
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
                lastupdatedby = EXCLUDED.lastupdatedby, needsconfirming = false
            """
        ),
        {
            "id": party_id, "shown_name": shown_name, "is_listed": details.is_listed,
            "show_mobile": details.show_mobile, "show_email": details.show_email,
            "show_address": details.show_address, "agreed_by": agreed_by, "when": when,
            "how": how, "user_id": user_id,
        },
    )
