"""The admin's member list and member details screens.

`mobile_app.py` creates one `MemberScreens` and shows `list_view` or
`details_view`. All requests go through the `call_api` function it passes in,
which adds the login token and shows any error to the admin.
"""

from datetime import datetime

import flet as ft

NAVY = "#174F8C"
BLUE = "#0F5FC4"
INK = "#14213D"
MUTED = "#55617A"
LINE = "#DCE3EE"
AMBER = "#8A4B00"
RED = "#B3261E"

NO_ROLE = "No role set"
NO_LOGIN = "No login"
FILTERS = {
    "All": lambda m: True,
    "Active": lambda m: m["is_active"],
    "Inactive": lambda m: not m["is_active"],
    "No role": lambda m: not m["role_name"],
}


def full_name(member: dict) -> str:
    """The member's name, or their username when no name is stored."""
    names = [(member[key] or "").strip() for key in ("firstname", "lastname")]
    return " ".join(name for name in names if name) or member["username"] or "Unnamed"


def initials(member: dict) -> str:
    words = full_name(member).split()
    return (words[0][0] + (words[-1][0] if len(words) > 1 else "")).upper()


def format_date(value: str | None, empty: str) -> str:
    """Show an API timestamp as a local date, such as "4 Oct 2026"."""
    if not value:
        return empty
    when = datetime.fromisoformat(value).astimezone()
    return f"{when.day} {when:%b %Y}"


def find_members(members: list[dict], search: str, filter_name: str) -> list[dict]:
    """Members that match both the filter and the name or email typed."""
    wanted = " ".join(search.lower().split())
    return [
        m
        for m in members
        if FILTERS[filter_name](m)
        and wanted in f"{full_name(m)} {m['username'] or ''}".lower()
    ]


def avatar(member: dict, size: int) -> ft.Control:
    return ft.Container(
        content=ft.Text(
            initials(member), size=size * 0.36, weight=ft.FontWeight.W_500, color="#0B4A9C"
        ),
        width=size,
        height=size,
        border_radius=size / 2,
        bgcolor="#DCE8F8",
        alignment=ft.Alignment.CENTER,
    )


def status_chip(member: dict) -> ft.Control:
    active = member["is_active"]
    return ft.Container(
        content=ft.Text(
            "Active" if active else "Inactive",
            size=13,
            weight=ft.FontWeight.W_500,
            color="#0B4A9C" if active else "#4A5160",
        ),
        bgcolor="#E3EEFC" if active else "#ECEEF2",
        border_radius=12,
        padding=ft.Padding.symmetric(horizontal=10, vertical=3),
    )


class MemberScreens:
    def __init__(self, page: ft.Page, call_api, in_background, on_open_member, on_open_family,
                 on_open_record, on_open_person, on_removed):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.on_open_member = on_open_member
        self.on_open_family = on_open_family
        self.on_open_record = on_open_record
        self.on_open_person = on_open_person
        self.on_removed = on_removed
        # People in the church who cannot sign in, such as someone's wife or child.
        self.people: list[dict] = []
        self.members: list[dict] = []
        self.roles: list[dict] = []
        self.current: dict | None = None
        self.filter_name = "All"

        self.search = ft.TextField(
            hint_text="Search name or email",
            prefix_icon=ft.Icons.SEARCH,
            border_radius=8,
            border_color="#8D9BB3",
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            on_change=lambda _e: self._refresh_list(),
        )
        self.filter_row = ft.Row(spacing=6, wrap=True, run_spacing=6)
        self.count_text = ft.Text("", size=14, color=MUTED)
        self.rows = ft.ListView(expand=True, padding=ft.Padding.only(bottom=88))
        self.list_view = ft.Column(
            controls=[
                ft.Container(
                    content=ft.Column(
                        [self.search, self.filter_row, self.count_text],
                        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                        spacing=12,
                    ),
                    padding=ft.Padding.only(left=16, right=16, top=14, bottom=8),
                    border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
                ),
                self.rows,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=0,
            expand=True,
            visible=False,
        )
        self.details_view = ft.Column(
            spacing=20,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            visible=False,
        )

    # --- Data ---
    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        self.members, self.roles, self.current, self.people = [], [], None, []
        self.search.value = ""
        self.filter_name = "All"
        self._draw_list()
        self.details_view.controls = []

    def load(self) -> bool:
        """Fetch the members again. Returns False if that failed."""
        members = self.call_api("GET", "/admin/members")
        if members is None:
            return False
        self.members = members
        self._draw_list()
        return True

    def load_people(self) -> bool:
        """Fetch the people without a login again. Returns False if that failed."""
        people = self.call_api("GET", "/admin/people-without-login")
        if people is None:
            return False
        self.people = people
        self._draw_list()
        return True

    # --- List ---
    def _refresh_list(self):
        self._draw_list()
        self.page.update()

    def _pick_filter(self, name: str):
        self.filter_name = name
        self._refresh_list()

    def _show_all(self):
        self.search.value = ""
        self._pick_filter("All")

    def _draw_list(self):
        if self.filter_name == NO_LOGIN and not self.people:
            self.filter_name = "All"
        self.filter_row.controls = [
            self._filter_button(name)
            for name in FILTERS
            # New members get the Member role, so "No role" is only for older accounts.
            if name != "No role" or name == self.filter_name or any(map(FILTERS[name], self.members))
        ]
        if self.people:
            self.filter_row.controls.append(self._filter_button(NO_LOGIN))
        if self.filter_name == NO_LOGIN:
            words = (self.search.value or "").lower().split()
            people = [p for p in self.people if all(w in p["name"].lower() for w in words)]
            self.count_text.value = "In your church, but can’t sign in to the app"
            self.rows.controls = [self._person_row(p) for p in people] or [self._no_match()]
            return
        found = find_members(self.members, self.search.value or "", self.filter_name)
        noun = "person" if len(found) == 1 else "people"
        self.count_text.value = f"{len(found)} {noun}, A to Z by surname"
        self.rows.controls = [self._row(m) for m in found] or [self._no_match()]

    def _filter_button(self, name: str) -> ft.Control:
        chosen = name == self.filter_name
        count = (
            len(self.people) if name == NO_LOGIN else sum(map(FILTERS[name], self.members))
        )
        return ft.Container(
            content=ft.Text(
                f"{name} {count}",
                size=14,
                weight=ft.FontWeight.W_500,
                color=ft.Colors.WHITE if chosen else INK,
            ),
            bgcolor=BLUE if chosen else ft.Colors.WHITE,
            border=ft.Border.all(1, BLUE if chosen else "#B9C5D8"),
            border_radius=22,
            padding=ft.Padding.symmetric(horizontal=11, vertical=11),
            ink=True,
            on_click=lambda _e: self._pick_filter(name),
        )

    def _row(self, member: dict) -> ft.Control:
        name = full_name(member) + (" (you)" if member["is_you"] else "")
        role = member["role_name"]
        return self._list_row(
            member, name, role or NO_ROLE, INK if role else AMBER, status_chip(member),
            lambda _e: self.open(member),
        )

    def _person_row(self, person: dict) -> ft.Control:
        first, _, last = person["name"].partition(" ")
        place = person["relationship"]
        return self._list_row(
            {"firstname": first, "lastname": last, "username": None}, person["name"],
            f"{place.capitalize()} of {person['family_of']}" if place else "No family listed",
            MUTED, None,
            lambda _e: self.on_open_person(person["party_id"]),
        )

    def _list_row(self, member: dict, name: str, subtitle: str, color: str,
                  chip: ft.Control | None, on_click) -> ft.Control:
        return ft.Container(
            content=ft.Row(
                [
                    avatar(member, 42),
                    ft.Column(
                        [
                            ft.Text(
                                name,
                                size=16,
                                weight=ft.FontWeight.W_500,
                                color=INK,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Text(subtitle, size=14, color=color),
                        ],
                        spacing=2,
                        expand=True,
                    ),
                    *([chip] if chip else []),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20),
                ],
                spacing=12,
            ),
            padding=ft.Padding.only(left=16, right=10, top=11, bottom=11),
            border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
            ink=True,
            on_click=self.in_background(on_click),
        )

    def _no_match(self) -> ft.Control:
        return ft.Container(
            content=ft.Column(
                [
                    ft.Text("Nobody matches", size=17, weight=ft.FontWeight.W_500, color=INK),
                    ft.Text("Check the spelling or clear the filter.", size=15, color=MUTED),
                    ft.OutlinedButton("Show everyone", on_click=lambda _e: self._show_all()),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=12,
            ),
            padding=ft.Padding.symmetric(horizontal=24, vertical=48),
            alignment=ft.Alignment.CENTER,
        )

    # --- Details ---
    def open(self, member: dict):
        if not self.roles:
            roles = self.call_api("GET", "/admin/roles")
            if roles is None:
                return
            self.roles = roles
        self.current = member
        self._draw_details()
        self.on_open_member()

    def _draw_details(self):
        m = self.current
        controls = [
            ft.Column(
                [
                    avatar(m, 80),
                    ft.Text(
                        full_name(m) + (" (you)" if m["is_you"] else ""),
                        size=22,
                        weight=ft.FontWeight.BOLD,
                        color=INK,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    status_chip(m),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=10,
            ),
            ft.Column(
                [
                    self._detail("Email", m["username"] or "Not stored"),
                    self._detail("Registered", format_date(m["registered_at"], "Not stored")),
                    self._detail("Last sign-in", format_date(m["last_login_at"], "Never")),
                ],
                spacing=0,
            ),
        ]
        if m["is_you"]:
            controls += [
                self._detail("Role", m["role_name"] or NO_ROLE),
                ft.Text("You cannot change your own role or status, or remove yourself.", size=14, color=MUTED),
            ]
        else:
            controls += [
                self._role_picker(),
                # A login that opens another church too must not be deactivated here.
                self._remove_button() if m["in_other_church"] else self._status_button(),
            ]
        controls += [
            ft.OutlinedButton(
                "Family and directory",
                icon=ft.Icons.PEOPLE_OUTLINE,
                height=48,
                on_click=self.in_background(self.on_open_family),
            ),
            ft.OutlinedButton(
                "Person record and history",
                icon=ft.Icons.HISTORY,
                height=48,
                on_click=self.in_background(self.on_open_record),
            ),
        ]
        self.details_view.controls = controls

    def _detail(self, label: str, value: str) -> ft.Control:
        return ft.Container(
            content=ft.Row(
                [
                    ft.Text(label, size=15, color=MUTED),
                    ft.Text(
                        value, size=15, color=INK, expand=True,
                        text_align=ft.TextAlign.RIGHT, selectable=True,
                    ),
                ],
                spacing=16,
            ),
            padding=ft.Padding.symmetric(vertical=15),
            border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
        )

    def _role_picker(self) -> ft.Control:
        picker = ft.Dropdown(
            label="Role",
            value=str(self.current["role_id"] or ""),
            # "No role" can be left, but not chosen: an ordinary member is a Member.
            options=([] if self.current["role_id"] else [ft.DropdownOption(key="", text=NO_ROLE)])
            + [ft.DropdownOption(key=str(r["role_id"]), text=r["role_name"]) for r in self.roles],
            border_color="#8D9BB3",
            border_radius=8,
            menu_height=360,
            expand=True,
            on_select=self._role_chosen,
        )
        # A dropdown only fills the width when it is inside a row.
        return ft.Row([picker])

    def _status_button(self) -> ft.Control:
        active = self.current["is_active"]
        return ft.Column(
            [
                ft.OutlinedButton(
                    "Deactivate account" if active else "Reactivate account",
                    height=48,
                    on_click=self._status_clicked,
                ),
                ft.Text(
                    "Inactive people stay on the list but cannot sign in.",
                    size=14,
                    color=MUTED,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=8,
        )

    def _remove_button(self) -> ft.Control:
        return ft.Column(
            [
                ft.OutlinedButton(
                    "Remove from this church",
                    icon=ft.Icons.PERSON_REMOVE_OUTLINED,
                    height=48,
                    style=ft.ButtonStyle(color=RED, side=ft.BorderSide(1, RED)),
                    on_click=self._remove_clicked,
                ),
                ft.Text(
                    "This person also belongs to another church. Removing them here does not "
                    "change their login or their other church.",
                    size=14,
                    color=MUTED,
                ),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=8,
        )

    def _role_chosen(self, e):
        role_id = int(e.control.value) if e.control.value else None
        if role_id == self.current["role_id"]:
            return
        role = next((r for r in self.roles if r["role_id"] == role_id), None)
        if role and role["is_admin"]:
            self._confirm(
                f"Make {full_name(self.current)} a {role['role_name']}?",
                "They will be able to see and change every member of your church.",
                "Make admin",
                lambda: self._save({"role_id": role_id}),
            )
        else:
            self.in_background(self._save)({"role_id": role_id})

    def _status_clicked(self, _e):
        if self.current["is_active"]:
            self._confirm(
                f"Deactivate {full_name(self.current)}?",
                "They will not be able to sign in until you reactivate the account.",
                "Deactivate",
                lambda: self._save({"status": "inactive"}),
            )
        else:
            self.in_background(self._save)({"status": "active"})

    def _remove_clicked(self, _e):
        self._confirm(
            f"Remove {full_name(self.current)} from your church?",
            "They can no longer open your church in the app. They leave the directory, their "
            "coming rota jobs and their roles, and any children they listed are hidden.\n\n"
            "Their login, password and other church stay the same. Your church keeps their "
            "record, past rotas and family links.\n\n"
            "To come back, they register again with your church’s QR code.",
            "Remove",
            self._remove,
        )

    def _remove(self):
        name = full_name(self.current)
        removed = self.call_api("DELETE", f"/admin/members/{self.current['userid']}")
        if removed is None:
            return
        jobs = removed["rota_jobs"]
        self.current = None
        self.on_removed(
            f"{name} was removed from your church."
            + (f" {jobs} coming rota {'job needs' if jobs == 1 else 'jobs need'} someone else."
               if jobs else "")
        )

    def _confirm(self, title: str, message: str, action: str, on_yes):
        def cancel(_e):
            self.page.pop_dialog()
            # Put the dropdown back to the saved role.
            self._draw_details()
            self.page.update()

        def proceed(_e):
            self.page.pop_dialog()
            self.in_background(on_yes)()

        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=ft.Text(title, size=20),
                content=ft.Text(message),
                actions=[
                    ft.TextButton("Cancel", on_click=cancel),
                    ft.TextButton(action, on_click=proceed),
                ],
            )
        )

    def _save(self, change: dict):
        saved = self.call_api(
            "PATCH", f"/admin/members/{self.current['userid']}", change, done="Saved."
        )
        if saved is not None:
            self.current = saved
            self.members = [saved if m["userid"] == saved["userid"] else m for m in self.members]
            self._draw_list()
        if self.current is not None:  # None when the session ended and we were signed out
            self._draw_details()
        self.page.update()
