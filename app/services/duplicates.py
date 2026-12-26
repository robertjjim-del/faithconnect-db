"""One person, one record: finding people who are entered twice, and joining them.

A person is a row in `party` and a login is a key attached to it, through
`userpartymapping`. Someone is entered twice when, for example, a member adds
them to their family and they get their own login later.

- The matches are worked out again on every call, so they follow every change of
  a name or contact detail. `app/services/matching.py` has the rules.
- Nothing is ever joined automatically. An admin says "same person" or
  "different person". Pairs of different people are kept in `party_notduplicate`.
- Joining moves the family, roles, checks and rota to the record that stays, and
  leaves a note in `party_merge`. It never shows more in the directory than the
  person, or whoever agreed for them, chose to show.

Every function takes the church from the caller, which must pass the church from
`require_admin` and never a value sent by the app. `by` is the signed-in admin.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.schemas.directory import Details
from app.schemas.duplicates import Merge, Pair
from app.schemas.people import PersonChoice
from app.services import directory, matching, members
from app.services.errors import NotFoundError, RefusedError
from app.services.matching import STRENGTHS, Identity

PARENT_LIMIT = 2


@dataclass(frozen=True)
class Person:
    """Someone in the church. A login that was never used may have no `party_id`."""

    party_id: int | None
    login_id: str | None
    username: str | None
    is_waiting: bool
    # An admin removed them from the church. Their record is kept.
    has_left: bool
    identity: Identity

    @property
    def key(self) -> tuple[int | None, str | None]:
        return self.party_id, None if self.party_id else self.login_id


# ==============================================================================
# Finding
# ==============================================================================
def _people(db: Session, tenant_id: str) -> list[Person]:
    """Everyone in the church: approved, waiting, or with an active login only.

    It includes people who left, for their names in a family and in case they come back.
    """
    rows = db.execute(
        text(
            """
            SELECT p.partyid, p.partyname, p.isunder18, s.status_desc = 'Pending' AS waiting,
                   s.status_desc = 'Inactive' AS has_left,
                   l.userid, l.username, a.address1, a.address2, a.pincode,
                   ARRAY(SELECT c.contactvalue FROM public.partymode_of_contact c
                         JOIN public.partycontacttype t ON t.contacttypeid = c.contacttypeid
                         WHERE c.partyid = p.partyid AND t.contacttype = 'Mobile'
                         ORDER BY c.contactid) AS mobiles,
                   ARRAY(SELECT c.contactvalue FROM public.partymode_of_contact c
                         JOIN public.partycontacttype t ON t.contacttypeid = c.contacttypeid
                         WHERE c.partyid = p.partyid AND t.contacttype = 'Email'
                         ORDER BY c.contactid) AS emails
            FROM public.party p
            JOIN public.ref_partytype k ON k.partytypeid = p.partytypeid
            JOIN public.ref_status s ON s.statusid = p.operation_status
            LEFT JOIN LATERAL (
                SELECT u.userid::text AS userid, u.username
                FROM public.userpartymapping m JOIN public.userapp u ON u.userid = m.userid
                WHERE m.partyid = p.partyid ORDER BY m.createddate, m.userid LIMIT 1
            ) l ON true
            LEFT JOIN LATERAL (
                SELECT x.address1, x.address2, x.pincode FROM public.address x
                WHERE x.partyid = p.partyid ORDER BY x.addressid LIMIT 1
            ) a ON true
            WHERE p.tenantid = CAST(:tenant_id AS uuid) AND k.partytypename = 'Individual'
              AND s.status_desc IN ('Active', 'Pending', 'Inactive')
            ORDER BY p.partyid
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings()
    people = [
        Person(
            party_id=r["partyid"], login_id=r["userid"], username=r["username"],
            is_waiting=r["waiting"], has_left=r["has_left"],
            identity=Identity(
                name=r["partyname"] or "",
                mobiles=tuple(filter(None, r["mobiles"])),
                emails=tuple(filter(None, (*r["emails"], r["username"]))),
                address=(
                    " ".join(filter(None, (r["address1"], r["address2"]))), r["pincode"] or ""
                ),
                is_under_18=r["isunder18"],
            ),
        )
        for r in rows
    ]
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
            ORDER BY u.username
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings()
    return people + [
        Person(
            party_id=None, login_id=u["userid"], username=u["username"], is_waiting=False,
            has_left=False,
            identity=Identity(name=directory._user_name(u), emails=(u["username"],)),
        )
        for u in logins
    ]


def _view(person: Person, links: list[dict[str, Any]], names: dict[int, str]) -> dict[str, Any]:
    """What an admin needs to recognise someone in a list."""
    place = directory._place_in_family(links, person.party_id) if person.party_id else None
    return {
        "party_id": person.party_id,
        # Only one id is sent back to say who was meant.
        "user_id": None if person.party_id else person.login_id,
        "name": person.identity.name,
        "username": person.username,
        "is_waiting": person.is_waiting,
        "has_left": person.has_left,
        "relationship": place and (place[1].relationship_name or place[1].relationship),
        "family_of": place and names.get(place[0]),
    }


def possible_duplicates(db: Session, tenant_id: str) -> dict[str, Any]:
    """What the admin's screen shows: pairs to check, logins on hold, and past decisions."""
    people = _people(db, tenant_id)
    links = directory._links(db, tenant_id)
    names = {p.party_id: p.identity.name for p in people if p.party_id}
    people = [p for p in people if not p.has_left]
    by_id = {p.party_id: p for p in people if p.party_id}
    decided = db.execute(
        text(
            "SELECT d.partyid, d.otherpartyid, d.createddate AS decided_on "
            "FROM public.party_notduplicate d JOIN public.party p ON p.partyid = d.partyid "
            "WHERE p.tenantid = CAST(:tenant_id AS uuid) ORDER BY d.createddate DESC"
        ),
        {"tenant_id": tenant_id},
    ).all()
    return {
        "pairs": _pairs(people, links, names, {(d.partyid, d.otherpartyid) for d in decided}),
        "logins": [dict(r) for r in _login_requests(db, tenant_id)],
        "decided": [
            {
                "a": _view(by_id[d.partyid], links, names),
                "b": _view(by_id[d.otherpartyid], links, names),
                "decided_on": d.decided_on,
            }
            for d in decided if d.partyid in by_id and d.otherpartyid in by_id
        ],
    }


def _pairs(
    people: list[Person], links: list[dict[str, Any]], names: dict[int, str],
    decided: set[tuple[int, int]],
) -> list[dict[str, Any]]:
    # A father and his son, or a husband and wife, are two people for certain.
    settled = decided | {
        tuple(sorted((link["parent_party"], link["child_party"]))) for link in links
    }
    found = []
    for i, j, match in matching.pairs([p.identity for p in people]):
        a, b = people[i], people[j]
        if a.party_id and b.party_id and tuple(sorted((a.party_id, b.party_id))) in settled:
            continue
        found.append({
            "a": _view(a, links, names), "b": _view(b, links, names),
            "strength": match.strength, "reasons": match.reasons,
        })
    return sorted(found, key=lambda p: (STRENGTHS.index(p["strength"]), p["a"]["name"].lower()))


def _current_pairs(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    return possible_duplicates(db, tenant_id)["pairs"]


def count_to_check(db: Session, tenant_id: str) -> int:
    found = possible_duplicates(db, tenant_id)
    return len(found["pairs"]) + len(found["logins"])


def pairs_with(db: Session, tenant_id: str, people: list[PersonChoice]) -> list[dict[str, Any]]:
    """The pairs to check that include one of these people, who is then `a`."""
    wanted = {(p.party_id, p.user_id and str(p.user_id)) for p in people}
    found = []
    for pair in _current_pairs(db, tenant_id):
        a, b = ((pair[side]["party_id"], pair[side]["user_id"]) for side in ("a", "b"))
        if a in wanted:
            found.append(pair)
        elif b in wanted:
            found.append({**pair, "a": pair["b"], "b": pair["a"]})
    return found


def add_to_requests(db: Session, tenant_id: str, found: dict[str, Any]) -> dict[str, Any]:
    """Add the possible duplicates of each new person to `directory.family_requests`."""
    waiting = [r["party_id"] for r in found["requests"] if r["kind"] == "add"]
    pairs = (
        pairs_with(db, tenant_id, [PersonChoice(party_id=i) for i in waiting]) if waiting else []
    )
    logins = {a["username"]: a["user_id"] for a in found["accounts"]}
    for request in found["requests"]:
        request["duplicates"] = [p for p in pairs if p["a"]["party_id"] == request["party_id"]]
        # The login that this person has already, if that is very likely.
        request["suggested_user_id"] = next(
            (
                logins[p["b"]["username"]] for p in request["duplicates"]
                if p["strength"] == "very_likely" and p["b"]["username"] in logins
            ),
            None,
        )
    return found


def matches_for_new(db: Session, tenant_id: str, new: Identity) -> list[dict[str, Any]]:
    """Everyone who may be the person that a login is made for, the likeliest first.

    This includes people with another name but the same contact detail, who are
    probably family.
    """
    return matches_for_many(db, tenant_id, [new])[0]


def matches_for_many(
    db: Session, tenant_id: str, everyone: list[Identity]
) -> list[list[dict[str, Any]]]:
    """`matches_for_new` for several people, reading the church only once."""
    if not everyone:
        return []
    people = _people(db, tenant_id)
    links = directory._links(db, tenant_id)
    names = {p.party_id: p.identity.name for p in people if p.party_id}
    return [_matches(new, people, links, names) for new in everyone]


def _matches(
    new: Identity, people: list[Person], links: list[dict[str, Any]], names: dict[int, str]
) -> list[dict[str, Any]]:
    found = []
    for person in people:
        match = matching.compare(new, person.identity)
        if match:
            found.append({
                **_view(person, links, names),
                "strength": match.strength, "reasons": match.reasons,
                "mobile": next(iter(person.identity.mobiles), None),
                "email": next(iter(person.identity.emails), None),
            })
    return sorted(found, key=lambda m: (STRENGTHS.index(m["strength"]), m["name"].lower()))


# ==============================================================================
# Logins that wait for a decision
# ==============================================================================
def _login_requests(db: Session, tenant_id: str) -> list[Any]:
    """Those an admin entered. People who registered themselves are in `signups.py`."""
    return db.execute(
        text(
            "SELECT requestid AS request_id, username, firstname, lastname, mobile, "
            "createddate AS asked_on FROM public.userapp_request "
            "WHERE tenantid = CAST(:tenant_id AS uuid) AND password IS NULL "
            "ORDER BY createddate, requestid"
        ),
        {"tenant_id": tenant_id},
    ).mappings().all()


def drop_login_request(db: Session, tenant_id: str, request_id: int) -> None:
    deleted = db.execute(
        text(
            "DELETE FROM public.userapp_request "
            "WHERE requestid = :id AND tenantid = CAST(:tenant_id AS uuid)"
        ),
        {"id": request_id, "tenant_id": tenant_id},
    )
    if deleted.rowcount == 0:
        raise NotFoundError("This login is no longer waiting")
    db.commit()


# ==============================================================================
# One person's record
# ==============================================================================
def people_without_login(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    """Approved people who cannot sign in, A to Z."""
    people = _people(db, tenant_id)
    links = directory._links(db, tenant_id)
    names = {p.party_id: p.identity.name for p in people if p.party_id}
    found = [
        _view(p, links, names) for p in people
        if not (p.login_id or p.is_waiting or p.has_left)
    ]
    return sorted(found, key=lambda p: p["name"].lower())


def record(db: Session, tenant_id: str, party_id: int) -> dict[str, Any]:
    """Who someone is in this church, how they sign in, and what was merged into it."""
    person = directory._person(db, tenant_id, party_id)
    side = _side(db, tenant_id, party_id)
    listed = directory._details(db, party_id)["is_listed"]
    rows = db.execute(
        text(
            "SELECT g.mergedname AS name, g.createddate AS merged_on, "
            "u.username, u.firstname, u.lastname FROM public.party_merge g "
            "LEFT JOIN public.userapp u ON u.userid = g.createdby "
            "WHERE g.partyid = :id ORDER BY g.mergeid DESC"
        ),
        {"id": party_id},
    ).mappings()
    return {
        "party_id": party_id,
        "name": person["partyname"],
        "username": side["username"],
        # Suggested for an invitation. It may belong to someone else in the family.
        "email": side["email"],
        "is_waiting": person["waiting"],
        "is_listed": listed,
        "needs_confirming": bool(side["username"]) and directory.needs_confirming(db, party_id),
        "family": side["family"],
        "roles": side["roles"],
        "next_rota": db.execute(
            text(
                "SELECT min(assignmentdate) FROM public.activityassignment_individual "
                "WHERE partyid = :id AND assignmentdate >= CURRENT_DATE"
            ),
            {"id": party_id},
        ).scalar(),
        "merges": [
            {
                "name": r["name"], "merged_on": r["merged_on"],
                "merged_by": directory._user_name(r) if r["username"] else None,
            }
            for r in rows
        ],
    }


def member_record(db: Session, tenant_id: str, user_id: str) -> dict[str, Any]:
    """Like `record`, for a login."""
    party_id = directory._party_of_user(db, tenant_id, user_id)
    if party_id is None:
        raise NotFoundError(
            "This member has no person record yet. It is made when it is first needed."
        )
    return record(db, tenant_id, party_id)


# ==============================================================================
# Comparing
# ==============================================================================
def _find(db: Session, tenant_id: str, choice: PersonChoice) -> tuple[int | None, str | None]:
    """The record and the login of a chosen person."""
    if choice.party_id is not None:
        directory._person(db, tenant_id, choice.party_id)
        return choice.party_id, directory._login_of(db, choice.party_id)
    user_id = str(choice.user_id)
    directory._user(db, tenant_id, user_id)
    return directory._party_of_user(db, tenant_id, user_id), user_id


def compare(db: Session, tenant_id: str, pair: Pair) -> dict[str, Any]:
    """Two people side by side. Send the `version` back to merge them."""
    a, b = (_find(db, tenant_id, choice) for choice in (pair.a, pair.b))
    if a == b:
        raise RefusedError("These are already the same record.")
    sides = [
        _side(db, tenant_id, party_id, login_id) for party_id, login_id in (a, b)
    ]
    version = hashlib.sha256(json.dumps(sides, default=str).encode()).hexdigest()
    return {"a": sides[0], "b": sides[1], "version": version}


def _side(
    db: Session, tenant_id: str, party_id: int | None, login_id: str | None = None
) -> dict[str, Any]:
    login_id = login_id or (party_id and directory._login_of(db, party_id))
    user = db.execute(
        text(
            "SELECT username, firstname, lastname, "
            "COALESCE(lower(trim(status)) = 'active', false) AS is_active "
            "FROM public.userapp WHERE userid = CAST(:id AS uuid)"
        ),
        {"id": login_id},
    ).mappings().first() if login_id else None
    side = {
        "party_id": party_id,
        "user_id": None if party_id else login_id,
        "username": user and user["username"],
        "login_is_active": bool(user and user["is_active"]),
        "name": "", "mobile": None, "email": None, "address": None, "is_under_18": None,
        "is_waiting": False, "family": [], "roles": [], "checks": 0, "rota": 0,
    }
    if party_id is None:
        return side | {"name": directory._user_name(user), "email": directory._login_email(user)}
    person = directory._person(db, tenant_id, party_id)
    details = directory._details(db, party_id)
    counts = db.execute(
        text(
            "SELECT (SELECT count(*) FROM public.individual_compliance "
            "WHERE partyid = :id) AS checks, "
            "(SELECT count(*) FROM public.activityassignment_individual "
            "WHERE partyid = :id) AS rota"
        ),
        {"id": party_id},
    ).one()
    roles = db.execute(
        text(
            "SELECT DISTINCT r.rolename FROM public.partyroleassignment a "
            "JOIN public.ref_role r ON r.roleid = a.roleid WHERE a.partyid = :id "
            "AND (a.enddate IS NULL OR a.enddate >= CURRENT_DATE) ORDER BY 1"
        ),
        {"id": party_id},
    ).scalars()
    return side | {
        "name": person["partyname"] or "",
        "mobile": details["mobile"],
        "email": details["email"] or (directory._login_email(user) if user else None),
        "address": directory._address_text(details["address"]),
        "is_under_18": person["isunder18"],
        "is_waiting": person["waiting"],
        "family": _family_lines(db, tenant_id, party_id),
        "roles": list(roles), "checks": counts.checks, "rota": counts.rota,
    }


def _family_lines(db: Session, tenant_id: str, party_id: int) -> list[str]:
    """Such as "Husband of Rini Sample" and "Parent of Anu Sample"."""
    lines = []
    for link in directory._links(db, tenant_id):
        is_child_end = link["child_party"] == party_id
        if not is_child_end and link["parent_party"] != party_id:
            continue
        other = link["parent_party"] if is_child_end else link["child_party"]
        what = (link["relationname"] or directory.RELATIVES[link["kind"]].capitalize()
                if is_child_end else "Relative") if link["kind"] in directory.RELATIVES else {
            ("Wife Of", True): "Wife", ("Wife Of", False): "Husband",
            ("Child Of", True): "Child", ("Child Of", False): "Parent",
        }[link["kind"], is_child_end]
        lines.append(f"{what} of {directory._person(db, tenant_id, other)['partyname']}")
    return lines


# ==============================================================================
# Deciding
# ==============================================================================
def mark_different(db: Session, tenant_id: str, by: str, pair: Pair) -> None:
    """Remember that these are two people, so that nobody is asked again."""
    a, b = (_record_of(db, tenant_id, choice, by) for choice in (pair.a, pair.b))
    keep_apart(db, by, a, [b])
    db.commit()


def _record_of(db: Session, tenant_id: str, choice: PersonChoice, by: str) -> int:
    """The person record, created for a login that has none. Does not commit."""
    party_id, login_id = _find(db, tenant_id, choice)
    return party_id or directory._party_for_user(db, tenant_id, login_id, by=by)


def keep_apart(db: Session, by: str, party_id: int, others: list[int]) -> None:
    """Does not commit."""
    if party_id in others:
        raise RefusedError("These are already the same record.")
    for other_id in others:
        low, high = sorted((party_id, other_id))
        db.execute(
            text(
                "INSERT INTO public.party_notduplicate (partyid, otherpartyid, createdby) "
                "VALUES (:low, :high, CAST(:by AS uuid)) ON CONFLICT DO NOTHING"
            ),
            {"low": low, "high": high, "by": by},
        )


def connect_login(
    db: Session, tenant_id: str, party_id: int, user_id: str, mobile: str | None, by: str
) -> None:
    """Give a person who has no login their login. Does not commit.

    What someone else chose for them stays as it is until they check it. If they
    were waiting for approval, or had been removed from the church, this lets them in,
    because the admin has just confirmed who they are.
    """
    person = directory._person(db, tenant_id, party_id, lock=True)
    if directory._login_of(db, party_id):
        raise RefusedError(f"{person['partyname']} already has an app login.")
    directory.attach_login(db, party_id, directory._user(db, tenant_id, user_id, lock=True), by=by)
    if person["waiting"] or person["has_left"]:
        directory.activate(db, party_id, by=by)
    # They change their own details from now on. A request to remove them stays.
    db.execute(
        text("DELETE FROM public.party_changerequest WHERE partyid = :id AND NOT isremoval"),
        {"id": party_id},
    )
    if person["isunder18"]:
        return  # A parent chooses for them, with or without a login.
    if mobile and directory._details(db, party_id)["mobile"] is None:
        directory.save_contact(db, party_id, "Mobile", None, mobile, by)
    _ask_to_confirm(db, party_id, by)


def ask_new_member_to_confirm(db: Session, party_id: int, by: str) -> None:
    """Show "Check your details" to someone new when they first sign in. They are not listed."""
    db.execute(
        text(
            "INSERT INTO public.party_directorychoice "
            "(partyid, needsconfirming, recordedby_userid, createdby) "
            "VALUES (:id, true, CAST(:by AS uuid), CAST(:by AS uuid))"
        ),
        {"id": party_id, "by": by},
    )


def _ask_to_confirm(db: Session, party_id: int, by: str) -> None:
    db.execute(
        text(
            "UPDATE public.party_directorychoice SET needsconfirming = true, "
            "updateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        ),
        {"id": party_id, "by": by},
    )


# ==============================================================================
# Merging
# ==============================================================================
def merge(db: Session, tenant_id: str, by: str, new: Merge) -> dict[str, Any]:
    """Join two records of one person, and return the one that stays.

    The older record stays, whichever details are kept.
    """
    # One at a time in each church, so that two merges cannot cross.
    db.execute(
        text("SELECT 1 FROM public.tenant WHERE tenantid = CAST(:id AS uuid) FOR UPDATE"),
        {"id": tenant_id},
    )
    before = compare(db, tenant_id, new)
    if before["version"] != new.version:
        raise RefusedError("One of these records has just been changed. Please compare them again.")
    ids = {side: _record_of(db, tenant_id, getattr(new, side), by) for side in ("a", "b")}
    keep, drop = sorted(ids.values())
    for party_id in (keep, drop):
        directory._person(db, tenant_id, party_id, lock=True)
    _refuse_if_impossible(db, tenant_id, before, keep, drop)

    login_id = _keep_one_login(db, tenant_id, by, new, before, ids, keep)
    _move_family(db, tenant_id, keep, drop, by)
    _move_roles(db, keep, drop, by)
    _move_rota(db, keep, drop, by)
    _keep_details(db, new, before, ids, keep, drop, by, has_login=login_id is not None)
    if login_id:
        rename_login(db, tenant_id, login_id, before[new.name]["name"], by)
    _finish(db, before, ids, keep, drop, by)
    db.commit()
    return record(db, tenant_id, keep)


def _refuse_if_impossible(
    db: Session, tenant_id: str, before: dict[str, Any], keep: int, drop: int
) -> None:
    """Stop before anything is changed if these cannot be one person."""
    links = directory._links(db, tenant_id)
    if any({link["parent_party"], link["child_party"]} == {keep, drop} for link in links):
        raise RefusedError(
            "These two are in one family, such as husband and wife or parent and child, so they "
            "can't be the same person. If the family is wrong, correct it first."
        )
    ages = {before[side]["is_under_18"] for side in ("a", "b")}
    if ages >= {True, False}:
        raise RefusedError(
            "One of these is under 18 and the other is not. Please correct that first."
        )
    if db.execute(
        text("SELECT 1 FROM public.party_changerequest WHERE partyid IN (:keep, :drop)"),
        {"keep": keep, "drop": drop},
    ).first():
        raise RefusedError(
            "A member asked for a change to this person. Please decide that first, in "
            "Family requests."
        )


def _keep_one_login(
    db: Session, tenant_id: str, by: str, new: Merge, before: dict[str, Any],
    ids: dict[str, int], keep: int,
) -> str | None:
    """Attach the chosen login to the record that stays. Another one is deactivated."""
    logins = {side: directory._login_of(db, ids[side]) for side in ("a", "b")}
    sides = [side for side in ("a", "b") if logins[side]]
    if not sides:
        return None
    if len(sides) == 2:
        if new.login is None:
            raise RefusedError("Both have an app login. Please choose which one to keep.")
        kept, other = new.login, "b" if new.login == "a" else "a"
        if logins[other] == by:
            raise RefusedError("You are signed in with the other login, so please keep that one.")
        if before[other]["login_is_active"]:
            try:
                members._set_status(db, tenant_id, by, logins[other], "inactive")
            except members.MemberChangeRefusedError as exc:
                raise RefusedError(str(exc)) from exc
        db.execute(
            text("DELETE FROM public.userpartymapping WHERE partyid = :id"), {"id": ids[other]}
        )
    else:
        kept = sides[0]
    db.execute(
        text(
            "UPDATE public.userpartymapping SET partyid = :keep, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        ),
        {"keep": keep, "id": ids[kept], "by": by},
    )
    return logins[kept]


def _move_family(db: Session, tenant_id: str, keep: int, drop: int, by: str) -> None:
    for link in directory._links(db, tenant_id):
        ends = (link["parent_party"], link["child_party"])
        if drop not in ends:
            continue
        parent, child = (keep if end == drop else end for end in ends)
        params = {"id": link["partyrelationshipid"], "parent": parent, "child": child, "by": by}
        if any(
            (x["kind"], x["parent_party"], x["child_party"]) == (link["kind"], parent, child)
            for x in directory._links(db, tenant_id)
        ):
            sql = "DELETE FROM public.partyrelationship WHERE partyrelationshipid = :id"
        else:
            sql = (
                "UPDATE public.partyrelationship SET parent_party = :parent, child_party = :child, "
                "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
                "WHERE partyrelationshipid = :id"
            )
        db.execute(text(sql), params)
    # Links that have ended are not in `_links`.
    for end in ("parent_party", "child_party"):
        db.execute(
            text(
                f"UPDATE public.partyrelationship SET {end} = :keep, lastupdateddate = now(), "
                f"lastupdatedby = CAST(:by AS uuid) WHERE {end} = :drop"
            ),
            {"keep": keep, "drop": drop, "by": by},
        )
    _check_family(db, tenant_id, keep)
    _share_children(db, tenant_id, keep, by)


def _check_family(db: Session, tenant_id: str, party_id: int) -> None:
    """Refuse a merge that would give someone two spouses or too many parents."""
    links = directory._links(db, tenant_id)

    def names(ids: set[int]) -> str:
        found = sorted(directory._person(db, tenant_id, i)["partyname"] for i in ids)
        return " and ".join(found)

    _check_relatives(party_id, links, names)
    spouses, parents, children = set(), set(), set()
    for link in links:
        is_child_end = link["child_party"] == party_id
        if link["kind"] in directory.RELATIVES or (
            not is_child_end and link["parent_party"] != party_id
        ):
            continue
        other = link["parent_party"] if is_child_end else link["child_party"]
        (spouses if link["kind"] == "Wife Of" else parents if is_child_end else children).add(other)
    if len(spouses) > 1:
        raise RefusedError(
            f"This would give one person two spouses: {names(spouses)}. If those are "
            "the same person, please merge them first."
        )
    if len(parents) > PARENT_LIMIT:
        raise RefusedError(
            f"This would give one person too many parents: {names(parents)}. If two of those are "
            "the same person, please merge them first."
        )
    both = (spouses & parents) | (spouses & children) | (parents & children)
    if both:
        raise RefusedError(
            f"{names(both)} would be in this family twice, in two different ways. Please correct "
            "the family first."
        )
    has_relatives = any(
        link["kind"] in directory.RELATIVES
        and party_id in (link["parent_party"], link["child_party"]) for link in links
    )
    if directory._person(db, tenant_id, party_id)["isunder18"] and (
        spouses or children or has_relatives
    ):
        raise RefusedError(
            "One of these is under 18, and the other has a family of their own, so they can't be "
            "the same person."
        )


def _check_relatives(party_id: int, links: list[dict[str, Any]], names) -> None:
    """Refuse a merge that gives a family two fathers, or one person in two ways."""
    # For each family, its members with how they are related.
    families: dict[int, dict[int, set[str]]] = {}
    for link in links:
        owner, member, kind = link["parent_party"], link["child_party"], link["kind"]
        families.setdefault(owner, {}).setdefault(member, set()).add(kind)
        if kind == "Wife Of":
            families.setdefault(member, {}).setdefault(owner, set()).add(kind)
    for owner, family in families.items():
        if owner != party_id and party_id not in family:
            continue
        for member, kinds in family.items():
            if len(kinds) > 1 and kinds & set(directory.RELATIVES):
                raise RefusedError(
                    f"{names({member})} would be in the family of {names({owner})} twice, in two "
                    "different ways. Please correct the family first."
                )
        for kind, relationship in directory.RELATIVES.items():
            same = {member for member, kinds in family.items() if kind in kinds}
            if relationship in directory.ONLY_ONE and len(same) > 1:
                raise RefusedError(
                    f"This would give one person two {relationship}s: {names(same)}. If those "
                    "are the same person, please merge them first."
                )


def _share_children(db: Session, tenant_id: str, party_id: int, by: str) -> None:
    """Make both husband and wife a parent of each child, as when a family is entered."""
    spouses, children = directory._families(db, tenant_id)
    spouse_id = spouses.get(party_id)
    if spouse_id is None:
        return
    for child_id in directory._children_of(party_id, spouses, children):
        for parent_id in (party_id, spouse_id):
            parents = [p for p, kids in children.items() if child_id in kids]
            if parent_id not in parents and len(parents) < PARENT_LIMIT:
                directory._link(db, "Child Of", child=child_id, parent=parent_id, by=by)
                children.setdefault(parent_id, []).append(child_id)


def _move_roles(db: Session, keep: int, drop: int, by: str) -> None:
    """Move the roles, with their safeguarding checks.

    A check points to its role, person and role type together, so the role is
    copied first and the old one is deleted after its checks have moved.
    """
    roles = db.execute(
        text(
            "SELECT partyroleassignment AS id, roleid, startdate, enddate "
            "FROM public.partyroleassignment WHERE partyid = :id ORDER BY 1"
        ),
        {"id": drop},
    ).all()
    for role in roles:
        params = {"old": role.id, "keep": keep, "drop": drop, "role_id": role.roleid,
                  "start": role.startdate, "by": by}
        # The same role twice, both not ended, becomes one from the earlier date.
        target = db.execute(
            text(
                "UPDATE public.partyroleassignment SET startdate = LEAST(startdate, :start), "
                "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
                "WHERE partyroleassignment = (SELECT min(partyroleassignment) "
                "  FROM public.partyroleassignment WHERE partyid = :keep AND roleid = :role_id "
                "  AND (enddate IS NULL OR enddate >= CURRENT_DATE)) "
                "RETURNING partyroleassignment"
            ),
            params,
        ).scalar() if role.enddate is None or role.enddate >= date.today() else None
        params["new"] = target or db.execute(
            text(
                "INSERT INTO public.partyroleassignment (partyid, roleid, startdate, enddate, "
                "createddate, createdby, lastupdateddate, lastupdatedby) "
                "SELECT :keep, roleid, startdate, enddate, createddate, createdby, now(), "
                "CAST(:by AS uuid) FROM public.partyroleassignment "
                "WHERE partyroleassignment = :old "
                "RETURNING partyroleassignment"
            ),
            params,
        ).scalar_one()
        db.execute(
            text(
                "UPDATE public.individual_compliance "
                "SET partyroleassignment = :new, partyid = :keep, "
                "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
                "WHERE partyroleassignment = :old"
            ),
            params,
        )
        db.execute(
            text("DELETE FROM public.partyroleassignment WHERE partyroleassignment = :old"), params
        )


def _move_rota(db: Session, keep: int, drop: int, by: str) -> None:
    params = {"keep": keep, "drop": drop, "by": by}
    for table in ("activityassignment_individual", "activityassignment_offer"):
        # The same job on the same date is kept once.
        db.execute(
            text(
                f"DELETE FROM public.{table} d USING public.{table} k "
                "WHERE d.partyid = :drop AND k.partyid = :keep "
                "AND k.activitiesassignmentid = d.activitiesassignmentid "
                "AND k.assignmentdate = d.assignmentdate"
            ),
            params,
        )
        db.execute(
            text(
                f"UPDATE public.{table} SET partyid = :keep, "
                "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :drop"
            ),
            params,
        )


def _choice(db: Session, party_id: int) -> dict[str, Any] | None:
    row = db.execute(
        text(
            "SELECT directoryname, islisted, showmobile, showemail, showaddress, "
            "agreedby_partyid, agreeddate, howagreed, needsconfirming "
            "FROM public.party_directorychoice WHERE partyid = :id"
        ),
        {"id": party_id},
    ).mappings().first()
    return dict(row) if row else None


def _keep_details(
    db: Session, new: Merge, before: dict[str, Any], ids: dict[str, int],
    keep: int, drop: int, by: str, has_login: bool,
) -> None:
    """Store the chosen name, contacts, address and directory choice."""
    under_18 = next(
        (before[s]["is_under_18"] for s in ("a", "b") if before[s]["is_under_18"] is not None), None
    )
    choices = {side: _choice(db, ids[side]) for side in ("a", "b")}
    db.execute(
        text(
            "UPDATE public.party SET partyname = :name, isunder18 = :under_18, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
        ),
        {"name": before[new.name]["name"], "under_18": under_18, "by": by, "id": keep},
    )
    stored = directory._details(db, keep)
    for kind, side in (("Mobile", new.mobile), ("Email", new.email)):
        # Nothing but the name is kept about someone under 18.
        value = None if under_18 else before[side][kind.lower()]
        directory.save_contact(db, keep, kind, stored[kind.lower()], value, by)
    params = {"keep": keep, "drop": drop, "by": by}
    db.execute(
        text(
            "DELETE FROM public.partymode_of_contact WHERE partyid = :drop AND contacttypeid IN "
            "(SELECT contacttypeid FROM public.partycontacttype "
            "WHERE contacttype IN ('Mobile', 'Email'))"
        ),
        params,
    )
    db.execute(
        text(
            "UPDATE public.partymode_of_contact SET partyid = :keep, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) WHERE partyid = :drop"
        ),
        params,
    )
    unwanted = [ids[s] for s in ("a", "b") if under_18 or s != new.address]
    for party_id in unwanted:
        db.execute(text("DELETE FROM public.address WHERE partyid = :id"), {"id": party_id})
    db.execute(
        text(
            "UPDATE public.address SET partyid = :keep, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) WHERE partyid = :drop"
        ),
        params,
    )
    _keep_choice(db, new, before, choices, bool(under_18), keep, drop, by, has_login)


def _keep_choice(
    db: Session, new: Merge, before: dict[str, Any], choices: dict[str, dict[str, Any] | None],
    under_18: bool, keep: int, drop: int, by: str, has_login: bool,
) -> None:
    """Keep the person's own choice if there is one, and never show more than was agreed.

    If others chose for both records, the person is listed only if both say so.
    """
    # Whoever agreed under the old number, such as a parent for a child.
    db.execute(
        text(
            "UPDATE public.party_directorychoice SET agreedby_partyid = :keep, "
            "updateddate = now(), lastupdatedby = CAST(:by AS uuid) WHERE agreedby_partyid = :drop"
        ),
        {"keep": keep, "drop": drop, "by": by},
    )
    known = {side: choice for side, choice in choices.items() if choice}
    if not known:
        return
    own = [
        side for side, choice in known.items()
        if before[side]["username"] and not choice["needsconfirming"] and not under_18
    ]
    # Between two logins, the choice made with the one that stays.
    main = new.login if new.login in own else next(iter(own or known))
    chosen = known[main]
    listed = chosen["islisted"] if own else all(c["islisted"] for c in known.values())

    def shown(column: str, field: str) -> bool:
        source = getattr(new, field)
        agreed = known.get(source, {}).get(column, False) or before[source][field] is None
        has_value = field == "address" or before[source][field] is not None
        return bool(chosen[column] and agreed and has_value and not under_18)

    agreed_by = chosen["agreedby_partyid"]
    directory._save_choice(
        db, keep,
        Details(
            is_listed=listed, show_mobile=shown("showmobile", "mobile"),
            show_email=shown("showemail", "email"), show_address=shown("showaddress", "address"),
        ),
        agreed_by=keep if agreed_by == drop else agreed_by,
        how=chosen["howagreed"], when=chosen["agreeddate"], user_id=by,
        shown_name=chosen["directoryname"],
    )
    if has_login and not own and not under_18:
        _ask_to_confirm(db, keep, by)


def rename_login(db: Session, tenant_id: str, user_id: str, name: str, by: str) -> None:
    """Show the kept name in the member list too, unless another church uses this login."""
    first, _, last = name.rpartition(" ")
    if not first:
        return
    db.execute(
        text(
            "UPDATE public.userapp u SET firstname = :first, lastname = :last, "
            "lastupdateddate = now(), lastupdatedby = CAST(:by AS uuid) "
            "WHERE u.userid = CAST(:id AS uuid) "
            "AND concat_ws(' ', trim(u.firstname), trim(u.lastname)) <> :name "
            "AND NOT EXISTS (SELECT 1 FROM public.user_tenants t WHERE t.userid = u.userid "
            "AND t.tenantid <> CAST(:tenant_id AS uuid))"
        ),
        {
            "first": first, "last": last, "name": name, "by": by, "id": user_id,
            "tenant_id": tenant_id,
        },
    )


def _finish(
    db: Session, before: dict[str, Any], ids: dict[str, int], keep: int, drop: int, by: str
) -> None:
    """Approve the person if either record was approved, and delete the other record."""
    if not all(before[side]["is_waiting"] for side in ("a", "b")):
        directory.activate(db, keep, by=by)
    params = {"keep": keep, "drop": drop, "by": by}
    others = db.execute(
        text(
            "SELECT CASE WHEN partyid = :drop THEN otherpartyid ELSE partyid END "
            "FROM public.party_notduplicate WHERE :drop IN (partyid, otherpartyid)"
        ),
        params,
    ).scalars().all()
    keep_apart(db, by, keep, [other for other in others if other != keep])
    db.execute(
        text(
            "UPDATE public.party_merge SET partyid = :keep, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) WHERE partyid = :drop"
        ),
        params,
    )
    dropped = next(side for side in ("a", "b") if ids[side] == drop)
    db.execute(
        text(
            "INSERT INTO public.party_merge (partyid, mergedpartyid, mergedname, createdby) "
            "VALUES (:keep, :drop, :name, CAST(:by AS uuid))"
        ),
        {**params, "name": before[dropped]["name"]},
    )
    try:
        # Its directory choice and decisions are deleted with it.
        db.execute(text("DELETE FROM public.party WHERE partyid = :drop"), params)
    except IntegrityError as exc:
        db.rollback()
        raise RefusedError(
            "One of these records is used somewhere that can't be moved. Nothing was changed."
        ) from exc
