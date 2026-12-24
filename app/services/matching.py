"""The rules that say when two people may be the same person.

These functions only compare. They read no database and join nothing, because
an admin always decides (see `app/services/duplicates.py`).

| What matches                       | Strength      |
| Name and mobile, or name and email | `very_likely` |
| Name and address                   | `probable`    |
| Name only                          | `possible`    |
| Mobile, email or address, but not the name | `family`, so not a duplicate |

A name matches when it is the same or similar, such as Santhakumar, Santakumar
and Santha Kumar.
"""

import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from itertools import combinations

STRENGTHS = ("very_likely", "probable", "possible", "family")
FAMILY = "family"

# Spellings that sound alike, applied in this order.
SOUNDS = (("ph", "f"), ("h", ""), ("ee", "i"), ("oo", "u"), ("w", "v"))


@dataclass(frozen=True)
class Identity:
    """What is known about one person, in the form it was entered."""

    name: str
    mobiles: tuple[str, ...] = ()
    emails: tuple[str, ...] = ()
    # The street and the postcode.
    address: tuple[str, str] | None = None
    is_under_18: bool | None = None

    @cached_property
    def words(self) -> list[str]:
        return name_words(self.name)

    @cached_property
    def phone_keys(self) -> set[str]:
        return set(filter(None, map(phone_key, self.mobiles)))

    @cached_property
    def email_keys(self) -> set[str]:
        return {e.strip().casefold() for e in self.emails if e and "@" in e}

    @cached_property
    def address_key(self) -> tuple[str, tuple[str, ...]] | None:
        return address_key(*self.address) if self.address else None


@dataclass(frozen=True)
class Match:
    strength: str
    # Such as ["Same name", "same mobile"].
    reasons: list[str] = field(default_factory=list)


def compare(a: Identity, b: Identity) -> Match | None:
    """How likely two people are the same one, or None if nothing matches."""
    name = compare_names(a.words, b.words)
    contacts = [
        reason
        for reason, found in (
            ("same mobile", a.phone_keys & b.phone_keys),
            ("same email", a.email_keys & b.email_keys),
        )
        if found
    ]
    reasons = list(contacts)
    if a.address_key and a.address_key == b.address_key:
        reasons.append("same address")
    if name is None:
        return Match(FAMILY, _sentence(reasons)) if reasons else None
    strength = "very_likely" if contacts else "probable" if reasons else "possible"
    if strength == "possible" and {a.is_under_18, b.is_under_18} == {True, False}:
        return None  # Such as a son named after his father.
    return Match(strength, _sentence([f"{name} name", *reasons]))


def _sentence(reasons: list[str]) -> list[str]:
    return [reasons[0].capitalize(), *reasons[1:]]


def pairs(people: list[Identity]) -> Iterator[tuple[int, int, Match]]:
    """The positions of any two people whose names match, each pair once.

    Only people who share a spelling key are compared, so that a large church
    does not need every person compared with every other.
    """
    groups: dict[str, list[int]] = {}
    for index, person in enumerate(people):
        for key in _spelling_keys(person.words):
            groups.setdefault(key, []).append(index)
    seen = set()
    for group in groups.values():
        for pair in combinations(group, 2):
            if pair in seen:
                continue
            seen.add(pair)
            match = compare(people[pair[0]], people[pair[1]])
            if match and match.strength != FAMILY:
                yield *pair, match


# ==============================================================================
# Names
# ==============================================================================
def name_words(name: str) -> list[str]:
    """The words of a name in small letters, without accents or punctuation."""
    plain = "".join(
        c for c in unicodedata.normalize("NFKD", name.casefold())
        if not unicodedata.category(c).startswith("M") and c not in "'’`"
    )
    return re.findall(r"[^\W\d_]+", plain)


def compare_names(a: list[str], b: list[str]) -> str | None:
    """Return "same", "similar" or None."""
    if not a or not b:
        return None
    if sorted(a) == sorted(b) or "".join(a) == "".join(b):
        return "same"
    folded_a, folded_b = [sound(w) for w in a], [sound(w) for w in b]
    if len(a) != len(b) and _close("".join(folded_a), "".join(folded_b), at_most=1):
        return "similar"  # One of them was written with a space, such as Santha Kumar.
    shorter, longer = sorted((folded_a, folded_b), key=len)
    if len(shorter) == 1:
        # One name alone says little, so it has to be the first name.
        return "similar" if len(shorter[0]) > 1 and shorter[0] == longer[0] else None
    return "similar" if _every_word_found(shorter, longer) else None


def _every_word_found(shorter: list[str], longer: list[str]) -> bool:
    """Whether each word has its own partner. An initial can stand for a word."""
    left = list(longer)
    full_words = 0
    # Exact partners first, so that a similar word does not take the place of one.
    for word in sorted(shorter, key=lambda w: (w not in longer, -len(w))):
        partner = next((w for w in left if w == word), None)
        partner = partner or next((w for w in left if _close(w, word)), None)
        if partner and len(word) > 1:
            full_words += 1
        partner = partner or next(
            (w for w in left if 1 in (len(w), len(word)) and w[0] == word[0]), None
        )
        if partner is None:
            return False
        left.remove(partner)
    return full_words > 0


@lru_cache(maxsize=20_000)
def sound(word: str) -> str:
    """A spelling that is equal for words that sound alike, such as Mathew and Matthew."""
    folded = re.sub(r"(.)\1e$", r"\1", word)  # Anne and Ann
    for old, new in SOUNDS:
        folded = folded.replace(old, new)
    return re.sub(r"(.)\1+", r"\1", folded) or word


def _allowed_edits(length: int) -> int:
    return 0 if length < 5 else 1 if length < 9 else 2


def _close(a: str, b: str, at_most: int = 2) -> bool:
    """Whether two words differ by a typing mistake. Short words must be equal."""
    if a == b:
        return True
    allowed = min(at_most, _allowed_edits(min(len(a), len(b))))
    # Kevin and Nevin are two names, not two spellings.
    return allowed > 0 and a[0] == b[0] and _edits(a, b) <= allowed


@lru_cache(maxsize=50_000)
def _edits(a: str, b: str) -> int:
    """How many letters must be added, removed or changed to get from a to b."""
    row = list(range(len(b) + 1))
    for i, letter in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, other in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (letter != other))
    return row[-1]


def _spelling_keys(words: Iterable[str]) -> set[str]:
    """Keys that two people share whenever `compare_names` can match them.

    Two words that differ by n letters become equal after leaving out up to n
    letters of each, so the keys are the words with letters left out.
    """
    folded = [sound(w) for w in words]
    keys = set()
    for word in folded:
        if len(word) > 1:
            keys |= _without_letters(word, _allowed_edits(len(word)))
    joined = "".join(folded)
    if joined:
        keys |= _without_letters(joined, min(1, _allowed_edits(len(joined))))
    return keys


@lru_cache(maxsize=20_000)
def _without_letters(word: str, count: int) -> frozenset[str]:
    found = {word}
    for _ in range(count):
        found |= {w[:i] + w[i + 1:] for w in found for i in range(len(w))}
    return frozenset(found)


# ==============================================================================
# Contact details
# ==============================================================================
def phone_key(value: str | None) -> str | None:
    """The last 10 digits, so 07700 900123 and +44 7700 900123 are equal."""
    digits = re.sub(r"\D", "", value or "")
    return digits[-10:] if len(digits) >= 7 else None


def address_key(street: str, postcode: str) -> tuple[str, tuple[str, ...]] | None:
    """The postcode and the numbers in the street, or its words if it has none.

    So "12 Example Street" and "12, Example St." are the same address.
    """
    postcode = re.sub(r"\W", "", postcode or "").casefold()
    street = (street or "").casefold()
    detail = re.findall(r"\d+[a-z]?\b", street) or name_words(street)
    return (postcode, tuple(detail)) if postcode and detail else None
