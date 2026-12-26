"""What every calendar by week or by month shares: its dates, and the buttons to move.

`ServiceCalendar` shows the services of the church and `RotaCalendar` the jobs of a
member. Both draw their own days.
"""

from calendar import monthrange
from datetime import date, timedelta

import flet as ft

from member_screens import BLUE, INK, MUTED
from service_parts import DARK_BLUE, GROUND, WIDE, panel

DAY = timedelta(days=1)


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


class CalendarView:
    """A panel in `control`. A subclass has `refresh`, which loads and draws the dates."""

    def __init__(self, page: ft.Page, in_background):
        self.page, self.in_background = page, in_background
        self.control = panel()
        self.clear()

    def clear(self):
        self.by_month, self.at = True, date.today()
        self.control.content.controls = []

    @property
    def is_wide(self) -> bool:
        return (self.page.width or 0) >= WIDE

    def refresh(self) -> bool:
        """Load the dates again and draw them. False if that failed."""
        raise NotImplementedError

    def days(self) -> list[date]:
        first, last = shown_dates(self.at, self.by_month)
        return [first + n * DAY for n in range((last - first).days + 1)]

    def go(self, at: date, by_month: bool):
        before = self.at, self.by_month
        self.at, self.by_month = at, by_month
        if not self.refresh():
            self.at, self.by_month = before
        self.page.update()

    def header(self) -> ft.Control:
        unit = "month" if self.by_month else "week"

        def arrow(icon, label: str, step: int) -> ft.Control:
            return ft.IconButton(
                icon, tooltip=label, icon_color=INK,
                on_click=self.in_background(
                    lambda _e: self.go(moved(self.at, self.by_month, step), self.by_month)),
            )

        def tab(label: str, by_month: bool) -> ft.Control:
            on = by_month == self.by_month
            choose = self.in_background(lambda _e: self.go(self.at, by_month))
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
            "Today", on_click=self.in_background(lambda _e: self.go(date.today(), self.by_month))
        )
        if self.is_wide:
            return ft.Row([back, on, name, today, tabs], spacing=8)
        return ft.Column([tabs, ft.Row([back, name, on], spacing=0)], spacing=6)

    def letters(self, days: list[date]) -> ft.Control:
        """The names of the days above a month on a phone."""
        return ft.Row(
            [ft.Text(f"{day:%a}", size=12, color=MUTED, expand=True,
                     text_align=ft.TextAlign.CENTER) for day in days[:7]],
            spacing=3,
        )

    def grid(self, days: list[date], blocks, needed) -> ft.Control:
        """Seven days side by side, for a wide screen.

        `blocks` gets a day and returns what is on it, and `needed` how tall that is.
        """
        rows: list[ft.Control] = [ft.Row(
            [ft.Container(ft.Text(f"{day:%A}", size=13, color=MUTED, weight=ft.FontWeight.W_600),
                          expand=True, padding=ft.Padding.only(left=8)) for day in days[:7]],
            spacing=6,
        )]
        for n in range(0, len(days), 7):
            week = days[n:n + 7]
            # All days of a week are as tall as the fullest one.
            height = max(104 if self.by_month else 180, 44 + max(map(needed, week)))
            rows.append(ft.Row([self._cell(day, height, blocks(day)) for day in week], spacing=6))
        return ft.Column(rows, spacing=6)

    def _cell(self, day: date, height: int, blocks: list[ft.Control]) -> ft.Control:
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
                    *blocks,
                ],
                spacing=6,
            ),
            expand=True, height=height, padding=6, border_radius=8,
            bgcolor="#FBFAF8" if is_other else GROUND,
        )
