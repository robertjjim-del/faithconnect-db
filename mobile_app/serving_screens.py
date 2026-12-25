"""The roles and safeguarding checks screens, for admins.

`mobile_app.py` creates one `ServingScreens` and opens it with `show_roles` or
`show_checks`. The backend works out the status of a check from its dates.
"""

from datetime import date

import flet as ft

from directory_screens import (
    confirm_button, note, parse_date, person_row, picture, primary_button, show_date,
    text_field,
)
from member_screens import AMBER, BLUE, INK, LINE, MUTED
from rota_screens import PersonPicker, add_button, dropdown, form_view, list_view, person_ids, section

# The text and background colour of each status. Any other status looks like Pending.
STATUS_COLORS = {
    "Active": ("#0B4A9C", "#DCE8F8"),
    "Pending": (AMBER, "#FDEBD0"),
    "Expired": ("#A11B1B", "#FBDCDC"),
}
FILTERS = {
    "All": lambda c: True,
    "Needs action": lambda c: c["needs_action"],
    "Active": lambda c: c["status"] == "Active" and not c["role_ended"],
}


def short_date(value: str) -> str:
    """Such as "9 Jan 2028"."""
    day = date.fromisoformat(value)
    return f"{day.day} {day:%b %Y}"


def role_dates(role: dict) -> str:
    """Such as "Trustee, since 1 Jan 2023"."""
    start, end = role["start"], role["end"]
    if start and end:
        return f"{role['role']}, {short_date(start)} to {short_date(end)}"
    if end:
        return f"{role['role']}, until {short_date(end)}"
    if start:
        word = "from" if date.fromisoformat(start) > date.today() else "since"
        return f"{role['role']}, {word} {short_date(start)}"
    return role["role"]


def check_dates(check: dict) -> str:
    if check["expires"]:
        word = "Expired" if check["status"] == "Expired" else "Until"
        return f"{word} {short_date(check['expires'])}"
    return f"Issued {short_date(check['issued'])}" if check["issued"] else "Not issued yet"


def serving_summary(count: int) -> str:
    if not count:
        return "Record who serves as what"
    return f"{count} {'person' if count == 1 else 'people'} serving"


def checks_summary(statuses: list[str]) -> str:
    """Such as "1 expired, 1 pending". The most serious comes first."""
    if not statuses:
        return "Nothing needs action"
    names = sorted(set(statuses), key=lambda s: (s != "Expired", s))
    return ", ".join(f"{statuses.count(name)} {name.lower()}" for name in names)


def date_field(label: str, value: str | None, **options) -> ft.TextField:
    return text_field(label, show_date(value) if value else "", hint_text="DD/MM/YYYY",
                      keyboard_type=ft.KeyboardType.DATETIME, expand=True, **options)


def read_date(field: ft.TextField, needed: bool = False) -> str | None:
    """The date typed, for the backend. Marks the field if it is not a date."""
    typed = (field.value or "").strip()
    found = parse_date(typed)
    field.error = None if found or not (typed or needed) else "Such as 20/12/2026"
    return found.isoformat() if found else None


class ServingScreens:
    def __init__(self, page: ft.Page, call_api, in_background, show_screen, show_home,
                 picker: PersonPicker):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.show_home = show_home
        self.picker = picker
        self.checks: list[dict] = []
        self.filter_name = "All"

        self.roles_view = list_view()
        self.filter_row = ft.Row(spacing=6, wrap=True, run_spacing=6)
        self.check_rows = ft.ListView(expand=True, padding=ft.Padding.only(bottom=88))
        self.checks_view = ft.Column(
            [
                ft.Container(
                    self.filter_row, padding=16, border=ft.Border.only(bottom=ft.BorderSide(1, LINE))
                ),
                self.check_rows,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=0, expand=True, visible=False,
        )
        self.form = form_view()
        self.views = [self.roles_view, self.checks_view, self.form]

    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        self.checks, self.filter_name = [], "All"
        self.roles_view.controls = []
        self.filter_row.controls = []
        self.check_rows.controls = []
        self.form.controls = []

    # --- Roles ---
    def show_roles(self, _e=None):
        found = self.call_api("GET", "/admin/serving")
        if found is None:
            return
        rows = {
            key: [
                person_row(r["name"], role_dates(r), lambda _e, r=r: self._show_role(r))
                for r in found[key]
            ]
            for key in ("now", "past")
        }
        self.roles_view.controls = [section("Serving now"), *rows["now"]] if rows["now"] else [
            ft.Container(
                ft.Text(
                    "Nobody has a role yet. Record who serves as what, such as Pastor or Trustee.",
                    size=16, color=MUTED,
                ),
                padding=16,
            )
        ]
        if rows["past"]:
            self.roles_view.controls += [section("Past roles"), *rows["past"]]
        self.show_screen(
            self.roles_view, "Roles", on_back=self.show_home, scroll=False,
            action=add_button("Give a role", self.in_background(self._choose_person)),
        )

    def _choose_person(self, _e=None):
        self.picker.show("Choose person", self._show_new_role, on_back=self.show_roles)

    def _show_new_role(self, person: dict):
        options = self.call_api("GET", "/admin/serving/options")
        if options is None:
            return
        role = dropdown("Role", options)
        start = date_field("First day", date.today().isoformat())

        def save(_e):
            role.error_text = None if role.value else "Choose one"
            first_day = read_date(start, needed=True)
            if not (role.value and first_day):
                self.page.update()
                return
            body = {**person_ids(person), "role_id": int(role.value), "start": first_day}
            if self.call_api("POST", "/admin/serving", body) is not None:
                self.show_roles()

        self.form.controls = [
            self._person(person["name"]),
            ft.Row([role]), ft.Row([start]),
            note("This records how they serve. It does not change what they can do in the app."),
            primary_button("Give this role", self.in_background(save)),
        ]
        self.show_screen(self.form, "Give a role", on_back=self._choose_person)

    def _show_role(self, role: dict):
        start = date_field("First day", role["start"])
        end = date_field("Last day", role["end"], helper="Empty while serving")
        path = f"/admin/serving/{role['id']}"

        def save(_e):
            first_day, last_day = read_date(start, needed=True), read_date(end)
            if first_day and last_day and last_day < first_day:
                end.error = "Must be later"
            if start.error or end.error:
                self.page.update()
            elif self.call_api("PUT", path, {"start": first_day, "end": last_day}) is not None:
                self.show_roles()

        def delete():
            if self.call_api("DELETE", path) is not None:
                self.show_roles()

        self.form.controls = [
            self._person(role["name"], role["role"]),
            ft.Row([start, end], spacing=10, vertical_alignment=ft.CrossAxisAlignment.START),
            primary_button("Save dates", self.in_background(save)),
            confirm_button(
                self.page, "Delete this role", f"Delete {role['role']} for {role['name']}?",
                "Only do this if it was a mistake. If they have stopped serving, enter the last "
                "day instead, so that it stays under past roles.",
                self.in_background(delete), yes="Delete",
            ),
        ]
        self.show_screen(self.form, "Role", on_back=self.show_roles)

    @staticmethod
    def _person(name: str, subtitle: str = "") -> ft.Control:
        words = [ft.Text(name, size=20, weight=ft.FontWeight.BOLD, color=INK)]
        if subtitle:
            words.append(ft.Text(subtitle, size=16, color=MUTED))
        return ft.Row([picture(name, 52), ft.Column(words, spacing=2, expand=True)], spacing=14)

    # --- Safeguarding checks ---
    def show_checks(self, _e=None):
        checks = self.call_api("GET", "/admin/checks")
        if checks is None:
            return
        self.checks = checks
        self._draw_checks()
        self.show_screen(
            self.checks_view, "Safeguarding checks", on_back=self.show_home, scroll=False,
            action=add_button("Add check", self.in_background(lambda _e: self._show_check(None))),
        )

    def _pick_filter(self, name: str):
        self.filter_name = name
        self._draw_checks()
        self.page.update()

    def _draw_checks(self):
        self.filter_row.controls = [self._filter_button(name) for name in FILTERS]
        found = [c for c in self.checks if FILTERS[self.filter_name](c)]
        self.check_rows.controls = [self._check_row(c) for c in found]
        if not found:
            self.check_rows.controls.append(ft.Container(
                ft.Text("No checks to show." if self.checks else "No checks yet.",
                        size=16, color=MUTED),
                padding=16,
            ))
        self.check_rows.controls.append(
            ft.Container(note("Only admins can see this page."), padding=16)
        )

    def _filter_button(self, name: str) -> ft.Control:
        chosen = name == self.filter_name
        return ft.Container(
            content=ft.Text(
                f"{name} {sum(map(FILTERS[name], self.checks))}", size=14,
                weight=ft.FontWeight.W_500, color=ft.Colors.WHITE if chosen else INK,
            ),
            bgcolor=BLUE if chosen else ft.Colors.WHITE,
            border=ft.Border.all(1, BLUE if chosen else "#B9C5D8"),
            border_radius=22,
            padding=ft.Padding.symmetric(horizontal=11, vertical=11),
            ink=True,
            on_click=lambda _e: self._pick_filter(name),
        )

    def _check_row(self, check: dict) -> ft.Control:
        color, background = STATUS_COLORS.get(check["status"], STATUS_COLORS["Pending"])
        return ft.Container(
            content=ft.Row(
                [
                    picture(check["name"], 42),
                    ft.Column(
                        [
                            ft.Text(check["name"], size=16, weight=ft.FontWeight.W_500, color=INK),
                            note(check["role"] + (", role ended" if check["role_ended"] else "")),
                            note(f"{check['type']}, {check['level']}"),
                            note(check_dates(check)),
                        ],
                        spacing=2, expand=True,
                    ),
                    ft.Container(
                        ft.Text(check["status"], size=13, weight=ft.FontWeight.W_500, color=color),
                        bgcolor=background, border_radius=12,
                        padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                    ),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20),
                ],
                spacing=12,
            ),
            padding=ft.Padding.only(left=16, right=10, top=11, bottom=11),
            border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
            ink=True,
            on_click=self.in_background(lambda _e: self._show_check(check)),
        )

    def _show_check(self, check: dict | None):
        """The form for a new check, or for changing one."""
        options = self.call_api("GET", "/admin/checks/options")
        if options is None:
            return
        old = check or {}
        role = dropdown("Person and role", options["roles"])
        kind = dropdown("Check", options["types"], old.get("type_id"))
        level = dropdown("Level", options["levels"], old.get("level_id"))
        issued = date_field("Issued", old.get("issued"), helper="Empty if waiting")
        expires = date_field("Expires", old.get("expires"), helper="If it has an end date")
        authority = text_field("Issued by", old.get("authority"), hint_text="Such as DBS")
        path = f"/admin/checks/{old.get('id')}"

        def save(_e):
            lists = [kind, level] if check else [role, kind, level]
            for field in lists:
                field.error_text = None if field.value else "Choose one"
            first, last = read_date(issued), read_date(expires)
            if first and first > date.today().isoformat():
                issued.error = "This is in the future"
            if last and not (first or issued.error):
                issued.error = "Enter this too"
            if first and last and last < first:
                expires.error = "Must be later"
            if issued.error or expires.error or not all(field.value for field in lists):
                self.page.update()
                return
            body = {
                "type_id": int(kind.value), "level_id": int(level.value), "issued": first,
                "expires": last, "authority": (authority.value or "").strip(),
            }
            saved = (
                self.call_api("PUT", path, body) if check else
                self.call_api("POST", "/admin/checks", {**body, "role_assignment_id": int(role.value)})
            )
            if saved is not None:
                self.show_checks()

        def delete():
            if self.call_api("DELETE", path) is not None:
                self.show_checks()

        if not check and not options["roles"]:
            self.form.controls = [ft.Text(
                "Every check belongs to a role. Give the person a role first, on the Roles page.",
                size=16, color=MUTED,
            )]
        else:
            self.form.controls = [
                self._person(check["name"], check["role"]) if check else ft.Row([role]),
                ft.Row([kind]), ft.Row([level]),
                ft.Row([issued, expires], spacing=10,
                       vertical_alignment=ft.CrossAxisAlignment.START),
                authority,
                note("Do not enter a certificate number or what the certificate says."),
                primary_button("Save check", self.in_background(save)),
            ]
            if check:
                self.form.controls.append(confirm_button(
                    self.page, "Delete this check",
                    f"Delete this {check['type']} check for {check['name']}?",
                    "The dates and level will be deleted for good.",
                    self.in_background(delete), yes="Delete",
                ))
        self.show_screen(
            self.form, "Safeguarding check" if check else "Add check", on_back=self.show_checks
        )
