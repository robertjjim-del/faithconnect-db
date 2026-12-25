"""The services and rota screens for admins, and "My rota" for members.

`mobile_app.py` creates one `RotaScreens` and opens it with `show_services` or
`show_my_rota`. The class moves between its own screens with the `show_screen`
function it is given. The backend decides who may see and change what.
"""

import re
from datetime import date

import flet as ft

from directory_screens import (
    ask, confirm_button, find_people, heading, note, picture, primary_button, text_field,
)
from member_screens import AMBER, BLUE, INK, LINE, MUTED

SERVICE_ICONS = {
    "Bible Study": ft.Icons.MENU_BOOK,
    "Youth Service": ft.Icons.PEOPLE_OUTLINE,
}


def long_date(value: str) -> str:
    """Such as "Sunday 3 January 2027"."""
    day = date.fromisoformat(value)
    return f"{day:%A} {day.day} {day:%B %Y}"


def open_jobs(jobs: int, to_fill: int) -> str:
    """Such as "4 jobs, 1 to fill"."""
    if not jobs:
        return "no jobs yet"
    return f"{jobs} {'job' if jobs == 1 else 'jobs'}, " + (
        f"{to_fill} to fill" if to_fill else "all filled"
    )


def services_summary(coming: list[dict]) -> str:
    """The first date that still needs someone, for the home screen."""
    for service in coming:
        if service["to_fill"]:
            day = date.fromisoformat(service["date"])
            count = service["to_fill"]
            return f"{count} {'job' if count == 1 else 'jobs'} to fill on {day.day} {day:%B}"
    return "Every job is filled" if any(s["jobs"] for s in coming) else "Plan who does what"


def read_time(value: str) -> str | None:
    """Read a time such as 9:30 or 19.00. Returns None if it is not one."""
    found = re.fullmatch(r"([01]?\d|2[0-3])[:.]([0-5]\d)", value.strip())
    return f"{int(found[1]):02}:{found[2]}" if found else None


def date_tile(value: str) -> ft.Control:
    day = date.fromisoformat(value)
    return ft.Container(
        content=ft.Column(
            [
                ft.Text(f"{day:%a}", size=12, color="#0B4A9C"),
                ft.Text(str(day.day), size=17, weight=ft.FontWeight.BOLD, color="#0B4A9C"),
            ],
            spacing=0,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        width=48, height=48, border_radius=6, bgcolor="#DCE8F8",
    )


def section(title: str) -> ft.Control:
    return ft.Container(
        heading(title), padding=ft.Padding.only(left=16, right=16, top=16, bottom=6)
    )


def list_row(start: ft.Control, title: str, subtitle: ft.Control, on_click) -> ft.Control:
    return ft.Container(
        content=ft.Row(
            [
                start,
                ft.Column(
                    [ft.Text(title, size=16, weight=ft.FontWeight.W_500, color=INK), subtitle],
                    spacing=2, expand=True,
                ),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20),
            ],
            spacing=14,
        ),
        padding=ft.Padding.only(left=16, right=10, top=10, bottom=10),
        border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
        ink=True,
        on_click=on_click,
    )


def dropdown(label: str, choices: list[dict], value: int | None = None, **options) -> ft.Dropdown:
    """A list to choose from. `choices` have an `id` and a `name`."""
    return ft.Dropdown(
        label=label,
        value=str(value) if value is not None else None,
        options=[ft.DropdownOption(key=str(c["id"]), text=c["name"]) for c in choices],
        border_color="#8D9BB3", border_radius=8, menu_height=320, expand=True, **options,
    )


def warning(value: str) -> ft.Control:
    return ft.Row(
        [
            ft.Icon(ft.Icons.WARNING_AMBER, size=18, color=AMBER),
            ft.Text(value, size=14, color=AMBER, expand=True),
        ],
        spacing=8,
    )


def add_button(label: str, on_click) -> ft.FloatingActionButton:
    return ft.FloatingActionButton(
        content=label, icon=ft.Icons.ADD, bgcolor=BLUE, foreground_color=ft.Colors.WHITE,
        shape=ft.StadiumBorder(), on_click=on_click,
    )


def list_view() -> ft.ListView:
    """A screen that is one long list. The space at its end is for the round button."""
    return ft.ListView(expand=True, padding=ft.Padding.only(bottom=88), visible=False)


def form_view() -> ft.Column:
    return ft.Column(
        spacing=18, horizontal_alignment=ft.CrossAxisAlignment.STRETCH, visible=False
    )


class PersonPicker:
    """A screen to choose one person from everyone who can be given a job or a role."""

    def __init__(self, page: ft.Page, call_api, in_background, show_screen):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.people: list[dict] = []
        self.on_choose = None
        self.search = ft.TextField(
            hint_text="Search name", prefix_icon=ft.Icons.SEARCH, border_radius=8,
            border_color="#8D9BB3",
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            on_change=lambda _e: self._search_changed(),
        )
        self.rows = ft.ListView(expand=True)
        self.view = ft.Column(
            [ft.Container(self.search, padding=16), self.rows],
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=0, expand=True, visible=False,
        )

    def show(self, title: str, on_choose, on_back):
        """Open the list. `on_choose` gets the person that was tapped."""
        people = self.call_api("GET", "/admin/people")
        if people is None:
            return
        self.people, self.on_choose = people, on_choose
        self.search.value = ""
        self._draw()
        self.show_screen(self.view, title, on_back=on_back, scroll=False)

    def clear(self):
        self.people, self.rows.controls = [], []

    def _search_changed(self):
        self._draw()
        self.page.update()

    def _draw(self):
        self.rows.controls = [
            ft.Container(
                content=ft.Row(
                    [picture(p["name"], 42),
                     ft.Text(p["name"], size=16, weight=ft.FontWeight.W_500, color=INK, expand=True)],
                    spacing=12,
                ),
                padding=ft.Padding.symmetric(horizontal=16, vertical=11),
                border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
                ink=True,
                on_click=self.in_background(lambda _e, p=p: self.on_choose(p)),
            )
            for p in find_people(self.people, self.search.value or "")
        ] or [ft.Container(note("No one matches. People under 18 are not in this list."), padding=16)]


def person_ids(person: dict) -> dict:
    """How the choice of a person is sent to the backend."""
    return {key: person[key] for key in ("party_id", "user_id")}


class RotaScreens:
    def __init__(self, page: ft.Page, call_api, in_background, show_screen, show_home,
                 picker: PersonPicker):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.show_home = show_home
        self.picker = picker
        # The rota that is open: the service and the date.
        self.service_id: int | None = None
        self.day: str | None = None

        self.services_view = list_view()
        self.rota_view = list_view()
        self.my_rota_view = list_view()
        self.form = form_view()
        self.views = [self.services_view, self.rota_view, self.my_rota_view, self.form]

    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        self.service_id = self.day = None
        for view in self.views:
            view.controls = []

    # --- Services ---
    def show_services(self, _e=None):
        found = self.call_api("GET", "/admin/services")
        if found is None:
            return
        weekly = [
            list_row(
                ft.Icon(SERVICE_ICONS.get(s["name"], ft.Icons.CHURCH_OUTLINED), size=26, color=BLUE),
                s["name"], note(f"{s['day']}, {s['start']} to {s['end']}"),
                lambda _e, s=s: self._show_service(s),
            )
            for s in found["weekly"]
        ]
        coming = [
            list_row(
                date_tile(c["date"]), c["name"],
                ft.Text(
                    f"{c['start']}, {open_jobs(c['jobs'], c['to_fill'])}", size=14,
                    color=AMBER if c["to_fill"] else MUTED,
                ),
                self.in_background(lambda _e, c=c: self.show_rota(c["service_id"], c["date"])),
            )
            for c in found["coming"]
        ]
        self.services_view.controls = [
            section("Every week"), *weekly, section("Next four weeks"), *coming,
        ] if weekly else [
            ft.Container(
                ft.Text(
                    "No services yet. Add your first weekly service, such as Sunday Worship. "
                    "Then you can plan who does what.",
                    size=16, color=MUTED,
                ),
                padding=16,
            )
        ]
        self.show_screen(
            self.services_view, "Services", on_back=self.show_home, scroll=False,
            action=add_button("Add service", self.in_background(self._show_new_service)),
        )

    def _show_new_service(self, _e=None):
        options = self.call_api("GET", "/admin/services/options")
        if options is None:
            return
        kind = dropdown("Service", options["service_types"])
        day = dropdown("Day", options["days"])
        read_times, times = self._time_fields()

        def save(_e):
            for field in (kind, day):
                field.error_text = None if field.value else "Choose one"
            found = read_times()
            if found is None or not (kind.value and day.value):
                self.page.update()
                return
            body = {"service_type_id": int(kind.value), "day_id": int(day.value), **found}
            if self.call_api("POST", "/admin/services", body) is not None:
                self.show_services()

        self.form.controls = [
            ft.Text("This service takes place every week.", size=16, color=MUTED),
            ft.Row([kind]), ft.Row([day]), times,
            primary_button("Add service", self.in_background(save)),
        ]
        self.show_screen(self.form, "Add service", on_back=self.show_services)

    def _show_service(self, service: dict):
        read_times, times = self._time_fields(service["start"], service["end"])
        path = f"/admin/services/{service['id']}"

        def save(_e):
            found = read_times()
            if found is None:
                self.page.update()
            elif self.call_api("PUT", path, found) is not None:
                self.show_services()

        def stop():
            if self.call_api("POST", f"{path}/stop") is not None:
                self.show_services()

        self.form.controls = [
            ft.Text(service["name"], size=22, weight=ft.FontWeight.BOLD, color=INK),
            ft.Text(f"Every {service['day']}", size=16, color=MUTED),
            times,
            primary_button("Save times", self.in_background(save)),
            note("To move it to another day, stop this service and add a new one."),
            confirm_button(
                self.page, "Stop this service", f"Stop {service['name']} on {service['day']}s?",
                "It stops from today, and everyone on a coming rota is taken off. "
                "Past rotas are kept.",
                self.in_background(stop), yes="Stop",
            ),
        ]
        self.show_screen(self.form, "Service", on_back=self.show_services)

    @staticmethod
    def _time_fields(start: str = "", end: str = ""):
        """The two time fields, and a function that reads them or marks what is wrong."""
        fields = [
            text_field(label, value, hint_text=hint, expand=True,
                       keyboard_type=ft.KeyboardType.DATETIME)
            for label, value, hint in (("Starts", start, "10:30"), ("Ends", end, "12:00"))
        ]

        def read() -> dict | None:
            times = [read_time(field.value or "") for field in fields]
            for field, value in zip(fields, times):
                field.error = None if value else "Such as 10:30"
            if None in times:
                return None
            if times[1] <= times[0]:
                fields[1].error = "Must be later"
                return None
            return {"start": times[0], "end": times[1]}

        return read, ft.Row(fields, spacing=10, vertical_alignment=ft.CrossAxisAlignment.START)

    # --- The rota of one date ---
    def show_rota(self, service_id: int, day: str):
        rota = self.call_api("GET", f"/admin/services/{service_id}/rota/{day}")
        if rota is None:
            return
        self.service_id, self.day = service_id, day

        def arrow(icon, tooltip: str, to: str | None) -> ft.Control:
            return ft.IconButton(
                icon, tooltip=tooltip, icon_color=INK, disabled=to is None,
                on_click=self.in_background(lambda _e: self.show_rota(service_id, to)),
            )

        self.rota_view.controls = [
            ft.Container(
                ft.Row([
                    arrow(ft.Icons.CHEVRON_LEFT, "Week before", rota["previous"]),
                    ft.Text(
                        f"{long_date(day)}, {rota['start']}", size=16, color=INK, expand=True,
                        weight=ft.FontWeight.W_500, text_align=ft.TextAlign.CENTER,
                    ),
                    arrow(ft.Icons.CHEVRON_RIGHT, "Week after", rota["next"]),
                ]),
                padding=ft.Padding.symmetric(horizontal=4, vertical=6),
                border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
            ),
            *(self._job(job, rota["is_past"]) for job in rota["jobs"]),
        ]
        if rota["is_past"]:
            self.rota_view.controls.append(
                ft.Container(note("This date has passed, so its rota can't be changed."), padding=16)
            )
        elif not rota["jobs"]:
            self.rota_view.controls.append(ft.Container(
                ft.Text(
                    "No jobs yet. Add the jobs this service needs every week, such as Speaker "
                    "or Welcome Team.", size=16, color=MUTED,
                ),
                padding=16,
            ))
        self.show_screen(
            self.rota_view, f"{rota['name']} rota", on_back=self.show_services, scroll=False,
            action=None if rota["is_past"]
            else add_button("Add job", self.in_background(self._show_new_job)),
        )

    def _reload(self, _e=None):
        self.show_rota(self.service_id, self.day)

    def _job(self, job: dict, is_past: bool) -> ft.Control:
        choose = self.in_background(lambda _e: self._choose_person(job))
        rows: list[ft.Control] = []
        for person in job["people"]:
            rows.append(ft.Row(
                [
                    picture(person["name"], 34),
                    ft.Text(person["name"], size=16, color=INK, expand=True),
                    *([] if is_past else [ft.IconButton(
                        ft.Icons.CLOSE, icon_size=18, icon_color=MUTED,
                        tooltip=f"Take {person['name']} off {job['name']}",
                        on_click=self.in_background(
                            lambda _e, person=person: self._take_off(job, person)),
                    )]),
                ],
                spacing=12,
            ))
            if person["also"]:
                rows.append(warning(
                    f"{person['name'].split()[0]} is also on: {', '.join(person['also'])}"
                ))
        if not job["people"]:
            rows.append(ft.Row(
                [
                    ft.Text("Nobody yet", size=16, weight=ft.FontWeight.W_500, color=AMBER,
                            expand=True),
                    ft.OutlinedButton("Choose person", on_click=choose),
                ]
            ))
        menu = ft.PopupMenuButton(
            icon=ft.Icons.MORE_VERT, icon_color=MUTED, tooltip=f"Change {job['name']}",
            items=[
                ft.PopupMenuItem("Add another person" if job["people"] else "Choose person",
                                 icon=ft.Icons.PERSON_ADD_ALT, on_click=choose),
                ft.PopupMenuItem("Remove this job", icon=ft.Icons.DELETE_OUTLINE,
                                 on_click=lambda _e: self._ask_to_stop(job)),
            ],
        )
        return ft.Container(
            content=ft.Column(
                [
                    ft.Row([ft.Container(heading(job["name"]), expand=True),
                            *([] if is_past else [menu])]),
                    *rows,
                ],
                spacing=6,
            ),
            padding=ft.Padding.only(left=16, right=8, top=12 if is_past else 2, bottom=12),
            border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
        )

    def _choose_person(self, job: dict):
        def chosen(person: dict):
            body = {**person_ids(person), "date": self.day}
            if self.call_api("POST", f"/admin/jobs/{job['id']}/people", body) is not None:
                self._reload()

        self.picker.show(job["name"], chosen, on_back=self._reload)

    def _take_off(self, job: dict, person: dict):
        path = f"/admin/jobs/{job['id']}/people/{person['party_id']}/{self.day}"
        if self.call_api("DELETE", path) is not None:
            self._reload()

    def _ask_to_stop(self, job: dict):
        def stop():
            body = {"from_date": self.day}
            if self.call_api("POST", f"/admin/jobs/{job['id']}/stop", body) is not None:
                self._reload()

        ask(
            self.page, f"Remove {job['name']}?",
            f"It will not be needed from {long_date(self.day)} on, and people are taken off it "
            "from then. Earlier rotas are kept.",
            self.in_background(stop), yes="Remove",
        )

    def _show_new_job(self, _e=None):
        options = self.call_api("GET", "/admin/services/options")
        if options is None:
            return
        kind = dropdown("Job", options["jobs"])

        def save(_e):
            kind.error_text = None if kind.value else "Choose one"
            if not kind.value:
                self.page.update()
                return
            path = f"/admin/services/{self.service_id}/jobs"
            if self.call_api("POST", path, {"activity_type_id": int(kind.value)}) is not None:
                self._reload()

        self.form.controls = [
            ft.Text("The job is added to this service every week.", size=16, color=MUTED),
            ft.Row([kind]),
            primary_button("Add job", self.in_background(save)),
        ]
        self.show_screen(self.form, "Add job", on_back=self._reload)

    # --- A member's own rota ---
    def show_my_rota(self, _e=None):
        turns = self.call_api("GET", "/my-rota")
        if turns is None:
            return
        controls: list[ft.Control] = [ft.Container(
            ft.Text(
                "This is when you are serving." if turns else "You are not on a rota at the moment.",
                size=16, color=MUTED,
            ),
            padding=ft.Padding.only(left=16, right=16, top=16),
        )]
        month = None
        for turn in turns:
            day = date.fromisoformat(turn["date"])
            if (day.year, day.month) != month:
                month = (day.year, day.month)
                controls.append(section(f"{day:%B %Y}"))
            same_service = [
                t for t in turns if (t["date"], t["service_id"]) == (turn["date"], turn["service_id"])
            ]
            words = [
                ft.Text(turn["job"], size=16, weight=ft.FontWeight.W_500, color=INK),
                note(f"{turn['service']}, {turn['start']}"),
            ]
            if turn["with"]:
                words.append(note(f"With {', '.join(turn['with'])}"))
            controls.append(ft.Container(
                ft.Row([date_tile(turn["date"]), ft.Column(words, spacing=2, expand=True)],
                       spacing=14, vertical_alignment=ft.CrossAxisAlignment.START),
                padding=ft.Padding.symmetric(horizontal=16, vertical=10),
                border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
            ))
            if len(same_service) > 1 and turn is same_service[-1]:
                controls.append(ft.Container(
                    warning(f"You have {len(same_service)} jobs at the same service. Please ask "
                            "your church admin if you cannot do them all."),
                    padding=16,
                ))
        self.my_rota_view.controls = controls
        self.show_screen(self.my_rota_view, "My rota", on_back=self.show_home, scroll=False)
