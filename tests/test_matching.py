"""The rules that say when two people may be the same person."""

import pytest

from app.services.matching import Identity, compare, pairs

SANTHA = Identity("Santhakumar Sample", ("07700 900187",), ("santha@example.com",),
                  ("12 Example Street", "AB1 2CD"))


@pytest.mark.parametrize("name", [
    "santhakumar  SAMPLE", "Santakumar Sample", "Shantakumar Sample", "Santha Kumar Sample",
    "Sample Santhakumar", "Santhakumar J Sample", "S Sample", "Santhakumár Sample", "Santhakumar",
])
def test_the_same_name_in_other_spellings(name):
    match = compare(SANTHA, Identity(name))
    assert match and match.strength == "possible"
    assert compare(Identity(name), SANTHA) == match


@pytest.mark.parametrize(("one", "other"), [
    ("Kevin Sample", "Nevin Sample"), ("John Tester", "Joan Tester"), ("Mary Sample", "Paul Sample"),
    ("Rini Sample", "Rini Jacob"), ("Sample", "Santhakumar Sample"), ("", "Rini Sample"),
    ("R S", "Rini Sample"),
])
def test_other_people(one, other):
    assert compare(Identity(one), Identity(other)) is None


@pytest.mark.parametrize(("one", "other"), [
    ("Mathew Philip", "Matthew Phillip"), ("Molly Abraham", "M Abraham"),
    ("James E", "James Example"), ("Conor O'Brien", "Conor OBrien"),
    ("Ann Tester", "Anne Tester"),
])
def test_common_variations(one, other):
    assert compare(Identity(one), Identity(other)).strength == "possible"


@pytest.mark.parametrize(("other", "strength", "reasons"), [
    (Identity("Santakumar Sample", ("+44 (0)7700 900187",)), "very_likely",
     ["Similar name", "same mobile"]),
    (Identity("Santhakumar Sample", (), (" SANTHA@example.com ",)), "very_likely",
     ["Same name", "same email"]),
    (Identity("Santhakumar Sample", address=("12, example st.", "ab12cd")), "probable",
     ["Same name", "same address"]),
    (Identity("Santhakumar Sample", address=("14 Example Street", "AB1 2CD")), "possible",
     ["Same name"]),
    (Identity("Rini Sample", ("07700900187",), address=SANTHA.address), "family",
     ["Same mobile", "same address"]),
    (Identity("Rini Jacob"), None, None),
])
def test_how_strong_a_match_is(other, strength, reasons):
    match = compare(SANTHA, other)
    assert (match and match.strength, match and match.reasons) == (strength, reasons)


def test_a_son_named_after_his_father():
    father = Identity("Paul Sample", is_under_18=False)
    son = Identity("Paul Sample", is_under_18=True)
    assert compare(father, son) is None
    assert compare(Identity("Paul Sample"), son).strength == "possible"


def test_pairs_finds_what_comparing_everyone_finds():
    firsts = ["Santhakumar", "Santakumar", "Mary", "Maria", "Mathew", "Matthew", "Annamma", "Joseph",
              "Josef", "Krishnamurthy", "Krishnamoorthi", "Santha Kumar", "Thomas", "S"]
    lasts = ["Abraham", "Abrahams", "Sample", "Samples", "Fernandes", "Fernandez", "K"]
    people = [Identity(f"{f} {last}") for f in firsts for last in lasts]
    expected = {
        (i, j) for i in range(len(people)) for j in range(i + 1, len(people))
        if compare(people[i], people[j])
    }
    assert {(i, j) for i, j, _ in pairs(people)} == expected and expected
