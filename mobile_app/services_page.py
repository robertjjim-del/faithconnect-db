"""The Services and schedules page for admins: what needs an answer, the calendar, and the
services with their jobs.

`RotaScreens` creates one `ServicesPage` and shows its `view`. On a wide screen the
rota of the date chosen in the calendar is beside the services. On a phone it is a
screen of its own.
"""

from datetime import date

import flet as ft

from directory_screens import note
from member_screens import AMBER, BLUE, INK, LINE, MUTED
from service_calendar import ServiceCalendar
from service_parts import (
    DARK_BLUE, GREEN, PALE_GREEN, buttons, job_row, line_button, main_button, message, panel,
    title, words,
)


def answers_in_words(answers: list[dict]) -> str:
    """Such as "1 person can't do a job, 2 people offered to help", or nothing."""
    parts = []
    for kind, text in (("declined", "can’t do a job"), ("offer", "offered to help")):
        count = sum(a["kind"] == kind for a in answers)
        if count:
            parts.append(f"{count} {'person' if count == 1 else 'people'} {text}")
    return ", ".join(parts)


def count_jobs(jobs: int) -> str:
    return f"{jobs} {'job' if jobs == 1 else 'jobs'}"


def group_services(found: dict) -> list[dict]:
    """The services as people think of them, from the answer of `/admin/services`.

    The same service at the same time on several days is one entry, and so are all
    dates of a special service. `parts` has the backend's service for each day or
    date, and `jobs` the names of the jobs, each with the parts that need it.
    `adults_only` has the names of the jobs that are not open to under 18s everywhere,
    and `closed` those that are not open to volunteers everywhere.
    """
    groups: dict[tuple, dict] = {}
    for special, services in ((False, found["weekly"]), (True, found["special"])):
        for service in services:
            key = (service["name"], *([] if special else [service["start"], service["end"]]))
            group = groups.setdefault((special, *key), {
                "key": (special, *key), "name": service["name"], "special": special,
                "parts": [], "jobs": {}, "adults_only": set(), "closed": set(),
            })
            group["parts"].append(service)
            for job in service["needs"]:
                group["jobs"].setdefault(job["name"], []).append(job["id"])
                if not job["open_to_under_18s"]:
                    group["adults_only"].add(job["name"])
                if not job["open_to_volunteers"]:
                    group["closed"].add(job["name"])
    return list(groups.values())


def when(group: dict) -> str:
    """Such as "Mondays 18:00 to 19:00", or the next date of a special service."""
    first = group["parts"][0]
    times = f"{first['start']} to {first['end']}"
    if group["special"]:
        day = date.fromisoformat(first["date"])
        more = len(group["parts"]) - 1
        return f"Next: {day:%a} {day.day} {day:%b} {day.year}, {times}" + (
            f", and {more} more {'date' if more == 1 else 'dates'}" if more else ""
        )
    days = [part["day"] for part in group["parts"]]
    return f"{days[0]}s {times}" if len(days) == 1 else (
        f"{', '.join(day[:3] for day in days)} {times}"
    )


class ServicesPage:
    """Draws the page and passes on what was tapped to `on`, which is `RotaScreens`."""

    def __init__(self, page: ft.Page, on, load_calendar, on_add):
        self.page, self.on, self.on_add = page, on, on_add
        self.calendar = ServiceCalendar(
            page, load_calendar, on_open=on.open_date, in_background=on.in_background,
            to_fill=lambda s: s["to_fill"] and f"{s['to_fill']} to fill",
            needs_first=True,
        )
        self.view = ft.ListView(expand=True, padding=16, spacing=16, visible=False)
        self.clear()

    def clear(self):
        self.found: dict = {"weekly": [], "special": [], "coming": []}
        self.answers: list[dict] = []
        # What the rota of the chosen date looks like, for a wide screen.
        self.rota: list[ft.Control] = []
        # What was just done with an answer.
        self.done = ""
        # The key of the group whose jobs are shown.
        self.chosen: tuple | None = None
        self.was_wide = False
        self.view.controls = []
        self.calendar.clear()

    @property
    def is_wide(self) -> bool:
        return self.calendar.is_wide

    def resized(self):
        """Switch between the wide and the narrow layout."""
        if self.view.visible and self.was_wide != self.is_wide:
            self.on.in_background(self.on.show_services)()

    def _choose(self, key: tuple):
        # A second tap closes the jobs again.
        self.chosen = None if key == self.chosen else key
        self.draw()
        self.page.update()

    def draw(self):
        self.was_wide = self.is_wide
        self.view.padding = 28 if self.is_wide else 16
        groups = group_services(self.found)
        add = ft.FilledButton(
            "Add service", icon=ft.Icons.ADD, height=46, bgcolor=BLUE, color=ft.Colors.WHITE,
            style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)), on_click=self.on_add,
        )
        controls: list[ft.Control] = [ft.Row(
            [
                ft.Column(
                    [
                        *([ft.Text("Services and schedules", size=28, color=INK,
                                   weight=ft.FontWeight.BOLD)] if self.is_wide else []),
                        note("Tap a service to choose who does what"),
                    ],
                    spacing=2, expand=True,
                ),
                add,
            ],
            spacing=12,
        )]
        if self.answers or self.done:
            controls.append(self._to_answer())
        if not groups:
            controls.append(panel(ft.Text(
                "No services yet. Add a weekly service, such as Sunday Worship, or a special "
                "one, such as a Christmas service. Then you can plan who does what.",
                size=16, color=MUTED,
            )))
        if groups or self.calendar.services:
            self.calendar.draw()
            controls.append(self.calendar.control)
        if groups and self.is_wide:
            controls.append(ft.Row(
                [
                    panel(*(self.rota or [note("Tap a service in the calendar.")]), expand=True),
                    self._services(groups, expand=True),
                ],
                spacing=16, vertical_alignment=ft.CrossAxisAlignment.START,
            ))
        elif groups:
            controls.append(self._services(groups))
        self.view.controls = controls

    # --- What needs an answer ---
    def _to_answer(self) -> ft.Control:
        rows: list[ft.Control] = [ft.Row(
            [
                title("Needs your answer"),
                *([ft.Container(
                    ft.Text(str(len(self.answers)), size=14, color=ft.Colors.WHITE,
                            weight=ft.FontWeight.BOLD),
                    height=26, padding=ft.Padding.symmetric(horizontal=9), bgcolor=AMBER,
                    border_radius=13, alignment=ft.Alignment.CENTER,
                )] if self.answers else []),
            ],
            spacing=10,
        )]
        if self.done:
            rows.append(ft.Container(
                ft.Text(self.done, size=15, color=GREEN), padding=12, bgcolor=PALE_GREEN,
                border_radius=8,
            ))
        if not self.answers:
            rows.append(note("You have answered everything."))
        rows += [self._answer(a) for a in self.answers]
        box = panel(*rows)
        if self.answers:
            box.border = ft.Border.all(1, "#D9A45B")
        return box

    def _answer(self, answer: dict) -> ft.Control:
        about = f"{answer['job']}, {answer['service']}"

        def do(action, *options):
            return self.on.in_background(lambda _e: action(answer, *options))

        if answer["kind"] == "offer":
            line = words(f"{answer['name']} offered to do this", DARK_BLUE)
            row = [main_button("Approve", do(self.on.answer_offer, True), about),
                   line_button("Not this time", do(self.on.answer_offer, False), about)]
        else:
            line = words(f"{answer['name']} can’t do this", AMBER)
            row = [main_button("Choose someone else", do(self.on.choose_instead), about),
                   line_button("Just take them off", do(self.on.take_off), about)]
        return job_row(
            answer, answer["job"], line,
            *([message(answer["note"])] if answer["note"] else []),
            *([note("Someone else is already on this job.")] if answer["is_filled"] else []),
            buttons(*row),
        )

    # --- The services and their jobs ---
    def _services(self, groups: list[dict], **options) -> ft.Control:
        rows: list[ft.Control] = []
        for group in groups:
            on = group["key"] == self.chosen
            rows.append(ft.Container(
                ft.Row(
                    [
                        ft.Column(
                            [ft.Text(group["name"], size=15, weight=ft.FontWeight.W_600, color=INK),
                             note(when(group))],
                            spacing=2, expand=True,
                        ),
                        ft.Container(
                            ft.Text(count_jobs(len(group["jobs"])), size=13, color=INK,
                                    weight=ft.FontWeight.W_500),
                            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                            bgcolor="#ECEAE4", border_radius=20,
                        ),
                        ft.Icon(ft.Icons.EXPAND_LESS if on else ft.Icons.EXPAND_MORE, size=20,
                                color=MUTED),
                    ],
                    spacing=8,
                ),
                padding=ft.Padding.symmetric(horizontal=8, vertical=11),
                border_radius=8, bgcolor="#EEF3FB" if on else None, ink=True,
                on_click=lambda _e, key=group["key"]: self._choose(key),
            ))
            if on:
                rows.append(ft.Container(
                    ft.Column(self._jobs(group), spacing=10,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    padding=ft.Padding.only(left=8, right=8, bottom=8),
                ))
            rows.append(ft.Divider(height=1, color=LINE))
        return panel(title("Services"), note("Tap one to change its jobs or times."),
                     ft.Column(rows[:-1], spacing=4), **options)

    def _jobs(self, group: dict) -> list[ft.Control]:
        edit = ft.OutlinedButton(
            "Edit jobs", style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
            on_click=self.on.in_background(lambda _e: self.on.show_jobs(group)),
        )
        parts = group["parts"]
        if group["special"]:
            # A special service is changed on the page of its date.
            changes = [(f"Open {short_date(part['date'])}", ft.Icons.CALENDAR_TODAY,
                        self.on.in_background(
                            lambda _e, p=part: self.on.show_rota(p["service_id"], p["date"])))
                       for part in parts]
        else:
            changes = [("Change or stop" + (f" {part['day']}" if len(parts) > 1 else ""),
                        ft.Icons.EDIT_OUTLINED, lambda _e, p=part: self.on.show_service(p))
                       for part in parts]
        return [
            ft.Row(
                [ft.Container(title(f"Jobs: {group['name']}"), expand=True), edit], spacing=8
            ),
            ft.Row(
                [
                    self._job_name(name, is_open=name not in group["closed"])
                    for name in group["jobs"]
                ],
                wrap=True, spacing=8, run_spacing=8,
            ) if group["jobs"] else note(
                "No jobs yet. Add the jobs this service needs, such as Speaker or Welcome Team."
            ),
            *([note("Members can volunteer for the jobs with a hand. Tap Edit jobs to choose them."
                    if len(group["closed"]) < len(group["jobs"]) else
                    "No job is open to volunteers yet. Tap Edit jobs to choose which are.")]
              if group["jobs"] else []),
            ft.Row(
                [ft.TextButton(label, icon=icon, on_click=open_it)
                 for label, icon, open_it in changes],
                wrap=True, spacing=0, run_spacing=0,
            ),
        ]

    @staticmethod
    def _job_name(name: str, is_open: bool) -> ft.Control:
        return ft.Container(
            ft.Row(
                [
                    *([ft.Icon(ft.Icons.VOLUNTEER_ACTIVISM_OUTLINED, size=16, color=GREEN,
                               semantics_label="Open to volunteers:")] if is_open else []),
                    ft.Text(name, size=14, color=INK),
                ],
                spacing=6, tight=True,
            ),
            border=ft.Border.all(1, GREEN if is_open else "#C3CBD9"),
            bgcolor=PALE_GREEN if is_open else None,
            padding=ft.Padding.symmetric(horizontal=12, vertical=6), border_radius=20,
        )


def short_date(value: str) -> str:
    """Such as "Sun 27 Dec"."""
    day = date.fromisoformat(value)
    return f"{day:%a} {day.day} {day:%b}"
