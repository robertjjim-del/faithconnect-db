"""A month calendar and a time picker, both used by tapping.

`rota_screens.py` uses them in the forms for services. They know nothing about
the backend: each tells its caller what was chosen.
"""

from calendar import monthrange
from datetime import date

import flet as ft

from directory_screens import heading, note, primary_button
from member_screens import BLUE, INK, LINE, MUTED
from services_page import DARK_BLUE, PALE_BLUE

DOT = "#E9A93A"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
DAY_MINUTES = 24 * 60
# The backend refuses a longer service that ends the next day.
LONGEST_NIGHT = 12 * 60


def minutes_of(value: str) -> int:
    return int(value[:2]) * 60 + int(value[3:])


def time_of(minutes: int) -> str:
    return f"{minutes // 60 % 24:02}:{minutes % 60:02}"


def length_of(times: dict) -> int:
    """How many minutes a service lasts. An end before the start is on the next day."""
    return (minutes_of(times["end"]) - minutes_of(times["start"])) % DAY_MINUTES


def length_in_words(times: dict) -> str:
    """Such as "1 hour 15 minutes, ends the next day"."""
    hours, minutes = divmod(length_of(times), 60)
    words = []
    if hours:
        words.append(f"{hours} {'hour' if hours == 1 else 'hours'}")
    if minutes:
        words.append(f"{minutes} minutes")
    return " ".join(words) + (", ends the next day" if times["end"] < times["start"] else "")


def problem_with(times: dict) -> str | None:
    if times["start"] == times["end"]:
        return "The end must be later than the start."
    if times["end"] < times["start"] and length_of(times) > LONGEST_NIGHT:
        return "The end is before the start. Please check both times."
    return None


def tap_box(content: ft.Control, label: str, on_click, *, selected: bool = False,
            height: int = 44, bgcolor: str = ft.Colors.WHITE, edge: str = LINE,
            **options) -> ft.Control:
    """A box to tap, which screen readers announce as a button with this label."""
    return ft.Semantics(
        label=label, button=True, selected=selected, exclude_semantics=True,
        on_tap=on_click, expand=True,
        content=ft.Container(
            content, height=height, bgcolor=bgcolor, border=ft.Border.all(1, edge),
            border_radius=8, alignment=ft.Alignment.CENTER, ink=on_click is not None,
            on_click=on_click, **options,
        ),
    )


class MonthCalendar(ft.Container):
    """One month of dates to tap, from today on.

    `look` gets a date and says how to show it: "chosen", "follows" or None.
    `has_service` gets a date and says whether to mark it with a dot.
    """

    def __init__(self, on_pick, look, has_service):
        today = date.today()
        self.on_pick, self.look, self.has_service = on_pick, look, has_service
        self.month = (today.year, today.month)
        self.chosen_word = "Chosen"
        super().__init__(
            padding=12, bgcolor=ft.Colors.WHITE, border=ft.Border.all(1, LINE), border_radius=12
        )
        self.draw()

    def _move(self, months: int):
        count = self.month[0] * 12 + self.month[1] - 1 + months
        self.month = (count // 12, count % 12 + 1)
        self.draw()
        self.update()

    def draw(self):
        year, month = self.month
        today = date.today()

        def arrow(icon, tooltip: str, months: int, disabled: bool = False) -> ft.Control:
            return ft.IconButton(
                icon, tooltip=tooltip, icon_color=INK, disabled=disabled,
                on_click=lambda _e: self._move(months),
            )

        blanks, length = monthrange(year, month)
        cells: list[ft.Control] = [ft.Container(expand=True) for _ in range(blanks)]
        cells += [self._day(date(year, month, n)) for n in range(1, length + 1)]
        cells += [ft.Container(expand=True) for _ in range(-len(cells) % 7)]
        self.content = ft.Column(
            [
                ft.Row([
                    arrow(ft.Icons.CHEVRON_LEFT, "Previous month", -1,
                          disabled=(year, month) <= (today.year, today.month)),
                    ft.Text(f"{MONTHS[month - 1]} {year}", size=17, weight=ft.FontWeight.BOLD,
                            color=INK, expand=True, text_align=ft.TextAlign.CENTER),
                    arrow(ft.Icons.CHEVRON_RIGHT, "Next month", 1),
                ]),
                ft.Row(
                    [ft.Text(d, size=12, color=MUTED, weight=ft.FontWeight.W_600, expand=True,
                             text_align=ft.TextAlign.CENTER) for d in "MTWTFSS"],
                    spacing=5,
                ),
                *(ft.Row(cells[n:n + 7], spacing=5) for n in range(0, len(cells), 7)),
                ft.Row(
                    [
                        ft.Container(width=11, height=11, border_radius=3, bgcolor=BLUE),
                        note(self.chosen_word),
                        ft.Container(width=8),
                        ft.Container(width=7, height=7, border_radius=4, bgcolor=DOT),
                        note("Already has a service"),
                    ],
                    spacing=6,
                ),
            ],
            spacing=5,
        )

    def _day(self, day: date) -> ft.Control:
        past = day < date.today()
        look = None if past else self.look(day)
        dot = not past and self.has_service(day)
        background, ink, edge = {
            "chosen": (BLUE, ft.Colors.WHITE, BLUE),
            "follows": (PALE_BLUE, DARK_BLUE, "#A9C5E6"),
        }.get(look, (ft.Colors.WHITE, "#9AA3B5" if past else INK, LINE))
        return tap_box(
            ft.Column(
                [
                    ft.Text(str(day.day), size=15, color=ink,
                            weight=ft.FontWeight.BOLD if look else ft.FontWeight.W_500),
                    ft.Container(width=5, height=5, border_radius=3, bgcolor=DOT if dot else None),
                ],
                spacing=1, alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            f"{day:%A} {day.day} {day:%B %Y}" + (", already has a service" if dot else ""),
            None if past else lambda _e: self.on_pick(day),
            selected=look == "chosen", bgcolor=background, edge=edge,
        )


class TimeSheet:
    """A sheet from the bottom of the screen to choose when a service starts and ends."""

    def __init__(self, page: ft.Page, title: str, times: dict, on_done, on_use_for_all=None):
        self.page, self.title, self.times = page, title, dict(times)
        self.on_done, self.on_use_for_all = on_done, on_use_for_all
        self.editing = "start"
        self.body = ft.Column(
            spacing=12, tight=True, scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        self._draw()
        page.show_dialog(ft.BottomSheet(
            # Without a height the sheet covers the whole screen. On a small phone it scrolls.
            ft.Container(self.body, padding=20,
                         height=min(660 if on_use_for_all else 600, (page.height or 700) - 40)),
            bgcolor=ft.Colors.WHITE, scrollable=True, use_safe_area=True,
        ))

    def _edit(self, which: str):
        self.editing = which
        self._draw()
        self.page.update()

    def _set(self, minutes: int):
        if self.editing == "start":
            # The end moves along, so the service stays as long as it was.
            length = length_of(self.times)
            self.times = {"start": time_of(minutes), "end": time_of(minutes + length)}
        else:
            self.times["end"] = time_of(minutes)
        self._draw()
        self.page.update()

    def _finish(self, then):
        if problem_with(self.times) is None:
            self.page.pop_dialog()
            then(self.times)

    def _draw(self):
        now = minutes_of(self.times[self.editing])
        problem = problem_with(self.times)

        def side(label: str, which: str) -> ft.Control:
            on = which == self.editing
            return tap_box(
                ft.Column(
                    [note(label), ft.Text(self.times[which], size=26, color=INK,
                                          weight=ft.FontWeight.BOLD)],
                    spacing=0, alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                f"{label} {self.times[which]}", lambda _e: self._edit(which), selected=on,
                height=68, bgcolor="#EAF1FA" if on else ft.Colors.WHITE,
                edge=BLUE if on else LINE, padding=ft.Padding.symmetric(horizontal=14),
            )

        def choice(value: int, unit: str, on: bool, minutes: int) -> ft.Control:
            return tap_box(
                ft.Text(f"{value:02}", size=15, color=ft.Colors.WHITE if on else INK,
                        weight=ft.FontWeight.W_500),
                f"{value} {unit}", lambda _e: self._set(minutes), selected=on, height=40,
                bgcolor=BLUE if on else ft.Colors.WHITE, edge=BLUE if on else LINE,
            )

        def grid(boxes: list[ft.Control]) -> ft.Control:
            return ft.Column(
                [ft.Row(boxes[n:n + 6], spacing=5) for n in range(0, len(boxes), 6)], spacing=5
            )

        hour, minute = divmod(now, 60)
        self.body.controls = [
            ft.Column(
                [
                    ft.Text(self.title, size=20, weight=ft.FontWeight.BOLD, color=INK),
                    ft.Text(problem or f"Lasts {length_in_words(self.times)}", size=14,
                            color=ft.Colors.RED_700 if problem else MUTED),
                ],
                spacing=2,
            ),
            ft.Row([side("Starts", "start"), side("Ends", "end")], spacing=10),
            heading("Hour"),
            grid([choice(h, "hours", h == hour, h * 60 + minute) for h in range(24)]),
            heading("Minutes"),
            grid([choice(m, "minutes", m == minute, hour * 60 + m) for m in range(0, 60, 5)]),
            *([ft.OutlinedButton(
                "Use these times for every date", height=46, disabled=problem is not None,
                on_click=lambda _e: self._finish(self.on_use_for_all),
            )] if self.on_use_for_all else []),
            primary_button("Done", lambda _e: self._finish(self.on_done)),
        ]
