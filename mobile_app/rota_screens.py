"""The services and rota screens for admins. The ones for members are in `member_rota.py`.

`mobile_app.py` creates one `RotaScreens` and opens it with `show_services`. The class moves between its own screens with the `show_screen`
function it is given. The backend decides who may see and change what.
"""

from datetime import date

import flet as ft

from calendar_fields import MonthCalendar, TimeSheet, length_in_words
from directory_screens import (
    ask, confirm_button, find_people, heading, note, picture, primary_button, text_field,
)
from guest_form import GuestForm, guest_words
from member_screens import AMBER, BLUE, INK, LINE, MUTED
from service_parts import (
    DARK_BLUE, WIDE, buttons, line_button, long_date, message, title, warning,
)
from services_page import ServicesPage, group_services, short_date, when

# What a new service starts with, until the admin chooses.
USUAL_TIMES = {"start": "10:00", "end": "11:30"}


def answer_status(person: dict) -> tuple[str, bool]:
    """The line under a child, or an adult who declined, and whether the admin has to act."""
    if person["answer"] == "accepted":
        return "Under 18. A parent accepted", False
    if person["answer"] == "declined":
        return "Can’t do this", True
    if person["parent_has_login"]:
        return "Under 18. Waiting for a parent to accept", False
    return "Under 18. No parent has a login, so please ask them yourself", True


def section(title: str) -> ft.Control:
    return ft.Container(
        heading(title), padding=ft.Padding.only(left=16, right=16, top=16, bottom=6)
    )


def dropdown(label: str, choices: list[dict], value: int | None = None, **options) -> ft.Dropdown:
    """A list to choose from. `choices` have an `id` and a `name`."""
    return ft.Dropdown(
        label=label,
        value=str(value) if value is not None else None,
        options=[ft.DropdownOption(key=str(c["id"]), text=c["name"]) for c in choices],
        border_color="#8D9BB3", border_radius=8, menu_height=320, expand=True, **options,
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


def time_card(title: str, subtitle: str, times: dict, on_click) -> ft.Control:
    """A date with its times on a button that opens the time picker."""
    words = f"{times['start']} to {times['end']}"
    return ft.Container(
        ft.Row(
            [
                ft.Column(
                    [ft.Text(title, size=15, weight=ft.FontWeight.W_600, color=INK), note(subtitle)],
                    spacing=2, expand=True,
                ),
                ft.OutlinedButton(
                    words, height=44, tooltip=f"Change the times of {title}", on_click=on_click,
                    style=ft.ButtonStyle(
                        color=DARK_BLUE, side=ft.BorderSide(1, BLUE),
                        shape=ft.RoundedRectangleBorder(radius=8),
                        padding=ft.Padding.symmetric(horizontal=10),
                    ),
                ),
            ],
            spacing=8,
        ),
        padding=ft.Padding.only(left=14, right=10, top=10, bottom=10),
        bgcolor=ft.Colors.WHITE, border=ft.Border.all(1, LINE), border_radius=12,
    )


class PersonPicker:
    """A screen to choose one person from everyone who can be given a job or a role.

    For a job, the guests of the church are in the list too. They have a `guest_id`.
    """

    def __init__(self, page: ft.Page, call_api, in_background, show_screen):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.people: list[dict] = []
        self.on_choose = self.on_change_guest = None
        self.search = ft.TextField(
            hint_text="Search name", prefix_icon=ft.Icons.SEARCH, border_radius=8,
            border_color="#8D9BB3",
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            on_change=lambda _e: self._search_changed(),
        )
        # What to know about under 18s in this list, with a button to allow them.
        self.hint = ft.Container()
        self.guest_button = ft.Container()
        self.rows = ft.ListView(expand=True)
        self.view = ft.Column(
            [
                ft.Container(
                    ft.Column([self.search, self.guest_button, self.hint], spacing=10,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    padding=16,
                ),
                self.rows,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            spacing=0, expand=True, visible=False,
        )

    def show(self, title: str, on_choose, on_back, under_18s: bool = False, on_allow=None,
             on_add_guest=None, on_change_guest=None, no_guests: str = ""):
        """Open the list. `on_choose` gets the person that was tapped.

        If `under_18s` is false they are left out. `on_allow` is then called by a
        button that lets under 18s do the job. A role has no such button.

        With `on_add_guest`, guests can be chosen too. It gets the name that was typed in
        the search, and `on_change_guest` gets the guest to change. `no_guests` says
        instead why a guest can't do this job.
        """
        everyone = self.call_api("GET", "/admin/people?under_18s=true")
        guests = [] if on_add_guest is None else self.call_api("GET", "/admin/guests")
        if everyone is None or guests is None:
            return
        self.people = [p for p in everyone if under_18s or not p["is_under_18"]]
        hidden = len(everyone) - len(self.people)
        self.people = sorted(
            self.people + [{**g, "is_under_18": False} for g in guests],
            key=lambda p: (p["name"] or "").lower())
        self.on_choose, self.on_change_guest = on_choose, on_change_guest
        self.search.value = ""
        self.hint.content = self._hint(under_18s, hidden, on_allow)
        self.guest_button.visible = on_add_guest is not None or bool(no_guests)
        self.guest_button.content = note(no_guests) if on_add_guest is None else ft.OutlinedButton(
            "Add a guest", icon=ft.Icons.PERSON_ADD_ALT, height=44,
            tooltip="Add a visiting speaker, or anyone else who is not in your church",
            on_click=self.in_background(
                lambda _e: on_add_guest((self.search.value or "").strip())),
        )
        self._draw()
        self.show_screen(self.view, title, on_back=on_back, scroll=False)

    def _hint(self, under_18s: bool, hidden: int, on_allow) -> ft.Control:
        if under_18s:
            return note("A parent will be asked to accept for anyone under 18.")
        if on_allow is None:
            return note("People under 18 are not in this list.")
        if not hidden:
            return note("This job is for adults only.")
        people = "1 person under 18 is" if hidden == 1 else f"{hidden} people under 18 are"
        return ft.Container(
            ft.Column(
                [
                    ft.Text(f"{people} hidden, because this job is for adults only.", size=15,
                            color=INK),
                    ft.FilledButton(
                        "Allow under 18s for this job", icon=ft.Icons.CHILD_CARE, height=44,
                        bgcolor=BLUE, color=ft.Colors.WHITE,
                        on_click=self.in_background(lambda _e: on_allow()),
                    ),
                ],
                spacing=10,
            ),
            padding=14, bgcolor="#EEF3FB", border=ft.Border.all(1, BLUE), border_radius=8,
        )

    def clear(self):
        self.people, self.rows.controls = [], []
        self.hint.content = self.guest_button.content = None

    def _search_changed(self):
        self._draw()
        self.page.update()

    def _draw(self):
        self.rows.controls = [
            ft.Container(
                content=ft.Row(
                    [picture(p["name"], 42),
                     ft.Column(
                         [ft.Text(p["name"], size=16, weight=ft.FontWeight.W_500, color=INK),
                          *([note("Under 18")] if p["is_under_18"] else []),
                          *([note(guest_words(p))] if "guest_id" in p else [])],
                         spacing=2, expand=True,
                     ),
                     *([ft.IconButton(
                         ft.Icons.EDIT_OUTLINED, icon_size=20, icon_color=MUTED,
                         tooltip=f"Change {p['name']}",
                         on_click=self.in_background(lambda _e, p=p: self.on_change_guest(p)),
                     )] if "guest_id" in p else [])],
                    spacing=12,
                ),
                padding=ft.Padding.symmetric(horizontal=16, vertical=11),
                border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
                ink=True,
                on_click=self.in_background(lambda _e, p=p: self.on_choose(p)),
            )
            for p in find_people(self.people, self.search.value or "")
        ] or [ft.Container(note("No one matches."), padding=16)]


def person_ids(person: dict) -> dict:
    """How the choice of a person is sent to the backend."""
    return {key: person[key] for key in ("party_id", "user_id")}


class NewServiceForm:
    """The form for a new service: special dates, or one that repeats every week."""

    def __init__(self, screens: "RotaScreens", kinds: list[dict]):
        self.screens = screens
        self.page = screens.page
        self.weekly = False
        # The chosen special dates with their times.
        self.dates: dict[date, dict] = {}
        # The first date of a weekly service, and its times.
        self.first: date | None = None
        self.first_times = dict(USUAL_TIMES)

        self.kind = dropdown("Kind of service", kinds)
        self.name = text_field("Name members will see", hint_text="Such as Christmas Service",
                               helper="Leave empty to use the kind of service", max_length=60)
        self.modes = ft.Row(spacing=4)
        self.calendar = MonthCalendar(self._pick, self._look, lambda day: bool(self._others(day)))
        self.times = ft.Column(
            spacing=8, horizontal_alignment=ft.CrossAxisAlignment.STRETCH
        )
        self.save_button = primary_button("Add service", screens.in_background(self._save))
        self.controls = [
            ft.Row([self.kind]), self.name,
            ft.Container(self.modes, padding=4, border_radius=12, bgcolor="#E3E8F1"),
            self.calendar, self.times, self.save_button,
        ]
        self._draw()

    def _others(self, day: date) -> list[dict]:
        """The services that already take place on this date."""
        found = self.screens.found
        return [
            s for s in found["weekly"]
            if s["day"] == f"{day:%A}" and s["first_date"] <= day.isoformat()
        ] + [s for s in found["special"] if s["date"] == day.isoformat()]

    def _look(self, day: date) -> str | None:
        if not self.weekly:
            return "chosen" if day in self.dates else None
        if self.first is None or day < self.first or day.weekday() != self.first.weekday():
            return None
        return "chosen" if day == self.first else "follows"

    def _pick(self, day: date):
        if self.weekly:
            self.first = day
        elif day in self.dates:
            del self.dates[day]
        else:
            # A new date starts with the times of the latest one, which are often the same.
            self.dates[day] = dict(self.dates[max(self.dates)] if self.dates else USUAL_TIMES)
        self._redraw()

    def _set_mode(self, weekly: bool):
        self.weekly = weekly
        self._redraw()

    def _redraw(self):
        self._draw()
        self.page.update()

    def _draw(self):
        self.modes.controls = [
            ft.Semantics(
                button=True, selected=on, label=label, exclude_semantics=True, expand=True,
                on_tap=lambda _e, w=weekly: self._set_mode(w),
                content=ft.Container(
                    ft.Text(label, size=15, weight=ft.FontWeight.W_600,
                            color=DARK_BLUE if on else MUTED),
                    height=42, border_radius=9, alignment=ft.Alignment.CENTER, ink=True,
                    bgcolor=ft.Colors.WHITE if on else None,
                    on_click=lambda _e, w=weekly: self._set_mode(w),
                ),
            )
            for label, weekly in (("Special dates", False), ("Every week", True))
            for on in [weekly == self.weekly]
        ]
        self.calendar.chosen_word = "First date" if self.weekly else "Chosen"
        self.calendar.draw()
        if self.weekly:
            cards = [self._weekly_card()] if self.first else []
        else:
            cards = [self._date_card(day) for day in sorted(self.dates)]
        self.times.controls = [
            ft.Text("Day and time" if self.weekly else "Dates and times", size=16,
                    weight=ft.FontWeight.BOLD, color=INK),
            *(cards or [note("Tap the first date on the calendar." if self.weekly
                             else "Tap one or more dates on the calendar.")]),
        ]
        self.save_button.disabled = not cards
        self.save_button.bgcolor = BLUE if cards else "#6B7488"
        self.save_button.content = (
            f"Add service on {len(cards)} dates" if len(cards) > 1 else "Add service"
        )

    def _also(self, day: date, times: dict) -> str:
        others = ", ".join(f"{s['name']} {s['start']}" for s in self._others(day))
        return f"Also that day: {others}" if others else length_in_words(times)

    def _weekly_card(self) -> ft.Control:
        title = f"Every {self.first:%A}"

        def done(times: dict):
            self.first_times = times
            self._redraw()

        return time_card(
            title, f"From {self.first.day} {self.first:%B %Y}", self.first_times,
            lambda _e: TimeSheet(self.page, title, self.first_times, done),
        )

    def _date_card(self, day: date) -> ft.Control:
        year = "" if day.year == date.today().year else f" {day.year}"
        title = f"{day:%A} {day.day} {day:%B}{year}"

        def done(times: dict):
            self.dates[day] = times
            self._redraw()

        def use_for_all(times: dict):
            self.dates = {d: dict(times) for d in self.dates}
            self._redraw()

        return time_card(
            title, self._also(day, self.dates[day]), self.dates[day],
            lambda _e: TimeSheet(self.page, title, self.dates[day], done,
                                 use_for_all if len(self.dates) > 1 else None),
        )

    def _save(self, _e):
        self.kind.error_text = None if self.kind.value else "Choose one"
        if not self.kind.value:
            self.page.update()
            return
        chosen = {self.first: self.first_times} if self.weekly else self.dates
        body = {
            "service_type_id": int(self.kind.value), "name": self.name.value or None,
            "every_week": self.weekly,
            "dates": [{"date": day.isoformat(), **times} for day, times in sorted(chosen.items())],
        }
        if self.screens.call_api("POST", "/admin/services", body) is not None:
            self.screens.show_services()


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
        self.special = False

        # What `/admin/services` last answered.
        self.found: dict = {"weekly": [], "special": [], "coming": []}
        self.services_page = ServicesPage(
            page, on=self, on_add=in_background(self._show_new_service),
            load_calendar=lambda first, last: call_api(
                "GET", f"/services/calendar?first={first}&last={last}"),
        )
        self.rota_view = list_view()
        self.form = form_view()
        self.views = [self.services_page.view, self.rota_view, self.form]

    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        self.service_id = self.day = None
        self.found = {"weekly": [], "special": [], "coming": []}
        for view in self.views:
            view.controls = []
        self.services_page.clear()

    def resized(self, _e=None):
        """Fit the open screen to a new window size."""
        self._fit_form()
        self.services_page.resized()

    def _fit_form(self):
        # A form as wide as a computer screen is hard to read.
        self.form.width = 560 if (self.page.width or 0) >= WIDE else None

    # --- Services ---
    def show_services(self, _e=None, done: str = ""):
        """`done` says what an answer that was just given did."""
        found = self.call_api("GET", "/admin/services")
        answers = found and self.call_api("GET", "/admin/rota-answers")
        page = self.services_page
        if answers is None or not page.calendar.refresh():
            return
        self.found = page.found = found
        page.answers, page.done = answers, done
        self._load_panel()
        page.draw()
        self.show_screen(page.view, "Services", on_back=self.show_home, scroll=False)

    def _load_panel(self):
        """The rota of the chosen date, beside the services on a wide screen."""
        page = self.services_page
        page.rota = []
        if page.is_wide and page.calendar.chosen:
            service_id, day = page.calendar.chosen
            rota = self.call_api("GET", f"/admin/services/{service_id}/rota/{day}")
            if rota is None:
                return
            self._remember(rota)
            page.rota = [
                title(rota["name"]), heading(f"{long_date(day)}, {rota['start']} to {rota['end']}"),
                *self._rota(rota),
                *([] if rota["is_past"] else [ft.Row([ft.OutlinedButton(
                    "Add job", icon=ft.Icons.ADD,
                    on_click=self.in_background(self._show_new_job))])]),
            ]

    def open_date(self, service: dict):
        """Open the rota of a service that was tapped in the calendar."""
        self.show_rota(service["service_id"], service["date"])

    # --- What needs an answer ---
    def answer_offer(self, answer: dict, is_approved: bool, back):
        path = f"/admin/jobs/{answer['job_id']}/offers/{answer['party_id']}/{answer['date']}"
        if self.call_api("PUT", path, {"is_approved": is_approved}) is None:
            return
        back(done=(
            f"{answer['name']} is on the rota for {answer['job']} on {short_date(answer['date'])}."
            if is_approved else f"{answer['name']} will see that they are not needed this time."
        ))

    def choose_instead(self, answer: dict, back):
        self.day = answer["date"]
        job = {"id": answer["job_id"], "name": answer["job"],
               "open_to_under_18s": answer["open_to_under_18s"],
               "allows_guests": answer["allows_guests"]}
        self._choose_person(job, instead_of=answer["party_id"], back=back)

    def choose_for(self, job: dict, back):
        """Choose someone for a job that nobody does. `job` is one of `/admin/home`."""
        self.day = job["date"]
        self._choose_person({"id": job["job_id"], "name": job["job"],
                             "open_to_under_18s": job["open_to_under_18s"],
                             "allows_guests": job["allows_guests"]}, back=back)

    def take_off(self, answer: dict, back):
        path = f"/admin/jobs/{answer['job_id']}/people/{answer['party_id']}/{answer['date']}"
        if self.call_api("DELETE", path) is not None:
            back(
                done=f"{answer['name']} is off the rota for {answer['job']} on "
                     f"{short_date(answer['date'])}.")

    def _show_new_service(self, _e=None):
        options = self.call_api("GET", "/admin/services/options")
        if options is not None:
            self.form.controls = NewServiceForm(self, options["service_types"]).controls
            self._fit_form()
            self.show_screen(self.form, "Add service", on_back=self.show_services)

    def show_service(self, service: dict, day: str | None = None):
        """Change or stop a service. `day` is the date of a special one."""
        name = text_field("Name members will see", service["name"], max_length=60)
        times = {"start": service["start"], "end": service["end"]}
        day_words = long_date(day) if day else f"Every {service['day']}"
        time_row = ft.Column(horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        path = f"/admin/services/{service['id']}"

        def draw():
            time_row.controls = [time_card(day_words, length_in_words(times), times, open_times)]

        def set_times(chosen: dict):
            times.update(chosen)
            draw()
            self.page.update()

        def open_times(_e):
            TimeSheet(self.page, day_words, times, set_times)

        def back(_e=None):
            if day:
                self.show_rota(service["id"], day)
            else:
                self.show_services()

        def save(_e):
            new_name = (name.value or "").strip()
            name.error = None if new_name else "Please enter a name"
            if not new_name:
                self.page.update()
                return
            # A name that was not touched stays the name of the service's type.
            body = {**times, **({"name": new_name} if new_name != service["name"] else {})}
            if self.call_api("PUT", path, body) is not None:
                back()

        def stop():
            if self.call_api("POST", f"{path}/stop") is not None:
                self.services_page.calendar.chosen = None
                self.show_services()

        draw()
        self.form.controls = [
            name, time_row,
            primary_button("Save changes", self.in_background(save)),
            note("To move it to another date, remove this service and add a new one." if day else
                 "To move it to another day, stop this service and add a new one."),
            confirm_button(
                self.page, "Remove this service", f"Remove {service['name']} on {day_words}?",
                "Everyone on its rota is taken off.", self.in_background(stop), yes="Remove",
            ) if day else confirm_button(
                self.page, "Stop this service", f"Stop {service['name']} on {service['day']}s?",
                "It stops from today, and everyone on a coming rota is taken off. "
                "Past rotas are kept.",
                self.in_background(stop), yes="Stop",
            ),
        ]
        self._fit_form()
        self.show_screen(self.form, "Service", on_back=back)

    def show_jobs(self, group: dict):
        """Add and remove the jobs of a service, on all its days or dates at once."""
        options = self.call_api("GET", "/admin/services/options")
        if options is None:
            return
        parts = group["parts"]
        ids = [part.get("service_id") or part["id"] for part in parts]
        several = len(parts) > 1
        everywhere = (" on all its dates" if group["special"] else " on all its days") if several else ""
        # A job that only some of the days have can still be added to the others.
        kind = dropdown("Job", [
            job for job in options["jobs"] if len(group["jobs"].get(job["name"], [])) < len(parts)
        ])

        def reload():
            found = self.call_api("GET", "/admin/services")
            if found is None:
                return
            self.found = found
            again = next((g for g in group_services(found) if g["key"] == group["key"]), None)
            if again is None:
                self.show_services()
            else:
                self.show_jobs(again)

        def add(_e):
            kind.error_text = None if kind.value else "Choose one"
            if not kind.value:
                self.page.update()
                return
            name = next(j["name"] for j in options["jobs"] if str(j["id"]) == kind.value)
            for part, service_id in zip(parts, ids):
                if name in [job["name"] for job in part["needs"]]:
                    continue
                body = {"activity_type_id": int(kind.value)}
                if self.call_api("POST", f"/admin/services/{service_id}/jobs", body) is None:
                    return
            reload()

        def remove(name: str):
            body = {"from_date": date.today().isoformat()}
            for job_id in group["jobs"][name]:
                if self.call_api("POST", f"/admin/jobs/{job_id}/stop", body) is None:
                    return
            reload()

        def change(name: str, key: str, switch: ft.Switch):
            for job_id in group["jobs"][name]:
                if self.call_api("PUT", f"/admin/jobs/{job_id}", {key: switch.value}) is None:
                    break
            else:
                reload()
                return
            # Show the switch as it was, and keep the message that says why.
            switch.value = not switch.value
            self.page.update()

        def choice(name: str, key: str, label: str, is_open: bool) -> ft.Control:
            switch = ft.Switch(value=is_open, active_track_color=BLUE)
            switch.on_change = self.in_background(lambda _e: change(name, key, switch))
            return ft.Row(
                [ft.Semantics(label=f"{label} can do {name}", content=switch), note(label)],
                spacing=6, tight=True,
            )

        def row(name: str) -> ft.Control:
            only = len(group["jobs"][name])
            return ft.Container(
                ft.Column([
                    ft.Row([
                        ft.Column(
                            [ft.Text(name, size=16, color=INK, weight=ft.FontWeight.W_500),
                             *([note(f"On {only} of {len(parts)}")] if only < len(parts) else [])],
                            spacing=2, expand=True,
                        ),
                        ft.IconButton(
                            ft.Icons.CLOSE, icon_size=18, icon_color=MUTED,
                            tooltip=f"Remove {name}",
                            on_click=lambda _e: ask(
                                self.page, f"Remove {name}?",
                                f"{group['name']} will not need it from today{everywhere}, and "
                                "people are taken off it. Earlier rotas are kept.",
                                self.in_background(lambda: remove(name)), yes="Remove",
                            ),
                        ),
                    ]),
                    ft.Row(
                        [choice(name, "open_to_volunteers", "Volunteers",
                                name not in group["closed"]),
                         choice(name, "open_to_under_18s", "Under 18s",
                                name not in group["adults_only"])],
                        spacing=24, wrap=True,
                    ),
                ], spacing=0),
                padding=ft.Padding.only(bottom=8),
                border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
            )

        self.form.controls = [
            ft.Text(group["name"], size=22, weight=ft.FontWeight.BOLD, color=INK),
            note(f"{when(group)}." + (f" Changes here are made{everywhere}." if several else "")),
            ft.Column([row(name) for name in group["jobs"]], spacing=4,
                      horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
            if group["jobs"] else note("No jobs yet."),
            *([note("Volunteers: members see the job when nobody is on it, and can offer to do it. "
                    "You approve each offer."),
               note("Under 18s: children can do the job. A parent is asked to accept each time.")]
              if group["jobs"] else []),
            ft.Row([kind]),
            primary_button("Add job", self.in_background(add)),
        ]
        self._fit_form()
        self.show_screen(self.form, "Jobs", on_back=self.show_services)

    # --- The rota of one date ---
    def show_rota(self, service_id: int, day: str):
        """On a wide screen beside the services, and on a phone as a screen of its own."""
        self.services_page.calendar.chosen = (service_id, day)
        if self.services_page.is_wide:
            self.show_services()
            return
        rota = self.call_api("GET", f"/admin/services/{service_id}/rota/{day}")
        if rota is None:
            return
        self._remember(rota)

        def arrow(icon, tooltip: str, to: str | None) -> ft.Control:
            return ft.IconButton(
                icon, tooltip=tooltip, icon_color=INK, disabled=to is None,
                on_click=self.in_background(lambda _e: self.show_rota(service_id, to)),
            )

        special = rota["special"]
        self.rota_view.controls = [
            ft.Container(
                ft.Row([
                    *([] if special else [
                        arrow(ft.Icons.CHEVRON_LEFT, "Week before", rota["previous"])]),
                    ft.Text(
                        f"{long_date(day)}, {rota['start']}", size=16, color=INK, expand=True,
                        weight=ft.FontWeight.W_500, text_align=ft.TextAlign.CENTER,
                    ),
                    *([] if special else [
                        arrow(ft.Icons.CHEVRON_RIGHT, "Week after", rota["next"])]),
                ]),
                padding=ft.Padding.symmetric(horizontal=4, vertical=14 if special else 6),
                border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
            ),
            *self._rota(rota),
        ]
        self.show_screen(
            self.rota_view, f"{rota['name']} rota", on_back=self.show_services, scroll=False,
            action=None if rota["is_past"]
            else add_button("Add job", self.in_background(self._show_new_job)),
        )

    def _remember(self, rota: dict):
        """Which rota the buttons for its jobs change."""
        self.service_id, self.day, self.special = rota["id"], rota["date"], rota["special"]

    def _rota(self, rota: dict) -> list[ft.Control]:
        """The jobs of one date, with who does them."""
        has_guest = any("guest_id" in p for job in rota["jobs"] for p in job["people"])
        controls = [
            *([ft.Container(
                warning(f"Only under 18s{' and guests' if has_guest else ''} are serving at this "
                        f"service. Please add an adult{' from your church' if has_guest else ''}."),
                padding=ft.Padding.only(left=16, right=16, top=12),
            )] if rota["needs_adult"] and not rota["is_past"] else []),
            *(self._job(job, rota["is_past"]) for job in rota["jobs"]),
        ]
        if rota["is_past"]:
            controls.append(
                ft.Container(note("This date has passed, so its rota can't be changed."), padding=16)
            )
        elif not rota["jobs"]:
            controls.append(ft.Container(
                ft.Text(
                    "No jobs yet. Add the jobs this service needs"
                    f"{'' if rota['special'] else ' every week'}, such as Speaker or Welcome Team.",
                    size=16, color=MUTED,
                ),
                padding=16,
            ))
        if rota["special"] and not rota["is_past"]:
            controls.append(ft.Container(
                ft.TextButton("Change name or time, or remove", icon=ft.Icons.EDIT_OUTLINED,
                              on_click=self.in_background(
                                  lambda _e: self.show_service(rota, rota["date"]))),
                padding=ft.Padding.symmetric(horizontal=4, vertical=8),
            ))
        return controls

    def _reload(self, _e=None):
        self.show_rota(self.service_id, self.day)

    def _job(self, job: dict, is_past: bool) -> ft.Control:
        choose = self.in_background(lambda _e: self._choose_person(job))
        rows: list[ft.Control] = []
        if job["open_to_volunteers"] and not is_past:
            rows.append(note("Open to volunteers"))
        for person in job["people"]:
            words = [ft.Text(person["name"], size=16, color=INK)]
            if "guest_id" in person:
                words.append(note(guest_words(person)))
                if person["phone"]:
                    words.append(note(person["phone"]))
            if person["answer"]:
                status, needs_action = answer_status(person)
                words.append(
                    ft.Text(status, size=14, color=AMBER if needs_action and not is_past else MUTED)
                )
            rows.append(ft.Row(
                [
                    picture(person["name"], 34),
                    ft.Column(words, spacing=0, expand=True),
                    *([] if is_past else [ft.IconButton(
                        ft.Icons.CLOSE, icon_size=18, icon_color=MUTED,
                        tooltip=f"Take {person['name']} off {job['name']}",
                        on_click=self.in_background(
                            lambda _e, person=person: self._take_off(job, person)),
                    )]),
                ],
                spacing=12,
            ))
            if person["note"]:
                rows.append(message(person["note"]))
            if person["answer"] == "declined" and not is_past:
                rows.append(buttons(line_button(
                    "Choose someone else",
                    self.in_background(lambda _e, person=person: self._choose_person(
                        job, instead_of=person["party_id"])),
                    job["name"],
                )))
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
                ft.PopupMenuItem(
                    "Keep for adults only" if job["open_to_under_18s"] else "Open to under 18s",
                    icon=ft.Icons.CHILD_CARE,
                    on_click=self.in_background(
                        lambda _e: self._switch(job, "open_to_under_18s")),
                ),
                ft.PopupMenuItem(
                    "Close to volunteers" if job["open_to_volunteers"] else "Open to volunteers",
                    icon=ft.Icons.VOLUNTEER_ACTIVISM_OUTLINED,
                    on_click=self.in_background(
                        lambda _e: self._switch(job, "open_to_volunteers")),
                ),
                ft.PopupMenuItem("Remove this job", icon=ft.Icons.DELETE_OUTLINE,
                                 on_click=lambda _e: self._ask_to_stop(job)),
            ],
        )
        return ft.Container(
            content=ft.Column(
                [
                    ft.Row([ft.Container(heading(
                                job["name"] + (", open to under 18s" if job["open_to_under_18s"]
                                               and not is_past else "")), expand=True),
                            *([] if is_past else [menu])]),
                    *rows,
                ],
                spacing=6,
            ),
            padding=ft.Padding.only(left=16, right=8, top=12 if is_past else 2, bottom=12),
            border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
        )

    def _choose_person(self, job: dict, instead_of: int | None = None, back=None):
        """`instead_of` declined and is taken off. `back` opens the screen to return to."""
        back = back or self._reload

        def put(kind: str, who: dict):
            body = {**who, "date": self.day, "instead_of": instead_of}
            if self.call_api("POST", f"/admin/jobs/{job['id']}/{kind}", body) is not None:
                back()

        def chosen(person: dict):
            if "guest_id" in person:
                put("guests", {"guest_id": person["guest_id"]})
            else:
                put("people", person_ids(person))

        def again(_e=None):
            self._choose_person(job, instead_of, back)

        def add_guest(name: str):
            self._show_guest_form("Add a guest", GuestForm(
                self.page, self.in_background, {"name": name}, f"Add as {job['name']}",
                lambda details: put("guests", {"guest": details})), again)

        def change_guest(guest: dict):
            path = f"/admin/guests/{guest['guest_id']}"

            def save(details: dict):
                if self.call_api("PUT", path, details) is not None:
                    again()

            def remove():
                if self.call_api("DELETE", path) is not None:
                    again()

            self._show_guest_form("Guest", GuestForm(
                self.page, self.in_background, guest, "Save changes", save, remove), again)

        def allow():
            body = {"open_to_under_18s": True}
            if self.call_api("PUT", f"/admin/jobs/{job['id']}", body) is not None:
                self._choose_person({**job, "open_to_under_18s": True}, instead_of, back)

        self.picker.show(
            job["name"], chosen, on_back=back, under_18s=job["open_to_under_18s"],
            on_allow=allow, on_add_guest=add_guest if job["allows_guests"] else None,
            on_change_guest=change_guest,
            no_guests="" if job["allows_guests"]
            else "Guests can’t do this job, because it needs safeguarding checks.",
        )

    def _show_guest_form(self, name: str, form: GuestForm, on_back):
        self.form.controls = form.controls
        self._fit_form()
        self.show_screen(self.form, name, on_back=on_back)

    def _switch(self, job: dict, key: str):
        """Open the job to under 18s or to volunteers on all dates, or close it to them."""
        body = {key: not job[key]}
        if self.call_api("PUT", f"/admin/jobs/{job['id']}", body) is not None:
            self._reload()

    def _take_off(self, job: dict, person: dict):
        who = (f"guests/{person['guest_id']}" if "guest_id" in person
               else f"people/{person['party_id']}")
        if self.call_api("DELETE", f"/admin/jobs/{job['id']}/{who}/{self.day}") is not None:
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
            ft.Text(f"The job is added to this service{'' if self.special else ' every week'}.", size=16, color=MUTED),
            ft.Row([kind]),
            primary_button("Add job", self.in_background(save)),
        ]
        self._fit_form()
        self.show_screen(self.form, "Add job", on_back=self._reload)
