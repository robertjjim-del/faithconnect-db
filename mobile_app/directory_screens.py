"""The church directory screens, for members and for admins.

Members get the search, the family page, "My directory listing" and "My family",
where they ask to add their husband, wife, children and other relatives. Admins also get these
requests, and any member's family. Both use the same form for adding someone. `mobile_app.py`
creates one `DirectoryScreens` and shows its views. The backend decides what may
be shown; these screens only draw what it sends.
"""

import re
from datetime import date, datetime

import flet as ft

from member_screens import AMBER, BLUE, INK, LINE, MUTED, avatar
from place_fields import CountryField

BORDER = "#B9C5D8"
RELATIONSHIPS = {
    "husband": "Husband", "wife": "Wife", "child": "Child", "father": "Father",
    "mother": "Mother", "brother": "Brother", "sister": "Sister", "other": "Other relative",
}
# The ones in a member's own household. The others are listed apart, and are adults.
HOUSEHOLD = ("husband", "wife", "child")
NO_LOGIN = "none"
SHARING = ("If you both agree, you see each other’s jobs in Family rota. That includes a job one of "
           "you declines, but not the reason. You can change this in My family at any time.")


def find_people(people: list[dict], search: str) -> list[dict]:
    """People whose name has every word typed, in any order."""
    words = search.lower().split()
    return [p for p in people if all(word in p["name"].lower() for word in words)]


def family_title(family: dict) -> str:
    """Such as "Fernandes family", or the name of someone shown alone."""
    name = family["adults"][0]["name"]
    if len(family["adults"]) == 1 and not family["children"]:
        return name
    return f"{name.split()[-1]} family"


def relationship_of(person: dict) -> str:
    """Such as "Father", or what someone wrote for another relative."""
    return person["relationship_name"] or RELATIONSHIPS[person["relationship"]]


def sharing_reason(person: dict) -> str:
    """How someone in `GET /directory/sharing` is linked to the member."""
    if not person["has_me_as"]:
        kind = person["relationship"]
        return f"Is in your family as your {'relative' if kind == 'other' else kind}"
    kind = person["relationship_name"] or {
        "child": "son or daughter", "other": "relative"}.get(person["has_me_as"], person["has_me_as"])
    return f"Has you in their family as their {kind[0].lower() + kind[1:]}"


def sharing_question(person: dict) -> str:
    return f"Share your jobs with {person['first_name']}, and see theirs?"


def sharing_state(person: dict) -> str:
    if person["i_share"] and person["they_share"]:
        return "you see each other’s jobs"
    if person["is_asked"]:
        return "please answer about sharing jobs"
    return f"waiting for {person['first_name']} to agree" if person["i_share"] else (
        "not sharing jobs")


def parse_date(value: str) -> date | None:
    """Read a date such as 20/12/2026. Returns None if it is not one."""
    try:
        return datetime.strptime(value.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def show_date(value: str) -> str:
    return f"{date.fromisoformat(value):%d/%m/%Y}"


def contact_rows(person: dict) -> list[tuple[str, str | None, bool]]:
    """Each contact detail: its label, its value and whether members may see it."""
    address = person["address"]
    return [
        (label, value, bool(value and person["is_listed"] and person[key]))
        for label, value, key in (
            ("Mobile", person["mobile"], "show_mobile"),
            ("Email", person["email"], "show_email"),
            ("Home address",
             address and address["text"], "show_address"),
        )
    ]


def agreement_text(person: dict) -> str:
    if not person["is_listed"]:
        return "Not to be listed in the directory"
    return f"{person['how_agreed']}, {show_date(person['agreed_date'])}"


def summary_rows(person: dict) -> list[tuple[str, str]]:
    """Everything stored about a person, as lines that can be compared."""
    rows = [("Name", person["name"]), ("Under 18", "Yes" if person["is_under_18"] else "No")]
    for label, value, shown in contact_rows(person):
        rows.append((label, value or "None"))
        rows.append((f"Show {label.lower()}", "Yes" if shown else "No"))
    return rows + [("Agreed", agreement_text(person))]


def request_text(person: dict) -> str:
    """What is waiting for an admin's approval, or nothing."""
    if person["is_waiting"]:
        return "waiting for approval"
    return {
        "change": "change waiting for approval", "remove": "removal waiting for approval",
    }.get(person["request"], "")


def picture(name: str, size: int) -> ft.Control:
    first, _, last = name.partition(" ")
    return avatar({"firstname": first, "lastname": last, "username": name}, size)


def heading(value: str) -> ft.Text:
    return ft.Text(value, size=14, weight=ft.FontWeight.W_500, color=MUTED)


def note(value: str) -> ft.Text:
    return ft.Text(value, size=14, color=MUTED)


def card(*controls: ft.Control) -> ft.Control:
    return ft.Container(
        content=ft.Column(
            list(controls), spacing=12, horizontal_alignment=ft.CrossAxisAlignment.STRETCH
        ),
        padding=16,
        bgcolor=ft.Colors.WHITE,
        border=ft.Border.all(1, BORDER),
        border_radius=12,
    )


def person_row(name: str, subtitle: str, on_click) -> ft.Control:
    return ft.Container(
        content=ft.Row(
            [
                picture(name, 42),
                ft.Column(
                    [
                        ft.Text(name, size=16, weight=ft.FontWeight.W_500, color=INK),
                        note(subtitle),
                    ],
                    spacing=2,
                    expand=True,
                ),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20),
            ],
            spacing=12,
        ),
        padding=ft.Padding.only(left=16, right=10, top=11, bottom=11),
        border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
        ink=True,
        on_click=on_click,
    )


def text_field(label: str, value: str | None = "", **options) -> ft.TextField:
    return ft.TextField(
        label=label, value=value or "", border_color="#8D9BB3", border_radius=8, **options
    )


def primary_button(label: str, on_click) -> ft.Control:
    return ft.FilledButton(
        label, height=50, bgcolor=BLUE, color=ft.Colors.WHITE, on_click=on_click
    )


def ask(page: ft.Page, question: str, explanation: str, on_yes, yes: str, no: str = "Cancel"):
    """Ask a question, and call `on_yes` if the answer is yes."""

    def confirmed(_e):
        page.pop_dialog()
        on_yes()

    page.show_dialog(ft.AlertDialog(
        modal=True,
        title=ft.Text(question, size=20),
        content=ft.Text(explanation),
        actions=[
            ft.TextButton(no, on_click=lambda _e: page.pop_dialog()),
            ft.TextButton(yes, on_click=confirmed),
        ],
    ))


def confirm_button(page: ft.Page, label: str, question: str, explanation: str, on_yes,
                   yes: str = "", no: str = "Cancel") -> ft.Control:
    """A red button that asks before it calls `on_yes`."""
    return ft.TextButton(
        label, style=ft.ButtonStyle(color=ft.Colors.RED_700),
        on_click=lambda _e: ask(page, question, explanation, on_yes, yes or label, no),
    )


class SwitchRow(ft.Container):
    """A labelled switch with a line under it."""

    def __init__(self, label: str, value: bool = False, subtitle: str = "", on_change=None):
        self.switch = ft.Switch(value=value, active_track_color=BLUE, on_change=on_change)
        words = [ft.Text(label, size=16, color=INK)] + ([note(subtitle)] if subtitle else [])
        super().__init__(
            content=ft.Row(
                [
                    ft.Column(words, spacing=2, expand=True),
                    # Names the switch for screen readers.
                    ft.Semantics(label=label, content=self.switch),
                ],
                spacing=16,
            ),
            padding=ft.Padding.symmetric(vertical=7),
            border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
        )

    @property
    def on(self) -> bool:
        return bool(self.switch.value)


class RelationshipPicker(ft.Column):
    """The relationships as boxes to tap, two in a row. `on_pick` is called after each tap."""

    def __init__(self, value: str):
        self.value, self.on_pick = value, None
        super().__init__(spacing=8)
        self._draw()

    def _pick(self, key: str):
        self.value = key
        self._draw()
        if self.on_pick:
            self.on_pick()

    def _draw(self):
        def box(key: str, label: str) -> ft.Control:
            on = key == self.value

            def pick(_e):
                self._pick(key)

            return ft.Semantics(
                label=label, button=True, selected=on, exclude_semantics=True, on_tap=pick,
                expand=True,
                content=ft.Container(
                    ft.Text(label, size=16, color="#0B4A9C" if on else INK,
                            weight=ft.FontWeight.W_600 if on else ft.FontWeight.W_500),
                    height=48, alignment=ft.Alignment.CENTER, border_radius=10, ink=True,
                    bgcolor="#DCE8F8" if on else ft.Colors.WHITE,
                    border=ft.Border.all(2, BLUE if on else LINE), on_click=pick,
                ),
            )

        boxes = [box(key, label) for key, label in RELATIONSHIPS.items()]
        self.controls = [ft.Row(boxes[n:n + 2], spacing=8) for n in range(0, len(boxes), 2)]


class DetailFields:
    """The mobile, email and address fields, shared by both forms."""

    def __init__(self, page: ft.Page, details: dict, places: dict):
        """`places` has the `countries` to choose from and the `home_country`."""
        address = details.get("address") or {}
        self.mobile = text_field("Mobile", details.get("mobile"), keyboard_type=ft.KeyboardType.PHONE)
        self.email = text_field("Email", details.get("email"), keyboard_type=ft.KeyboardType.EMAIL)
        self.line = text_field("Home address", address.get("line"), hint_text="House number and street")
        self.postcode = text_field(
            "Postcode", address.get("postcode"), expand=2,
            capitalization=ft.TextCapitalization.CHARACTERS,
        )
        self.town = text_field("Town or city", address.get("town"), expand=3, max_length=80,
                               counter="", capitalization=ft.TextCapitalization.WORDS)
        self.country = CountryField(
            page, places["countries"], address.get("country") or places["home_country"],
            on_change=self._mark_postcode)
        self._mark_postcode()
        self.controls = [
            self.mobile, self.email, self.country, self.line,
            ft.Row([self.town, self.postcode], spacing=10,
                   vertical_alignment=ft.CrossAxisAlignment.START),
        ]

    def _mark_postcode(self):
        self.postcode.helper = None if self.country.has_postcodes else "Not needed here"

    def read(self) -> dict | None:
        """The details typed, or None after marking what is wrong."""
        mobile, email, line, town, postcode = (
            (field.value or "").strip()
            for field in (self.mobile, self.email, self.line, self.town, self.postcode)
        )
        has_address = bool(line or town or postcode)
        self.mobile.error = (
            "Enter a phone number"
            if mobile and not re.fullmatch(r"\+?[0-9 ()-]{7,20}", mobile) else None
        )
        self.email.error = (
            "Enter an email address"
            if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) else None
        )
        self.line.error = "Enter the street" if has_address and not line else None
        self.postcode.error = (
            "Enter a postcode"
            if has_address and (postcode or self.country.has_postcodes)
            and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{2,9}", postcode) else None
        )
        self.town.error = (
            "Enter the town"
            if has_address and (len(town) < 2 or not any(c.isalpha() for c in town)) else None
        )
        if any((self.mobile.error, self.email.error, self.line.error, self.postcode.error,
                self.town.error)):
            return None
        return {
            "mobile": mobile or None,
            "email": email or None,
            "address": {
                "line": line, "town": town, "country": self.country.code, "postcode": postcode,
            }
            if has_address else None,
        }


class DirectoryScreens:
    def __init__(self, page: ft.Page, call_api, in_background,
                 on_open_family, on_open_form, on_form_closed, on_manage_family,
                 on_compare, on_confirmed):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.on_open_family = on_open_family
        self.on_open_form = on_open_form
        self.on_form_closed = on_form_closed
        self.on_manage_family = on_manage_family
        self.on_compare = on_compare
        self.on_confirmed = on_confirmed
        self.is_admin = False
        self.people: list[dict] = []
        self.family_title = ""
        self.admin_user: str | None = None
        self.admin_family: dict = {}
        self.requests: list[dict] = []
        # Those the member can share jobs with, by `party_id`.
        self.sharing: dict[int, dict] = {}
        self.accounts: list[dict] = []
        # Where the form goes back to: "admin_family", "my_family" or "requests".
        self.form_parent = ""

        self.search = ft.TextField(
            hint_text="Search by name",
            prefix_icon=ft.Icons.SEARCH,
            border_radius=8,
            border_color="#8D9BB3",
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            on_change=lambda _e: self._refresh_search(),
        )
        self.count_text = note("")
        self.rows = ft.ListView(expand=True)
        self.search_view = ft.Column(
            [
                ft.Container(
                    content=ft.Column(
                        [self.search, self.count_text],
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                        spacing=12,
                    ),
                    padding=ft.Padding.only(left=16, right=16, top=14, bottom=8),
                    border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
                ),
                self.rows,
                ft.Container(
                    content=ft.Text(
                        "Only people who agreed to be listed appear here. "
                        "For anyone else, please ask your church admin.",
                        size=14, color=MUTED, text_align=ft.TextAlign.CENTER,
                    ),
                    padding=ft.Padding.symmetric(horizontal=24, vertical=12),
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=0,
            expand=True,
            visible=False,
        )
        (
            self.family_view, self.listing_view, self.admin_family_view, self.form_view,
            self.my_family_view, self.requests_view,
        ) = (
            ft.Column(
                spacing=16, horizontal_alignment=ft.CrossAxisAlignment.STRETCH, visible=False
            )
            for _ in range(6)
        )
        self.views = (
            self.search_view, self.family_view, self.listing_view,
            self.admin_family_view, self.form_view, self.my_family_view, self.requests_view,
        )

    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        self.people, self.requests, self.accounts = [], [], []
        self.admin_user, self.admin_family, self.sharing = None, {}, {}
        self.search.value = ""
        self._draw_search()
        for view in self.views[1:]:
            view.controls = []

    # --- Search ---
    def load(self, name: str = "") -> bool:
        """`name` is what to look for, if the search was typed on another screen."""
        self.search.value = name or self.search.value
        people = self.call_api("GET", "/directory")
        if people is None:
            return False
        self.people = people
        self._draw_search()
        return True

    def _refresh_search(self):
        self._draw_search()
        self.page.update()

    def _draw_search(self):
        found = find_people(self.people, self.search.value or "")
        self.count_text.value = f"{len(found)} {'person' if len(found) == 1 else 'people'}"
        self.rows.controls = [
            person_row(
                p["name"],
                f"Family: {', '.join(p['family'])}" if p["family"] else "See details",
                self.in_background(lambda _e, p=p: self._open_family(p["party_id"])),
            )
            for p in found
        ]

    # --- Family page ---
    def _open_family(self, party_id: int):
        family = self.call_api("GET", f"/directory/{party_id}")
        if family is None:
            return
        self.family_title = family_title(family)
        controls = [self._adult_card(adult) for adult in family["adults"]]
        if family["addresses"]:
            controls.append(card(
                heading("Home address"),
                *(ft.Text(a, size=16, color=INK, selectable=True) for a in family["addresses"]),
            ))
        if family["children"]:
            controls.append(card(
                heading("Children"),
                ft.Row(
                    [
                        ft.Row([picture(name, 40), ft.Text(name, size=16, color=INK)], tight=True)
                        for name in family["children"]
                    ],
                    wrap=True, spacing=24, run_spacing=12,
                ),
            ))
        if self.is_admin:
            controls.append(ft.OutlinedButton(
                "Edit or remove family members", height=48,
                on_click=self.in_background(lambda _e: self._manage(party_id)),
            ))
        controls.append(ft.Text(
            "For church members only. Please don’t share these details outside the church.",
            size=14, color=MUTED, text_align=ft.TextAlign.CENTER,
        ))
        self.family_view.controls = controls
        self.on_open_family()

    def _manage(self, party_id: int):
        """Open the family that an admin found in the directory."""
        login = self.call_api("GET", f"/admin/family/{party_id}/login")
        if login:
            self.on_manage_family(login["user_id"])

    def _adult_card(self, adult: dict) -> ft.Control:
        controls: list[ft.Control] = [
            ft.Row(
                [
                    picture(adult["name"], 48),
                    ft.Column(
                        [ft.Text(adult["name"], size=18, weight=ft.FontWeight.W_500, color=INK)]
                        + ([note(adult["relationship"])] if adult["relationship"] else []),
                        spacing=2, expand=True,
                    ),
                ],
                spacing=14,
            )
        ]
        for label, value in (("Mobile", adult["mobile"]), ("Email", adult["email"])):
            if value:
                controls.append(ft.Row([
                    ft.Text(label, size=16, color=MUTED),
                    ft.Text(value, size=16, color=INK, expand=True, selectable=True,
                            text_align=ft.TextAlign.RIGHT),
                ]))
        buttons = []
        if adult["mobile"]:
            number = re.sub(r"[^0-9+]", "", adult["mobile"])
            buttons += [("Call", ft.Icons.PHONE, f"tel:{number}"),
                        ("Text", ft.Icons.SMS_OUTLINED, f"sms:{number}")]
        if adult["email"]:
            buttons.append(("Email", ft.Icons.MAIL_OUTLINE, f"mailto:{adult['email']}"))
        if buttons:
            controls.append(ft.Row(
                [
                    ft.FilledTonalButton(
                        label, icon=icon, url=url, height=44, expand=True,
                        bgcolor="#E3EEFC", color="#0B4A9C",
                        style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=8)),
                    )
                    for label, icon, url in buttons
                ],
                spacing=8,
            ))
        else:
            controls.append(note("No contact details shared."))
        return card(*controls)

    # --- My directory listing ---
    def load_listing(self, only_to_confirm: bool = False) -> bool:
        """`only_to_confirm`: only if someone else entered these details."""
        listing = self.call_api("GET", "/directory/me")
        if listing is None or (only_to_confirm and not listing["needs_confirming"]):
            return False
        self._draw_listing(listing)
        return True

    def _draw_listing(self, listing: dict):
        if listing["is_under_18"]:
            self.listing_view.controls = [
                ft.Text(
                    "You are under 18, so a parent chooses whether your first name is shown "
                    "on your family’s page.",
                    size=16, color=MUTED,
                )
            ]
            return
        to_confirm = listing["needs_confirming"]
        fields = DetailFields(self.page, listing, listing)
        listed = SwitchRow(
            "List me in the directory", listing["is_listed"],
            "Off hides your name and all your details",
        )
        adult = SwitchRow("I am 18 or over", False, "Needed before you can be listed")
        adult.visible = listing["is_under_18"] is None
        shows = {
            "show_mobile": SwitchRow("Show my mobile", listing["show_mobile"]),
            "show_email": SwitchRow("Show my email", listing["show_email"]),
            "show_address": SwitchRow(
                "Show my home address", listing["show_address"],
                "Shown only if your husband or wife agrees too. One of you can enter it for both." if listing["has_spouse"] else "",
            ),
        }
        children = {
            child["party_id"]: SwitchRow(child["name"], child["is_listed"])
            for child in listing["children"]
        }

        def save(_e):
            details = fields.read()
            if details is None:
                self.page.update()
                return
            saved = self.call_api(
                "PUT", "/directory/me",
                {
                    **details,
                    "is_listed": listed.on,
                    "is_adult": adult.on,
                    **{key: row.on for key, row in shows.items()},
                    "children": [
                        {"party_id": key, "is_listed": row.on} for key, row in children.items()
                    ],
                },
                done="Saved.",
            )
            if saved is None:
                return
            if to_confirm:
                self.on_confirmed()
            else:
                self._draw_listing(saved)
                self.page.update()

        controls = [
            ft.Text(
                f"Welcome, {listing['name'].split()[0]}",
                size=22, weight=ft.FontWeight.BOLD, color=INK,
            ),
            ft.Text(
                "Please check your details and choose what other members can see."
                if listing["is_own_entry"] else
                f"{listing['added_by'] or 'A church admin'} added these details for you. Please "
                "check them and choose what other members can see.",
                size=16, color=MUTED,
            ),
        ] if to_confirm else [
            ft.Text(
                f"{listing['name']}, choose what other members of your church can see. "
                "You can change this at any time.",
                size=16, color=MUTED,
            ),
        ]
        controls += [
            ft.Column([listed, adult], spacing=0),
            heading("My details"),
            *fields.controls,
            ft.Column(list(shows.values()), spacing=0),
        ]
        if children:
            controls += [
                heading("My children (first name only)"),
                ft.Column(list(children.values()), spacing=0),
                note("Please ask older children before you list them."),
            ]
        controls.append(primary_button(
            "Confirm my details" if to_confirm else "Save my choices", self.in_background(save)
        ))
        if to_confirm:
            controls.append(note(
                "Until you confirm, members see what was agreed for you. After that, only you "
                "choose what is shown."
            ))
        self.listing_view.controls = controls

    # --- An admin's view of a member's family ---
    def load_admin_family(self, user_id: str | None) -> bool:
        if user_id is None:  # The session ended.
            return False
        family = self.call_api("GET", f"/admin/members/{user_id}/family")
        if family is None:
            return False
        self.admin_user, self.admin_family = user_id, family
        self.form_parent = "admin_family"
        rows = [
            person_row(
                m["name"],
                f"{relationship_of(m)}, " + (
                    request_text(m)
                    or ("in the directory" if m["is_listed"] else "not in the directory")
                ),
                self.in_background(lambda _e, m=m: self._open_waiting(m["party_id"]))
                if request_text(m) else lambda _e, m=m: self._open_person(m),
            )
            for m in family["members"]
        ]
        self.admin_family_view.controls = [
            ft.Text(f"{family['name']}’s family", size=22, weight=ft.FontWeight.BOLD, color=INK),
            ft.Column(rows, spacing=0) if rows else note("No family members added yet."),
            primary_button("Add family member", lambda _e: self._open_new(family)),
            note(f"{family['name']} chooses their own details in “My directory listing”."),
        ]
        if family["duplicates"]:
            self.admin_family_view.controls += [
                heading("Possible duplicates"),
                *(self._duplicate(pair) for pair in family["duplicates"]),
            ]
        return True

    def _duplicate(self, pair: dict) -> ft.Control:
        """Someone who may be the same person as `a`, for an admin to compare."""
        a, b = pair["a"], pair["b"]
        place = f"{b['relationship'].capitalize()} of {b['family_of']}" if b["family_of"] else None
        about = [place, f"signs in with {b['username']}" if b["username"] else "no app login"]
        return card(
            ft.Text(
                f"{a['name']} may be entered twice", size=16, weight=ft.FontWeight.W_500, color=INK
            ),
            ft.Text(
                f"{', '.join(pair['reasons'])}. The other record: {b['name']}, "
                f"{', '.join(filter(None, about))}.",
                size=14, color=AMBER,
            ),
            ft.OutlinedButton(
                "Compare", height=44,
                on_click=self.in_background(lambda _e: self.on_compare(pair)),
            ),
        )

    # --- A member's own family ---
    def load_my_family(self) -> bool:
        family = self.call_api("GET", "/directory/my-family")
        if family is None:
            return False
        self.form_parent = "my_family"
        if family["is_under_18"]:
            self.my_family_view.controls = [
                ft.Text("You are under 18, so a parent adds your family.", size=16, color=MUTED)
            ]
            return True
        self.sharing = {p["party_id"]: p for p in family["sharing"]}

        def about(m: dict) -> str:
            if m["party_id"] in self.sharing and not request_text(m):
                return sharing_state(self.sharing[m["party_id"]])
            return request_text(m) or (
                "manages their own details" if m["has_login"] and not m["is_under_18"]
                else "approved")

        def group(name: str, is_household: bool) -> list[ft.Control]:
            rows = [
                person_row(
                    m["name"], f"{relationship_of(m)}, {about(m)}",
                    lambda _e, m=m: self._open_own(family, m),
                )
                for m in family["members"]
                if (m["relationship"] in HOUSEHOLD) == is_household
            ]
            return [heading(name), ft.Column(rows, spacing=0)] if rows else []

        groups = [*group("Husband or wife, and children", True),
                  *group("Parents and other relatives", False)]
        in_family = {m["party_id"] for m in family["members"]}
        others = [p for p in family["sharing"] if p["party_id"] not in in_family]
        if others:
            groups += [heading("Has you in their family"), ft.Column([
                person_row(p["name"], sharing_state(p).capitalize(),
                           lambda _e, p=p: self._open_sharing(p))
                for p in others
            ], spacing=0)]
        self.my_family_view.controls = [
            ft.Text(
                "Add your husband or wife, children, parents and other relatives. Tap someone to "
                "change or remove them. A church admin approves each change.",
                size=16, color=MUTED,
            ),
            *(groups or [note("No family members added yet.")]),
            primary_button("Add family member", lambda _e: self._open_new(family)),
        ]
        return True

    def _open_own(self, family: dict, person: dict):
        path = f"/directory/my-family/{person['party_id']}"
        if person["request"] == "remove":
            self.form_view.controls = [
                *self._person_heading(person, "removal waiting for approval"),
                note(
                    "They stay in the directory with their own app login, unless they turn that "
                    "off themselves." if person["has_login"] else
                    "They are already hidden from the directory. Their details will be deleted "
                    "when an admin approves."
                ),
                primary_button(
                    "Keep in my family",
                    self.in_background(lambda _e: self._send("DELETE", f"{path}/change")),
                ),
            ]
        elif person["has_login"]:
            self.form_view.controls = [
                *self._person_heading(
                    person, "approved" if person["is_under_18"] else "manages their own details"),
                note(
                    "They have their own app login, so they choose what to show and you can’t "
                    "change their details. You can still ask to remove them from your family."
                ),
                *self._sharing_box(self.sharing.get(person["party_id"])),
                self._ask_removal_button(person),
            ]
        else:
            self._draw_form(family, person)
        self.on_open_form("Family member")

    def _open_sharing(self, person: dict):
        """Someone who has the member in their family, but is not in the member's own."""
        self.form_view.controls = [
            ft.Text(person["name"], size=22, weight=ft.FontWeight.BOLD, color=INK),
            ft.Text(sharing_reason(person), size=16, color=MUTED),
            *self._sharing_box(person),
            note("If this is not right, please tell your church admin."),
        ]
        self.on_open_form("Family member")

    def _sharing_box(self, person: dict | None) -> list[ft.Control]:
        """The question or the switch about sharing jobs, for an adult with a login."""
        if person is None:
            return []
        path = f"/directory/my-family/{person['party_id']}/sharing"

        def send(is_sharing: bool):
            return self.in_background(
                lambda _e: self._send("PUT", path, {"is_sharing": is_sharing}))

        if person["i_share"] is None:
            return [card(
                ft.Text(sharing_question(person), size=16, color=INK), note(SHARING),
                primary_button("Yes, share", send(True)),
                ft.OutlinedButton("No, thanks", height=48, on_click=send(False)),
            )]
        state = sharing_state(person)
        return [card(SwitchRow(
            "Share jobs with each other", person["i_share"], f"{state[0].upper()}{state[1:]}",
            send(not person["i_share"])), note(SHARING))]

    def _person_heading(self, person: dict, state: str) -> list[ft.Control]:
        return [
            ft.Text(person["name"], size=22, weight=ft.FontWeight.BOLD, color=INK),
            ft.Text(f"{relationship_of(person)}, {state}", size=16, color=MUTED),
        ]

    def _ask_removal_button(self, person: dict) -> ft.Control:
        return self._confirm_button(
            "Remove from my family", f"Remove {person['name']} from your family?",
            "A church admin approves this first. Their app login and their own listing stay as "
            "they are."
            if person["has_login"] else
            "They are hidden from the directory straight away. Their details are deleted when a "
            "church admin approves.",
            "DELETE", f"/directory/my-family/{person['party_id']}", yes="Remove",
        )

    # --- Members' requests, for an admin ---
    def load_requests(self) -> bool:
        found = self.call_api("GET", "/admin/family-requests")
        if found is None:
            return False
        self.requests, self.accounts = found["requests"], found["accounts"]
        self.form_parent = "requests"
        rows = [
            person_row(
                request["name"],
                {"add": "New", "change": "Change", "remove": "Remove"}[request["kind"]]
                + f": {relationship_of(request).lower()} of {request['family_of']}",
                lambda _e, request=request: self._open_request(request, found["accounts"]),
            )
            for request in self.requests
        ]
        self.requests_view.controls = [
            ft.Text(
                "Members asked for these changes to their families. New people and new details are "
                "shown only after you approve them.",
                size=16, color=MUTED,
            ),
            ft.Column(rows, spacing=0),
        ] if rows else [ft.Text("Nobody is waiting for approval.", size=16, color=MUTED)]
        return True

    def open_request(self, party_id: int):
        """Open one of the requests that `load_requests` found, if it still waits."""
        request = next((r for r in self.requests if r["party_id"] == party_id), None)
        if request:
            self._open_request(request, self.accounts)

    def _open_waiting(self, party_id: int):
        """Open a request from the member's family."""
        found = self.call_api("GET", "/admin/family-requests")
        for request in found["requests"] if found else []:
            if request["party_id"] == party_id:
                self._open_request(request, found["accounts"])

    def _open_request(self, request: dict, accounts: list[dict]):
        {"add": self._draw_new_person, "change": self._draw_change, "remove": self._draw_removal}[
            request["kind"]
        ](request, accounts)
        self.on_open_form("Family request")

    def _draw_new_person(self, request: dict, accounts: list[dict]):
        young = request["is_under_18"]
        rows = [
            self._detail_row(f"{label}, {'will be shown' if shown else 'will not be shown'}", value)
            for label, value, shown in contact_rows(request) if value
        ]
        if not (request["mobile"] or request["email"]):
            rows.insert(0, self._detail_row("Mobile and email", "Not given"))
        if young:
            rows = [note("Under 18. Only the first name is shown, on the family’s page.")]
        account = ft.Dropdown(
            label="Their app login",
            value=request["suggested_user_id"] or NO_LOGIN,
            options=[ft.DropdownOption(key=NO_LOGIN, text="No app login")] + [
                ft.DropdownOption(key=a["user_id"], text=f"{a['name']} ({a['username']})")
                for a in accounts
            ],
            border_color="#8D9BB3", border_radius=8, menu_height=320, expand=True,
        )
        self.form_view.controls = [
            self._request_heading(request, "Added"),
            card(*rows, self._detail_row(
                "What a parent agreed to" if young else "How they agreed", agreement_text(request)
            )),
            *(self._duplicate(pair) for pair in request["duplicates"]),
            ft.Row([account]),
            note(
                "If they sign in to the app themselves, choose their login. Their own details and "
                "choices are then used instead of these, and only they answer for their jobs on "
                f"the rota. Without a login, {request['requested_by'] or 'the member'} can say if "
                "they can’t do a job."
                if not young else
                "If this child signs in to the app, choose their login. A parent then chooses "
                "again in “My directory listing”."
            ),
            *self._decision_buttons(
                request, "Approve", "Decline", f"Decline {request['name']}?",
                "The details entered will be deleted.",
                login=lambda: None if account.value == NO_LOGIN else account.value,
            ),
        ]

    def _draw_change(self, request: dict, _accounts: list[dict]):
        """What a member wants to change, with only the lines that differ."""
        new = {**request["new"], "name": f"{request['new']['first_name']} "
                                         f"{request['new']['last_name']}"}
        rows = [
            self._detail_row(label, f"{after} (was: {before})")
            for (label, before), (_label, after) in zip(
                summary_rows(request), summary_rows(new), strict=True
            )
            if before != after
        ]
        self.form_view.controls = [
            self._request_heading(request, "Change asked"),
            card(*(rows or [note("Nothing is different from what is stored now.")])),
            *self._decision_buttons(
                request, "Approve change", "Decline", "Decline this change?",
                f"{request['name']}’s details stay as they were.",
            ),
        ]

    def _draw_removal(self, request: dict, _accounts: list[dict]):
        self.form_view.controls = [
            self._request_heading(request, "Removal asked"),
            card(note(
                "They have an app login. Approving takes them out of this family. Their login and "
                "their own listing stay as they are."
                if request["user_id"] else
                "They are already hidden from the directory. Approving deletes their details and "
                "what they agreed to."
            )),
            *self._decision_buttons(
                request, "Approve removal", "Decline", "Decline this removal?",
                f"{request['name']} stays in the family."
                if request["user_id"] or not request["is_listed"] else
                f"{request['name']} stays in the family and is shown in the directory again.",
            ),
        ]

    def _detail_row(self, label: str, value: str) -> ft.Control:
        return ft.Column(
            [note(label), ft.Text(value, size=16, color=INK, selectable=True)], spacing=2
        )

    def _request_heading(self, request: dict, what: str) -> ft.Control:
        return ft.Column([
            ft.Text(request["name"], size=22, weight=ft.FontWeight.BOLD, color=INK),
            ft.Text(
                f"{relationship_of(request)} of {request['family_of']}",
                size=16, color=MUTED,
            ),
            note(f"{what} by {request['requested_by'] or 'a member'} "
                 f"on {show_date(request['requested_on'][:10])}"),
        ], spacing=4)

    def _decision_buttons(self, request: dict, yes: str, no: str, question: str,
                          explanation: str, login=lambda: None) -> list[ft.Control]:
        path = f"/admin/family-requests/{request['party_id']}"

        def approve(_e):
            self._send("POST", f"{path}/approve",
                       {"changed_at": request["changed_at"], "user_id": login()})

        return [
            primary_button(yes, self.in_background(approve)),
            self._confirm_button(
                no, question,
                f"{explanation} The app does not send a message, so please tell "
                f"{request['requested_by'] or 'the member'} why.",
                "POST", f"{path}/decline",
            ),
        ]

    # --- The form for a family member ---
    def _open_new(self, family: dict):
        self._draw_form(family, None)
        self.on_open_form("Add family member")

    def _open_person(self, person: dict):
        if person["user_id"]:
            self._draw_person_with_login(person)
        else:
            self._draw_form(self.admin_family, person)
        self.on_open_form("Family member")

    def _draw_person_with_login(self, person: dict):
        controls = [
            ft.Text(person["name"], size=22, weight=ft.FontWeight.BOLD, color=INK),
            ft.Text(
                f"{relationship_of(person)}, "
                + ("in the directory" if person["is_listed"] else "not in the directory"),
                size=16, color=MUTED,
            ),
            note(
                "They have an app login and are under 18, so a parent chooses for them "
                "in “My directory listing”."
                if person["is_under_18"] else
                "They have an app login, so they choose what to show in “My directory listing”."
            ),
        ]
        if person["is_listed"]:
            controls.append(ft.OutlinedButton(
                "Hide from the directory", height=48,
                on_click=self.in_background(
                    lambda _e: self._send("POST", f"/admin/family/{person['party_id']}/hide")
                ),
            ))
        controls.append(self._remove_button(person))
        self.form_view.controls = controls

    def _draw_form(self, family: dict, person: dict | None):
        """The form for a new family member, or for one without a login."""
        new = person is None
        person = person or {}
        own = self.form_parent == "my_family"

        kind = RelationshipPicker(person.get("relationship") or (
            "child" if any(m["relationship"] in ("husband", "wife") for m in family["members"])
            else "wife"))
        related = text_field("How are they related?", person.get("relationship_name"),
                             hint_text="Such as grandmother or uncle", max_length=40)
        adults_only = note("For adults only. Someone under 18 is added by their own parent.")
        share_note = note(
            "If they have their own app login, they are asked whether to share jobs. If they say "
            "yes, you see each other’s jobs in Family rota.")
        account = ft.Dropdown(
            label="App login",
            value=NO_LOGIN,
            options=[ft.DropdownOption(key=NO_LOGIN, text="No app login")]
            + [
                ft.DropdownOption(key=a["user_id"], text=f"{a['name']} ({a['username']})")
                for a in family.get("accounts", [])
            ],
            border_color="#8D9BB3", border_radius=8, menu_height=320, expand=True,
        )
        first = text_field("First name", person.get("first_name"), expand=True)
        last = text_field("Last name", person.get("last_name"), expand=True)
        under_18 = SwitchRow("Under 18", person.get("is_under_18", True),
                             "Only their first name can be shown")
        fields = DetailFields(self.page, person, family)
        no_contact = SwitchRow(
            "I don’t have their mobile or email", False,
            "Your admin will check if they are in the church already",
        )
        agreed_heading = heading("")
        listed = SwitchRow("Be listed in the directory", person.get("is_listed", False))
        shows = {
            "show_mobile": SwitchRow("Show mobile", person.get("show_mobile", False)),
            "show_email": SwitchRow("Show email", person.get("show_email", False)),
            "show_address": SwitchRow(
                "Show home address", person.get("show_address", False),
                "Shown only if both husband and wife agree. One of them can enter it for both.",
            ),
        }
        how = text_field("How they agreed", person.get("how_agreed"), hint_text="In person")
        when = text_field(
            "Date they agreed",
            show_date(person["agreed_date"]) if person.get("agreed_date") else "",
            hint_text="DD/MM/YYYY", keyboard_type=ft.KeyboardType.DATETIME,
        )
        login_note = note("They choose what to show themselves, in “My directory listing”.")
        name_row = ft.Row([first, last], spacing=10)
        details_box = ft.Column(
            fields.controls, spacing=16, horizontal_alignment=ft.CrossAxisAlignment.STRETCH
        )
        shows_box = ft.Column(list(shows.values()), spacing=0)
        agreement = ft.Column(
            [agreed_heading, listed, shows_box, how, when], spacing=12,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )

        def is_child() -> bool:
            return kind.value == "child"

        def is_young() -> bool:
            return is_child() and under_18.on

        def arrange(_e=None):
            linked = account.value != NO_LOGIN
            under_18.visible = is_child()
            adults_only.visible = new and kind.value not in HOUSEHOLD
            share_note.visible = own and new and not is_young() and (
                kind.value not in ("husband", "wife"))
            related.visible = new and kind.value == "other"
            name_row.visible = agreement.visible = not linked
            details_box.visible = not linked and not is_young()
            no_contact.visible = own and new and not is_young()
            shows_box.visible = listed.on and not is_young()
            how.visible = when.visible = listed.on and not (own and is_young())
            login_note.visible = linked
            login_note.value = (
                "A parent chooses for them, in “My directory listing”." if is_young()
                else "They choose what to show themselves, in “My directory listing”."
            )
            agreed_heading.value = (
                "What you agree to as a parent" if own and is_young()
                else "What a parent agreed to" if is_young() else "What this person agreed to"
            )

        def redraw(_e=None):
            arrange()
            self.page.update()

        kind.on_pick = account.on_select = redraw
        under_18.switch.on_change = listed.switch.on_change = redraw

        def read() -> dict | None:
            """What to send, or None after marking what is wrong."""
            related.error = None
            if related.visible and not (related.value or "").strip():
                related.error = "Such as grandmother or uncle"
                return None
            if new and account.value != NO_LOGIN:
                return {"user_id": account.value, "is_under_18": is_young()}
            first.error = None if (first.value or "").strip() else "Enter a name"
            last.error = None if (last.value or "").strip() else "Enter a name"
            agreed = parse_date(when.value or "")
            how.error = when.error = None
            if how.visible:
                how.error = None if (how.value or "").strip() else "Such as: in person"
                when.error = None if agreed else "Enter a date such as 20/12/2026"
            details = {} if is_young() else fields.read()
            if details is None or any((first.error, last.error, how.error, when.error)):
                return None
            if no_contact.visible and not (details["mobile"] or details["email"] or no_contact.on):
                fields.mobile.error = "Enter a mobile or email, or turn on the switch below"
                return None
            return {
                **details,
                "first_name": first.value.strip(),
                "last_name": last.value.strip(),
                "is_under_18": is_young(),
                "is_listed": listed.on,
                **{key: listed.on and not is_young() and row.on for key, row in shows.items()},
                "how_agreed": (how.value or "").strip() if how.visible else "",
                "agreed_date": agreed.isoformat() if how.visible else None,
                "has_no_contact": no_contact.visible and no_contact.on,
            }

        def save(_e):
            body = read()
            if body is None:
                self.page.update()
            elif new:
                body["relationship"] = kind.value
                if related.visible:
                    body["relationship_name"] = related.value.strip()
                self._send("POST", "/directory/my-family" if own
                           else f"/admin/members/{self.admin_user}/family", body)
            else:
                self._send("PUT", f"/directory/my-family/{person['party_id']}" if own
                           else f"/admin/family/{person['party_id']}", body)

        arrange()
        controls: list[ft.Control] = [
            ft.Text(
                "Please ask adults before you add or change them. If they use the app themselves, your "
                "admin will connect their login."
                if own else f"{family['name']}’s family",
                size=16, color=MUTED,
            )
        ]
        if new:
            controls += [heading("How are they related to you?" if own else "Relationship"), kind,
                         related, adults_only, share_note,
                         *([] if own else [ft.Row([account])])]
        controls += [
            login_note, name_row, under_18, details_box, no_contact, agreement,
            primary_button("Send for approval" if own else "Save family member", self.in_background(save)),
        ]
        if own and person.get("request") == "change":
            controls.append(ft.OutlinedButton(
                "Cancel this change", height=48,
                on_click=self.in_background(lambda _e: self._send(
                    "DELETE", f"/directory/my-family/{person['party_id']}/change")),
            ))
        if not new:
            controls.append(
                self._ask_removal_button(person) if own and not person["is_waiting"]
                else self._confirm_button(
                    "Cancel this request", f"Cancel the request for {person['name']}?",
                    "The details you entered will be deleted.",
                    "DELETE", f"/directory/my-family/{person['party_id']}", yes="Delete",
                    no="Keep",
                ) if own else self._remove_button(person)
            )
        self.form_view.controls = controls

    def _send(self, method: str, path: str, body: dict | None = None):
        """Save a change, then go back to the family."""
        if self.call_api(method, path, body) is not None:
            self.on_form_closed()

    def _remove_button(self, person: dict) -> ft.Control:
        return self._confirm_button(
            "Remove from this family", f"Remove {person['name']} from this family?",
            "Their app login and their own listing stay as they are."
            if person["user_id"] else
            "Their details and what they agreed to will be deleted.",
            "DELETE", f"/admin/members/{self.admin_user}/family/{person['party_id']}",
            yes="Remove",
        )

    def _confirm_button(self, label: str, question: str, explanation: str,
                        method: str, path: str, yes: str = "", no: str = "Cancel") -> ft.Control:
        """A red button that asks before it sends the change."""
        return confirm_button(
            self.page, label, question, explanation,
            lambda: self.in_background(self._send)(method, path), yes, no,
        )
