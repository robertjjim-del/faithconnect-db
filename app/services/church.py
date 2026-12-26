"""The church's own details: contacts, address, charity number and what it believes.

Every function takes the church from the caller, which must pass the church from
`require_admin` and never a value sent by the app.
"""

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.church import ChurchDetails
from app.services import places
from app.services.directory import _address_text, _details, save_contact
from app.services.errors import RefusedError
from app.services.people import church_party, church_party_for_change

CONTACTS = ("Email", "Phone", "Website")


def details(db: Session, tenant_id: str) -> dict[str, Any]:
    party_id = church_party(db, tenant_id)
    name = db.execute(
        text("SELECT tenantname FROM public.tenant WHERE tenantid = CAST(:id AS uuid)"),
        {"id": tenant_id},
    ).scalar()
    address = _details(db, party_id)["address"] if party_id else None
    return {
        "name": name,
        "part_of": part_of(db, party_id),
        **_profile(db, party_id),
        **_contacts(db, party_id),
        "address": address,
        "address_text": _address_text(address),
    }


def options(db: Session, tenant_id: str) -> dict[str, Any]:
    """The choices in the form."""
    religions = db.execute(
        text(
            "SELECT religionid AS id, religionname AS name FROM public.ref_religion "
            "WHERE religionname IS NOT NULL ORDER BY religionid"
        )
    ).mappings()
    denominations = db.execute(
        text(
            "SELECT denominationid AS id, religionid AS religion_id, denominationname AS name "
            "FROM public.religious_denomination "
            "WHERE denominationname IS NOT NULL ORDER BY denominationname"
        )
    ).mappings()
    return {
        "religions": [dict(r) for r in religions],
        "denominations": [dict(d) for d in denominations],
        **places.choices(db, tenant_id),
    }


def save(db: Session, tenant_id: str, by: str, new: ChurchDetails) -> dict[str, Any]:
    party_id = church_party_for_change(db, tenant_id, by)
    _save_profile(db, tenant_id, party_id, new, by)
    stored = _contacts(db, party_id)
    for kind in CONTACTS:
        save_contact(db, party_id, kind, stored[kind.lower()], getattr(new, kind.lower()), by)
    old = _details(db, party_id)["address"]
    address = new.address.model_dump() if new.address else None
    if address is None:
        db.execute(text("DELETE FROM public.address WHERE partyid = :id"), {"id": party_id})
    elif address != (old and {key: old[key] for key in address}):
        places.store_address(db, party_id, new.address, is_new=old is None, by=by)
    db.commit()
    return details(db, tenant_id)


def part_of(db: Session, party_id: int | None) -> list[str]:
    """The organisations this church belongs to, such as a trust."""
    return list(
        db.execute(
            text(
                "SELECT p.partyname FROM public.partyrelationship r "
                "JOIN public.party p ON p.partyid = r.parent_party "
                "WHERE r.child_party = :id "
                "AND (r.validfromdate IS NULL OR r.validfromdate <= CURRENT_DATE) "
                "AND (r.validtodate IS NULL OR r.validtodate >= CURRENT_DATE) ORDER BY p.partyname"
            ),
            {"id": party_id},
        ).scalars()
    )


def _profile(db: Session, party_id: int | None) -> dict[str, Any]:
    row = db.execute(
        text(
            """
            SELECT f.religionid AS religion_id, r.religionname AS religion,
                   f.denominationid AS denomination_id, d.denominationname AS denomination,
                   f.yearfounded AS founded, f.charitycommissionnumber AS charity_number,
                   f.vision, f.mission, f.statementoffaith AS statement_of_faith
            FROM (SELECT 1) one
            LEFT JOIN public.party_religiousprofile f ON f.partyid = :id
            LEFT JOIN public.ref_religion r ON r.religionid = f.religionid
            LEFT JOIN public.religious_denomination d
              ON d.denominationid = f.denominationid AND d.religionid = f.religionid
            ORDER BY f.party_religiousprofileid LIMIT 1
            """
        ),
        {"id": party_id},
    ).mappings().one()
    return dict(row)


def _contacts(db: Session, party_id: int | None) -> dict[str, str | None]:
    rows = db.execute(
        text(
            "SELECT lower(t.contacttype) AS kind, m.contactvalue FROM public.partymode_of_contact m "
            "JOIN public.partycontacttype t ON t.contacttypeid = m.contacttypeid "
            "WHERE m.partyid = :id ORDER BY m.isprimary__y_n_ IS TRUE, m.contactid DESC"
        ),
        {"id": party_id},
    )
    found = {row.kind: row.contactvalue for row in rows}
    return {kind.lower(): found.get(kind.lower()) for kind in CONTACTS}


def _save_profile(db: Session, tenant_id: str, party_id: int, new: ChurchDetails, by: str) -> None:
    choices = options(db, tenant_id)
    if new.religion_id not in [r["id"] for r in choices["religions"]]:
        raise RefusedError("Please choose the religion from the list.")
    if new.denomination_id is not None and (new.denomination_id, new.religion_id) not in [
        (d["id"], d["religion_id"]) for d in choices["denominations"]
    ]:
        raise RefusedError("Please choose the denomination from the list.")
    params = {
        "id": party_id, "by": by, "religion": new.religion_id,
        "denomination": new.denomination_id, "founded": new.founded,
        "charity": new.charity_number or None, "vision": new.vision or None,
        "mission": new.mission or None, "faith": new.statement_of_faith or None,
    }
    changed = db.execute(
        text(
            "UPDATE public.party_religiousprofile SET religionid = :religion, "
            "denominationid = :denomination, yearfounded = :founded, "
            "charitycommissionnumber = :charity, vision = :vision, mission = :mission, "
            "statementoffaith = :faith, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) WHERE party_religiousprofileid = "
            "(SELECT min(party_religiousprofileid) FROM public.party_religiousprofile "
            "WHERE partyid = :id)"
        ),
        params,
    ).rowcount
    if not changed:
        db.execute(
            text(
                "INSERT INTO public.party_religiousprofile "
                "(partyid, religionid, denominationid, legalname, yearfounded, "
                "charitycommissionnumber, vision, mission, statementoffaith, createdby) "
                "SELECT partyid, :religion, :denomination, partyname, :founded, :charity, "
                ":vision, :mission, :faith, CAST(:by AS uuid) FROM public.party WHERE partyid = :id"
            ),
            params,
        )
