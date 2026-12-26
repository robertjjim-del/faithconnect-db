"""The calendar of services, by week or by month, for admins and members.

Each page with a calendar creates one `ServiceCalendar` and shows its `control`. On a
wide screen seven days are side by side. On a phone a month has dots, with the
services of the chosen day under it, and a week is a list.
"""

from calendar import monthrange
from datetime import date, timedelta

import flet as ft

from calendar_fields import tap_box
from directory_screens import note
from member_screens import AMBER, BLUE, INK, LINE, MUTED
from service_parts import (
    COLORS, DARK_BLUE, GROUND, OTHER_COLORS, WIDE, long_date, panel, words,
)

DAY = timedelta(days=1)
PAST_COLORS = ("#E6E4DE", "#525C70")
# The dots on a phone, which need more contrast than the backgrounds.
DOTS = {"Sunday Worship": "#2B4478", "Bible Study": "#D08A1E", "Youth Service": "#3C8F64"}
OTHER_DOT = "#6E8FCB"


def monday_of(day: date) -> date:
    return day - day.weekday() * DAY


def shown_dates(at: date, by_month: bool) -> tuple[date, date]:
    """The first and last date on the screen. A month is filled up to whole weeks."""
    if not by_month:
        return monday_of(at), monday_of(at) + 6 * DAY
    last = at.replace(day=monthrange(at.year, at.month)[1])
    return monday_of(at.replace(day=1)), monday_of(last) + 6 * DAY


def moved(at: date, by_month: bool, step: int) -> date:
    """The same day a week later, or the first of the next month. `step` can be -1."""
    if not by_month:
        return at + 7 * step * DAY
    months = at.year * 12 + at.month - 1 + step
    return date(months // 12, months % 12 + 1, 1)


def title_of(at: date, by_month: bool) -> str:
    """Such as "January 2027", or "28 December to 3 January 2027"."""
    if by_month:
        return f"{at:%B %Y}"
    first, last = shown_dates(at, False)
    month = f" {first:%B}" if first.month != last.month else ""
    return f"{first.day}{month} to {last.day} {last:%B %Y}"


class ServiceCalendar:
    """`load` gets the first and last date and returns their services, or None if that failed.

    `on_open` gets the service that was tapped, with its `service_id` and `date`.
    `to_fill` gets a service and returns the words for its open jobs, if it has any.
    With `needs_first` those words are shown even if the user serves there.
    """

    def __init__(self, page: ft.Page, load, on_open, in_background, to_fill,
                 needs_first: bool = False):
        self.page, self.load, self.on_open = page, load, on_open
        self.in_background, self.to_fill = in_background, to_fill
        self.needs_first = needs_first
        self.control = panel()
        self.clear()

    def clear(self):
        self.by_month, self.at = True, date.today()
        self.services: list[dict] = []
        # The service that is open beside or under the calendar: its id and date.
        self.chosen: tuple[int, str] | None = None
        self.is_loaded = False
        self.control.content.controls = []

    @property
    def is_wide(self) -> bool:
        return (self.page.width or 0) >= WIDE

    def refresh(self) -> bool:
        """Load the dates again and draw them."""
        found = self.load(*shown_dates(self.at, self.by_month))
        if found is None:
            return False
        self.services = found
        if not self.is_loaded:
            # Start with the next service, so that there is something to see.
            self.is_loaded = True
            coming = next((s for s in found if s["date"] >= date.today().isoformat()), None)
            if coming:
                self.at = date.fromisoformat(coming["date"]) if (
                    coming["date"][:7] == self.at.isoformat()[:7]) else self.at
                self.chosen = (coming["service_id"], coming["date"])
        self.draw()
        return True

    def _go(self, at: date, by_month: bool):
        before = self.at, self.by_month
        self.at, self.by_month = at, by_month
        if not self.refresh():
            self.at, self.by_month = before
        self.page.update()

    def _on(self, day: date) -> list[dict]:
        return [s for s in self.services if s["date"] == day.isoformat()]

    # --- Drawing ---
    def draw(self):
        first, last = shown_dates(self.at, self.by_month)
        days = [first + n * DAY for n in range((last - first).days + 1)]
        if self.is_wide:
            body = self._grid(days)
        else:
            body = self._dots(days) if self.by_month else self._list(days)
        self.control.content.controls = [self._header(), *body]

    def _header(self) -> ft.Control:
        unit = "month" if self.by_month else "week"

        def arrow(icon, label: str, step: int) -> ft.Control:
            return ft.IconButton(
                icon, tooltip=label, icon_color=INK,
                on_click=self.in_background(
                    lambda _e: self._go(moved(self.at, self.by_month, step), self.by_month)),
            )

        def tab(label: str, by_month: bool) -> ft.Control:
            on = by_month == self.by_month
            choose = self.in_background(lambda _e: self._go(self.at, by_month))
            return ft.Semantics(
                button=True, selected=on, label=label, exclude_semantics=True, on_tap=choose,
                expand=not self.is_wide,
                content=ft.Container(
                    ft.Text(label, size=15, weight=ft.FontWeight.W_600,
                            color=DARK_BLUE if on else MUTED),
                    height=40, width=88 if self.is_wide else None, border_radius=9, ink=True,
                    alignment=ft.Alignment.CENTER, bgcolor=ft.Colors.WHITE if on else None,
                    on_click=choose,
                ),
            )

        tabs = ft.Container(
            ft.Row([tab("Week", False), tab("Month", True)], spacing=4, tight=self.is_wide),
            padding=4, border_radius=12, bgcolor="#E3E8F1",
        )
        back = arrow(ft.Icons.CHEVRON_LEFT, f"Previous {unit}", -1)
        on = arrow(ft.Icons.CHEVRON_RIGHT, f"Next {unit}", 1)
        name = ft.Text(
            title_of(self.at, self.by_month), size=19 if self.is_wide else 16, color=INK,
            weight=ft.FontWeight.BOLD, expand=True,
            text_align=None if self.is_wide else ft.TextAlign.CENTER,
        )
        today = ft.TextButton(
            "Today", on_click=self.in_background(lambda _e: self._go(date.today(), self.by_month))
        )
        if self.is_wide:
            return ft.Row([back, on, name, today, tabs], spacing=8)
        return ft.Column([tabs, ft.Row([back, name, on], spacing=0)], spacing=6)

    # --- Wide: seven days side by side ---
    def _grid(self, days: list[date]) -> list[ft.Control]:
        rows: list[ft.Control] = [ft.Row(
            [ft.Container(ft.Text(f"{day:%A}", size=13, color=MUTED, weight=ft.FontWeight.W_600),
                          expand=True, padding=ft.Padding.only(left=8)) for day in days[:7]],
            spacing=6,
        )]
        for n in range(0, len(days), 7):
            week = days[n:n + 7]
            # All days of a week are as tall as the fullest one.
            needed = max(sum(76 if self._tag(s) else 52 for s in self._on(day)) for day in week)
            height = max(104 if self.by_month else 180, 44 + needed)
            rows.append(ft.Row([self._cell(day, height) for day in week], spacing=6))
        return [ft.Column(rows, spacing=6)]

    def _cell(self, day: date, height: int) -> ft.Control:
        is_today = day == date.today()
        is_other = self.by_month and day.month != self.at.month
        return ft.Container(
            ft.Column(
                [
                    ft.Container(
                        ft.Text(str(day.day), size=14, weight=ft.FontWeight.W_600,
                                color=ft.Colors.WHITE if is_today else MUTED if is_other else INK),
                        width=26, height=26, border_radius=13, alignment=ft.Alignment.CENTER,
                        bgcolor=BLUE if is_today else None,
                    ),
                    *(self._block(s) for s in self._on(day)),
                ],
                spacing=6,
            ),
            expand=True, height=height, padding=6, border_radius=8,
            bgcolor="#FBFAF8" if is_other else GROUND,
        )

    def _tag(self, service: dict) -> tuple[str, str] | None:
        """The words under a service, and their colour."""
        if service["date"] < date.today().isoformat():
            return None
        needed = self.to_fill(service)
        if service["is_mine"] and not (needed and self.needs_first):
            return "You serve", DARK_BLUE
        return (needed, AMBER) if needed else None

    def _block(self, service: dict) -> ft.Control:
        is_past = service["date"] < date.today().isoformat()
        background, ink = PAST_COLORS if is_past else COLORS.get(service["name"], OTHER_COLORS)
        times = service["start"] if self.by_month else f"{service['start']} to {service['end']}"
        tag = self._tag(service)
        on = self.chosen == (service["service_id"], service["date"])

        def line(value: str, **options) -> ft.Text:
            return ft.Text(value, size=13, color=ink, max_lines=1,
                           overflow=ft.TextOverflow.ELLIPSIS, **options)

        open_it = self.in_background(lambda _e: self.on_open(service))
        return ft.Semantics(
            button=True, selected=on, exclude_semantics=True, on_tap=open_it,
            label=f"{service['name']}, {long_date(service['date'])} at {service['start']}"
            + (f", {tag[0]}" if tag else ""),
            content=ft.Container(
                ft.Column(
                    [
                        line(service["name"], weight=ft.FontWeight.W_600), line(times),
                        *([ft.Container(
                            ft.Text(tag[0], size=12, color=tag[1], weight=ft.FontWeight.W_600),
                            padding=ft.Padding.symmetric(horizontal=8, vertical=1),
                            bgcolor=ft.Colors.WHITE, border_radius=10,
                        )] if tag else []),
                    ],
                    spacing=1,
                ),
                width=float("inf"), padding=ft.Padding.symmetric(horizontal=7, vertical=4),
                border=ft.Border.all(2, BLUE if on else background), bgcolor=background,
                border_radius=8, ink=True, on_click=open_it,
            ),
        )

    # --- Phone: a month with dots, or a week as a list ---
    def _dots(self, days: list[date]) -> list[ft.Control]:
        def cell(day: date) -> ft.Control:
            on, is_today = day == self.at, day == date.today()
            services = self._on(day)
            ink = MUTED if day.month != self.at.month else DARK_BLUE if is_today else INK
            return tap_box(
                ft.Column(
                    [
                        ft.Text(str(day.day), size=15, color=ft.Colors.WHITE if on else ink,
                                weight=ft.FontWeight.BOLD if on or is_today
                                else ft.FontWeight.W_500),
                        ft.Row(
                            [ft.Container(
                                width=6, height=6, border_radius=3,
                                bgcolor=ft.Colors.WHITE if on
                                else DOTS.get(s["name"], OTHER_DOT),
                            ) for s in services[:4]],
                            spacing=3, height=6, alignment=ft.MainAxisAlignment.CENTER,
                        ),
                    ],
                    spacing=2, alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                f"{long_date(day.isoformat())}, "
                + (", ".join(s["name"] for s in services) or "no services"),
                self.in_background(lambda _e: self._pick(day)), selected=on, height=44,
                bgcolor=BLUE if on else ft.Colors.WHITE,
                edge=BLUE if on or is_today else ft.Colors.WHITE,
            )

        letters = ft.Row(
            [ft.Text(f"{day:%a}", size=12, color=MUTED, expand=True,
                     text_align=ft.TextAlign.CENTER) for day in days[:7]],
            spacing=3,
        )
        weeks = [ft.Row([cell(day) for day in days[n:n + 7]], spacing=3)
                 for n in range(0, len(days), 7)]
        services = self._on(self.at)
        return [
            ft.Column([letters, *weeks], spacing=3),
            words(f"{self.at:%A} {self.at.day} {self.at:%B}"),
            *([self._line(s) for s in services] or [note("No services on this day.")]),
        ]

    def _pick(self, day: date):
        if day.month != self.at.month:
            self._go(day, True)
            return
        self.at = day
        self.draw()
        self.page.update()

    def _list(self, days: list[date]) -> list[ft.Control]:
        rows: list[ft.Control] = []
        for day in days:
            services = self._on(day)
            if services:
                rows += [words(f"{day:%A} {day.day} {day:%B}", size=15),
                         *(self._line(s) for s in services)]
        return rows or [note("No services this week.")]

    def _line(self, service: dict) -> ft.Control:
        """A service on a phone, to tap."""
        tag = self._tag(service)
        return ft.Container(
            ft.Row(
                [
                    ft.Container(width=12, height=12, border_radius=6,
                                 bgcolor=DOTS.get(service["name"], OTHER_DOT)),
                    ft.Column(
                        [words(service["name"]), note(f"{service['start']} to {service['end']}"),
                         *([words(*tag, size=14)] if tag else [])],
                        spacing=2, expand=True,
                    ),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20),
                ],
                spacing=12,
            ),
            padding=12, border=ft.Border.all(1, LINE), border_radius=10, ink=True,
            on_click=self.in_background(lambda _e: self.on_open(service)),
        )
