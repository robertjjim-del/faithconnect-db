"""The Services and schedules page: the week, the services with their jobs, and coming dates.

`RotaScreens` creates one `ServicesPage` and shows its `view`. On a wide screen
the jobs of the chosen service are beside the list, on a phone they are under it.
"""

from datetime import date

import flet as ft

from directory_screens import note
from member_screens import AMBER, BLUE, INK, LINE, MUTED

PALE_BLUE = "#DCE8F8"
DARK_BLUE = "#0B4A9C"
GROUND = "#F5F4F0"
# From this width on, the page has seven days side by side and two columns.
WIDE = 900
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
# The background and text of a service in the week.
COLORS = {
    "Sunday Worship": ("#2B4478", ft.Colors.WHITE),
    "Bible Study": ("#FCEFD6", "#6B3F00"),
    "Youth Service": ("#E0F1E8", "#1B5A3C"),
}
OTHER_COLORS = ("#E6EDF8", "#1F3B73")


def open_jobs(jobs: int, to_fill: int) -> str:
    """Such as "4 jobs, 1 to fill"."""
    if not jobs:
        return "no jobs yet"
    return f"{count_jobs(jobs)}, " + (f"{to_fill} to fill" if to_fill else "all filled")


def count_jobs(jobs: int) -> str:
    return f"{jobs} {'job' if jobs == 1 else 'jobs'}"


def date_tile(value: str, special: bool = False) -> ft.Control:
    day = date.fromisoformat(value)
    ink = ft.Colors.WHITE if special else DARK_BLUE
    return ft.Container(
        content=ft.Column(
            [
                ft.Text(f"{day:%a}", size=12, color=ink),
                ft.Text(str(day.day), size=17, weight=ft.FontWeight.BOLD, color=ink),
            ],
            spacing=0,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        width=48, height=48, border_radius=6, bgcolor=BLUE if special else PALE_BLUE,
    )


def group_services(found: dict) -> list[dict]:
    """The services as people think of them, from the answer of `/admin/services`.

    The same service at the same time on several days is one entry, and so are all
    dates of a special service. `parts` has the backend's service for each day or
    date, and `jobs` the names of the jobs, each with the parts that need it.
    `adults_only` has the names of the jobs that are not open to under 18s everywhere.
    """
    groups: dict[tuple, dict] = {}
    for special, services in ((False, found["weekly"]), (True, found["special"])):
        for service in services:
            key = (service["name"], *([] if special else [service["start"], service["end"]]))
            group = groups.setdefault((special, *key), {
                "key": (special, *key), "name": service["name"], "special": special,
                "parts": [], "jobs": {}, "adults_only": set(),
            })
            group["parts"].append(service)
            for job in service["needs"]:
                group["jobs"].setdefault(job["name"], []).append(job["id"])
                if not job["open_to_under_18s"]:
                    group["adults_only"].add(job["name"])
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


def panel(*controls: ft.Control, **options) -> ft.Control:
    return ft.Container(
        ft.Column(list(controls), spacing=10, tight=True,
                  horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
        padding=16, bgcolor=ft.Colors.WHITE, border=ft.Border.all(1, LINE), border_radius=12,
        **options,
    )


def title(value: str) -> ft.Text:
    return ft.Text(value, size=17, weight=ft.FontWeight.BOLD, color=INK)


class ServicesPage:
    """Draws the page. `on_add`, `on_change`, `on_edit_jobs` and `on_rota` open the other screens.

    They get nothing, a service, a group from `group_services`, and a service with its date.
    """

    def __init__(self, page: ft.Page, on_add, on_change, on_edit_jobs, on_rota):
        self.page = page
        self.on_add, self.on_change = on_add, on_change
        self.on_edit_jobs, self.on_rota = on_edit_jobs, on_rota
        self.found: dict = {"weekly": [], "special": [], "coming": []}
        # The key of the group whose jobs are shown.
        self.chosen: tuple | None = None
        self.is_wide = False
        self.view = ft.ListView(expand=True, padding=16, spacing=16, visible=False)

    def clear(self):
        self.found = {"weekly": [], "special": [], "coming": []}
        self.chosen, self.view.controls = None, []

    def show(self, found: dict):
        self.found = found
        self._draw()

    def resized(self):
        """Switch between the wide and the narrow layout."""
        if self.view.visible and self.is_wide != self._fits_wide():
            self._draw()
            self.page.update()

    def _fits_wide(self) -> bool:
        return (self.page.width or 0) >= WIDE

    def _choose(self, key: tuple):
        # On a phone a second tap closes the jobs again.
        self.chosen = None if key == self.chosen and not self.is_wide else key
        self._draw()
        self.page.update()

    def _draw(self):
        self.is_wide = self._fits_wide()
        self.view.padding = 28 if self.is_wide else 16
        groups = group_services(self.found)
        if self.is_wide and groups and self.chosen not in [g["key"] for g in groups]:
            self.chosen = groups[0]["key"]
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
                        note("Your services and the jobs each one needs"),
                    ],
                    spacing=2, expand=True,
                ),
                add,
            ],
            spacing=12,
        )]
        if not groups:
            controls.append(panel(ft.Text(
                "No services yet. Add a weekly service, such as Sunday Worship, or a special "
                "one, such as a Christmas service. Then you can plan who does what.",
                size=16, color=MUTED,
            )))
        else:
            if self.found["weekly"]:
                controls.append(self._week())
            if self.is_wide:
                chosen = next(g for g in groups if g["key"] == self.chosen)
                controls.append(ft.Row(
                    [
                        self._services(groups, expand=True),
                        ft.Column(
                            [panel(*self._jobs(chosen)), self._coming()], spacing=16, expand=True,
                            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                        ),
                    ],
                    spacing=16, vertical_alignment=ft.CrossAxisAlignment.START,
                ))
            else:
                controls += [self._services(groups), self._coming()]
        self.view.controls = controls

    # --- The week ---
    def _week(self) -> ft.Control:
        days = [(day, [s for s in self.found["weekly"] if s["day"] == day]) for day in DAYS]
        if not self.is_wide:
            return panel(title("Weekly pattern"), *(
                ft.Row(
                    [
                        ft.Container(
                            ft.Text(day[:3], size=14, weight=ft.FontWeight.W_600, color=INK),
                            width=36, padding=ft.Padding.only(top=9),
                        ),
                        ft.Column([self._block(s) for s in services], spacing=6, expand=True,
                                  horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    ],
                    spacing=8, vertical_alignment=ft.CrossAxisAlignment.START,
                )
                for day, services in days if services
            ))
        # All seven days are as tall as the fullest one.
        height = max(140, 44 + 62 * max(len(services) for _day, services in days))
        return panel(title("Weekly pattern"), ft.Row(
            [
                ft.Container(
                    ft.Column(
                        [ft.Text(day, size=14, weight=ft.FontWeight.W_600, color=INK),
                         *(self._block(s) for s in services)],
                        spacing=6, horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    ),
                    expand=True, height=height, padding=8, bgcolor=GROUND, border_radius=8,
                )
                for day, services in days
            ],
            spacing=8,
        ))

    def _block(self, service: dict) -> ft.Control:
        background, ink = COLORS.get(service["name"], OTHER_COLORS)
        return ft.Container(
            ft.Column(
                [
                    ft.Text(service["name"], size=13, weight=ft.FontWeight.W_600, color=ink,
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(f"{service['start']} to {service['end']}", size=13, color=ink,
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                ],
                spacing=1,
            ),
            padding=8, bgcolor=background, border_radius=8, ink=True,
            tooltip=f"Change {service['name']} on {service['day']}s",
            on_click=lambda _e: self.on_change(service),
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
                        *([] if self.is_wide else [ft.Icon(
                            ft.Icons.EXPAND_LESS if on else ft.Icons.EXPAND_MORE,
                            size=20, color=MUTED,
                        )]),
                    ],
                    spacing=8,
                ),
                padding=ft.Padding.symmetric(horizontal=8, vertical=11),
                border_radius=8, bgcolor="#EEF3FB" if on else None, ink=True,
                on_click=lambda _e, key=group["key"]: self._choose(key),
            ))
            if on and not self.is_wide:
                rows.append(ft.Container(
                    ft.Column(self._jobs(group), spacing=10,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                    padding=ft.Padding.only(left=8, right=8, bottom=8),
                ))
            rows.append(ft.Divider(height=1, color=LINE))
        return panel(title("Services"), ft.Column(rows[:-1], spacing=4), **options)

    def _jobs(self, group: dict) -> list[ft.Control]:
        edit = ft.OutlinedButton(
            "Edit jobs", style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8)),
            on_click=lambda _e: self.on_edit_jobs(group),
        )
        parts = group["parts"]
        return [
            ft.Row(
                [ft.Container(title(f"Jobs: {group['name']}"), expand=True), edit], spacing=8
            ),
            ft.Row(
                [
                    ft.Container(
                        ft.Text(name, size=14, color=INK), border=ft.Border.all(1, "#C3CBD9"),
                        padding=ft.Padding.symmetric(horizontal=12, vertical=6), border_radius=20,
                    )
                    for name in group["jobs"]
                ],
                wrap=True, spacing=8, run_spacing=8,
            ) if group["jobs"] else note(
                "No jobs yet. Add the jobs this service needs, such as Speaker or Welcome Team."
            ),
            # A special service is changed on the page of its date.
            *([] if group["special"] else [ft.Row(
                [
                    ft.TextButton(
                        "Change or stop" + (f" {part['day']}" if len(parts) > 1 else ""),
                        icon=ft.Icons.EDIT_OUTLINED, on_click=lambda _e, p=part: self.on_change(p),
                    )
                    for part in parts
                ],
                wrap=True, spacing=0, run_spacing=0,
            )]),
        ]

    # --- Coming dates ---
    def _coming(self) -> ft.Control:
        coming = self.found["coming"]
        listed = {(c["service_id"], c["date"]) for c in coming}
        later = [s for s in self.found["special"] if (s["service_id"], s["date"]) not in listed]
        rows = [self._date_row(c) for c in coming]
        if later:
            rows += [title("Later special services"), *(self._date_row(s, True) for s in later)]
        return panel(title("Next four weeks"), note("Tap a date to choose who does what."), *rows)

    def _date_row(self, service: dict, with_month: bool = False) -> ft.Control:
        words = f"{service['start']}, {open_jobs(service['jobs'], service['to_fill'])}"
        if with_month:
            words = f"{date.fromisoformat(service['date']):%B %Y}, {words}"
        return ft.Container(
            ft.Row(
                [
                    date_tile(service["date"], service["special"]),
                    ft.Column(
                        [ft.Text(service["name"], size=15, weight=ft.FontWeight.W_600, color=INK),
                         ft.Text(words, size=14, color=AMBER if service["to_fill"] else MUTED)],
                        spacing=2, expand=True,
                    ),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20),
                ],
                spacing=12,
            ),
            border_radius=8, ink=True, on_click=lambda _e: self.on_rota(service),
        )
