"""The church details screen and its form, for admins.

`mobile_app.py` creates one `ChurchScreens` and opens it with `show_details`.
"""

import re
from datetime import date

import flet as ft

from directory_screens import DetailFields, card, note, primary_button, text_field
from member_screens import BLUE, INK, MUTED
from rota_screens import dropdown, form_view


def bare_website(address: str) -> str:
    """The website as people say it, such as "example.com"."""
    return re.sub(r"^https?://(www\.)?", "", address, flags=re.IGNORECASE).rstrip("/")


def fact(label: str, value: str | None) -> ft.Control:
    return ft.Row(
        [
            ft.Text(label, size=15, color=MUTED, width=120),
            ft.Text(value or "Not added", size=15, color=INK if value else MUTED, expand=True,
                    text_align=ft.TextAlign.RIGHT, selectable=bool(value)),
        ],
        vertical_alignment=ft.CrossAxisAlignment.START,
    )


def passage(label: str, value: str | None) -> ft.Control:
    return ft.Column(
        [note(label), ft.Text(value or "Not added", size=15, color=INK if value else MUTED)],
        spacing=4,
    )


class ChurchScreens:
    def __init__(self, page: ft.Page, call_api, in_background, show_screen, show_home):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.show_home = show_home
        self.details_view = form_view()
        self.form = form_view()
        self.views = [self.details_view, self.form]

    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        for view in self.views:
            view.controls = []

    def show_details(self, _e=None):
        church = self.call_api("GET", "/admin/church")
        if church is None:
            return
        faith = ", ".join(filter(None, (church["religion"], church["denomination"])))
        self.details_view.controls = [
            ft.Row(
                [
                    ft.Icon(ft.Icons.CHURCH_OUTLINED, size=44, color=BLUE),
                    ft.Column(
                        [
                            ft.Text(church["name"], size=20, weight=ft.FontWeight.BOLD, color=INK),
                            ft.Text(faith or "Faith not added yet", size=15, color=MUTED),
                        ],
                        spacing=2, expand=True,
                    ),
                ],
                spacing=14,
            ),
            card(
                fact("Founded", str(church["founded"]) if church["founded"] else None),
                fact("Charity number", church["charity_number"]),
                *([fact("Part of", ", ".join(church["part_of"]))] if church["part_of"] else []),
            ),
            card(
                note("Contact"),
                fact("Email", church["email"]),
                fact("Phone", church["phone"]),
                fact("Website", bare_website(church["website"] or "")),
                fact("Address", church["address_text"]),
            ),
            card(
                passage("Vision", church["vision"]),
                passage("Mission", church["mission"]),
                passage("Statement of faith", church["statement_of_faith"]),
            ),
            primary_button(
                "Edit church details", self.in_background(lambda _e: self._show_form(church))
            ),
        ]
        self.show_screen(self.details_view, "Church details", on_back=self.show_home)

    def _show_form(self, church: dict):
        options = self.call_api("GET", "/admin/church/options")
        if options is None:
            return
        religion = dropdown("Religion", options["religions"], church["religion_id"])
        denomination = dropdown("Denomination", [], church["denomination_id"])

        def fill_denominations():
            denomination.options = [ft.DropdownOption(key="none", text="None")] + [
                ft.DropdownOption(key=str(d["id"]), text=d["name"])
                for d in options["denominations"] if str(d["religion_id"]) == religion.value
            ]
            if denomination.value not in [option.key for option in denomination.options]:
                denomination.value = "none"

        def religion_chosen(_e):
            fill_denominations()
            self.page.update()

        religion.on_select = religion_chosen
        fill_denominations()

        founded = text_field("Year founded", str(church["founded"] or ""),
                             keyboard_type=ft.KeyboardType.NUMBER, expand=2)
        charity = text_field("Charity number", church["charity_number"], expand=3)
        # The same fields as for a person, with the church's phone in place of a mobile.
        contact = DetailFields(self.page, {**church, "mobile": church["phone"]}, options)
        contact.mobile.label, contact.line.label = "Phone", "Address"
        website = text_field("Website", bare_website(church["website"] or ""),
                             keyboard_type=ft.KeyboardType.URL, hint_text="example.com")
        texts = {
            key: text_field(label, church[key], multiline=True, min_lines=2, max_lines=8)
            for key, label in (("vision", "Vision"), ("mission", "Mission"),
                               ("statement_of_faith", "Statement of faith"))
        }

        def save(_e):
            year = (founded.value or "").strip()
            site = (website.value or "").strip()
            founded.error = (
                None if not year or (year.isdecimal() and 0 < int(year) <= date.today().year)
                else "Such as 1998"
            )
            website.error = (
                None if not site or re.fullmatch(r"(https?://)?[^\s/.]+(\.[^\s/.]+)+(/\S*)?", site)
                else "Such as example.com"
            )
            religion.error_text = None if religion.value else "Choose one"
            found = contact.read()
            if found is None or founded.error or website.error or not religion.value:
                self.page.update()
                return
            # Keep "http://" or "www." if the address was not changed here.
            same_site = site == bare_website(church["website"] or "")
            body = {
                "religion_id": int(religion.value),
                "denomination_id": None if denomination.value == "none" else int(denomination.value),
                "founded": int(year) if year else None,
                "charity_number": (charity.value or "").strip(),
                "phone": found["mobile"], "email": found["email"], "address": found["address"],
                "website": (church["website"] if same_site else site) or None,
                **{key: (field.value or "").strip() for key, field in texts.items()},
            }
            if self.call_api("PUT", "/admin/church", body) is not None:
                self.show_details()

        self.form.controls = [
            ft.Text(church["name"], size=22, weight=ft.FontWeight.BOLD, color=INK),
            ft.Row([religion]), ft.Row([denomination]),
            ft.Row([founded, charity], spacing=10, vertical_alignment=ft.CrossAxisAlignment.START),
            *contact.controls, website, *texts.values(),
            primary_button("Save church details", self.in_background(save)),
        ]
        self.show_screen(self.form, "Edit church details", on_back=self.show_details)
