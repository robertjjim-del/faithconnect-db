"""Countries and towns in addresses, tested on the tables in schema.sql."""

import re
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from tests.test_directory import ADDRESS, SHOWN, Person, church, db  # noqa: F401

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "mobile_app"))
import place_fields  # noqa: E402

KOCHI = {"line": "4 Marine Drive", "town": "Kochi", "country": "IN", "postcode": "682031"}


def run_script(db, name):  # noqa: F811
    sql = (ROOT / "database" / "changes" / name).read_text(encoding="utf-8")
    db.connection().exec_driver_sql(re.sub(r"(?m)^(BEGIN|COMMIT);$", "", sql))
    db.commit()


@pytest.fixture
def joseph(church, db):  # noqa: F811
    run_script(db, "2026-12-26_countries.sql")
    return church.joseph


def save(person, expect=None, **address):
    return person("PUT", "/directory/me", {"is_adult": True, "address": {**ADDRESS, **address}}, expect)


def test_every_country_is_offered_and_existing_ones_stay(joseph, db):  # noqa: F811
    countries = {c["code"]: c for c in joseph("GET", "/directory/me")["countries"]}
    assert len(countries) == 250 and "GB" not in countries
    assert countries["UK"] == {"code": "UK", "name": "United Kingdom", "has_postcodes": True}
    assert not countries["QA"]["has_postcodes"]
    joseph("PUT", "/directory/me", {"is_adult": True, "address": KOCHI})
    run_script(db, "2026-12-26_countries_undo.sql")
    codes = db.execute(text("SELECT countrycode FROM country_lookup ORDER BY 1")).scalars().all()
    assert codes == ["IN", "UK"]


def test_old_addresses_read_as_before_and_others_name_their_country(joseph):
    assert save(joseph)["address"]["text"] == SHOWN
    saved = save(joseph, **KOCHI)["address"]
    assert saved["text"] == "4 Marine Drive, Kochi 682031, India"


def test_a_typed_town_uses_the_one_that_is_there(joseph, db):  # noqa: F811
    towns = text("SELECT citynamecode, countrycode, statecode FROM city_lookup ORDER BY 2, 1")
    assert save(joseph, town=" london ")["address"]["town"] == "London"
    assert db.execute(towns).all() == [("LON", "UK", "LND")]
    db.commit()
    for _again in range(2):
        saved = save(joseph, town="Little  Nowhere")["address"]
        assert saved["text"] == "12 Example Street, Little Nowhere AB1 2CD"
    # The same name in another country is another town.
    save(joseph, town="London", country="CA")
    assert db.execute(towns).all() == [
        ("London", "CA", "OTHER"), ("LON", "UK", "LND"), ("Little Nowhere", "UK", "OTHER")]


def test_wrong_towns_and_countries_are_refused(joseph):
    assert "country from the list" in save(joseph, 409, country="GB")
    for wrong in ({"town": "7"}, {"town": "123"}, {"town": "A" * 81}, {"country": "United Kingdom"}):
        save(joseph, 422, **wrong)


def test_a_postcode_is_needed_only_where_there_are_postcodes(joseph):
    saved = save(joseph, town="Doha", country="QA", postcode="")["address"]
    assert saved["text"] == "12 Example Street, Doha, Qatar"
    assert "postcode" in save(joseph, 409, postcode="")
    saved = save(joseph, town="Lisbon", country="PT", postcode="1100-148")["address"]
    assert saved["postcode"] == "1100-148"


def test_a_change_that_waits_names_its_town(joseph, church, db):  # noqa: F811
    wife = {"relationship": "wife", "first_name": "Anita", "last_name": "Fernandes",
            "mobile": "07700 900187", "is_listed": True, "how_agreed": "In person",
            "agreed_date": "2026-12-20"}
    church.add(joseph, wife)
    anita = church.family(joseph)["Anita"]["party_id"]
    details = {k: v for k, v in wife.items() if k != "relationship"} | {"address": KOCHI}
    shown = joseph("PUT", f"/directory/my-family/{anita}", details)["members"][0]["address"]
    assert (shown["town"], shown["country"]) == ("Kochi", "IN")
    assert not db.execute(text("SELECT 1 FROM city_lookup WHERE countrycode = 'IN'")).first()
    db.commit()
    new = church.admin("GET", "/admin/family-requests")["requests"][0]["new"]
    assert new["address"]["text"] == "4 Marine Drive, Kochi 682031, India"


def test_the_country_of_the_church_is_offered_first(joseph, church, db):  # noqa: F811
    assert joseph("GET", "/directory/me")["home_country"] == "UK"
    db.execute(text("INSERT INTO ref_religion VALUES (1, 'Christian')"))
    db.commit()
    church.admin("PUT", "/admin/church", {"religion_id": 1, "address": KOCHI})
    assert joseph("GET", "/directory/me")["home_country"] == "IN"
    assert church.admin("GET", "/admin/church/options")["home_country"] == "IN"


def test_search_words_in_the_app():
    countries = [{"name": n} for n in ("Ivory Coast", "South Korea", "Curaçao", "United Kingdom")]
    assert [c["name"] for c in place_fields.find_countries(countries, " KO")] == ["South Korea"]
    assert [c["name"] for c in place_fields.find_countries(countries, "curac")] == ["Curaçao"]
    assert len(place_fields.find_countries(countries, "")) == 4
