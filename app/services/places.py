"""The country, town and postcode of an address.

The countries come from `country_lookup`. The town is typed. If `city_lookup`
has a town with that name in the country, the address uses it, so "london" is
stored as London. Any other town is added with the region OTHER.
"""

from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.directory import Address
from app.services.errors import RefusedError
from app.services.people import church_party

# The country that is chosen for a new address, unless the church is in another one. Addresses
# in it are written without the country.
HOME = "UK"
# The region of a town that someone typed, because nobody asks for the region.
TYPED = "OTHER"
# From GeoNames. A postcode can be left out here.
WITHOUT_POSTCODES = frozenset(
    "AF AG AO AQ AW BF BI BJ BO BQ BS BT BV BW BZ CD CF CG CI CK CM CW DJ DM EH ER FJ GA GD GH "
    "GM GN GQ GY JM KI KM KN KY LC LY ML MR MS MU NA PS QA RW SB SC SL SR SS ST SX SY TF TG TK "
    "TL TO TT TV TZ UG UM VC VG VU XK YE ZW".split()
)


def choices(db: Session, tenant_id: str) -> dict[str, Any]:
    """What a form with an address needs."""
    countries = db.execute(
        text(
            "SELECT countrycode AS code, countrydesc AS name FROM public.country_lookup "
            "WHERE countrydesc IS NOT NULL ORDER BY countrydesc"
        )
    ).mappings()
    home = db.execute(
        text("SELECT countrycode FROM public.address WHERE partyid = :id ORDER BY addressid LIMIT 1"),
        {"id": church_party(db, tenant_id)},
    ).scalar()
    return {
        "countries": [
            {**c, "has_postcodes": c["code"] not in WITHOUT_POSTCODES} for c in countries
        ],
        "home_country": home or HOME,
    }


def describe(db: Session, address: dict[str, Any]) -> dict[str, Any]:
    """An address with all of it as one line, in `text`."""
    line = f"{address['line']}, {address['town']} {address['postcode']}".strip()
    if address["country"] != HOME:
        country = db.execute(
            text("SELECT countrydesc FROM public.country_lookup WHERE countrycode = :code"),
            {"code": address["country"]},
        ).scalar()
        line = f"{line}, {country or address['country']}"
    return {**address, "text": line}


def store_address(db: Session, party_id: int, address: Address, is_new: bool, by: str) -> None:
    """Save the address of a person or a church, with what the lookup tables need for it."""
    params = {
        "id": party_id, "line": address.line, "postcode": address.postcode,
        "town": address.town, "country": address.country, "by": by,
    }
    if not db.execute(
        text("SELECT 1 FROM public.country_lookup WHERE countrycode = :country"), params
    ).first():
        raise RefusedError("Please choose the country from the list.")
    if not address.postcode and address.country not in WITHOUT_POSTCODES:
        raise RefusedError("Please enter the postcode.")
    params["city"], params["state"] = _town(db, params)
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


def _town(db: Session, params: dict[str, Any]) -> tuple[str, str]:
    """The codes of the town and its region in `city_lookup`, which gets the town if it is new."""
    params = {**params, "typed": TYPED}
    known = db.execute(
        text(
            "SELECT citynamecode, statecode FROM public.city_lookup "
            "WHERE countrycode = :country AND statecode <> :typed "
            "AND lower(cityname) = lower(:town) ORDER BY statecode, citynamecode LIMIT 1"
        ),
        params,
    ).first()
    if known:
        return known.citynamecode, known.statecode
    for sql in (
        "INSERT INTO public.state_lookup (statecode, statedesc, countrycode, createdby) "
        "VALUES (:typed, 'Not known', :country, CAST(:by AS uuid)) ON CONFLICT DO NOTHING",
        # The name is also the code.
        "INSERT INTO public.city_lookup (citynamecode, countrycode, statecode, cityname, createdby) "
        "VALUES (:town, :country, :typed, :town, CAST(:by AS uuid)) ON CONFLICT DO NOTHING",
    ):
        db.execute(text(sql), params)
    return params["town"], TYPED
