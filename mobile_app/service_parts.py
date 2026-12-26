"""The colours and small pieces shared by the screens about services and rotas."""

from datetime import date

import flet as ft

from directory_screens import note
from member_screens import AMBER, BLUE, INK, LINE, MUTED

PALE_BLUE = "#DCE8F8"
DARK_BLUE = "#0B4A9C"
GROUND = "#F5F4F0"
# From this width on, the menu is at the left, and forms are not as wide as the page.
WIDE = 900
SIDE_MENU = 248
# From this width beside the menu on, a page has seven days side by side and two columns.
ROOMY = 820
# Of a page with that much room, under its heading.
PAGE_PADDING = ft.Padding.only(left=28, right=28, top=8, bottom=28)
GREEN, PALE_GREEN = "#1B5A3C", "#E0F1E8"
# The background and text of a service in the week.
COLORS = {
    "Sunday Worship": ("#2B4478", ft.Colors.WHITE),
    "Bible Study": ("#FCEFD6", "#6B3F00"),
    "Youth Service": ("#E0F1E8", "#1B5A3C"),
}
OTHER_COLORS = ("#E6EDF8", "#1F3B73")


def room(page: ft.Page) -> float:
    """The width of a screen, without the menu."""
    width = page.width or 0
    return width - SIDE_MENU if width >= WIDE else width


def is_roomy(page: ft.Page) -> bool:
    """A window without room for the menu is a phone or a small tablet."""
    return (page.width or 0) >= WIDE and room(page) >= ROOMY


def date_tile(value: str, special: bool = False, month: bool = False) -> ft.Control:
    """`month` adds the name of the month, for a list that can have several."""
    day = date.fromisoformat(value)
    ink = ft.Colors.WHITE if special else DARK_BLUE
    return ft.Container(
        content=ft.Column(
            [
                ft.Text(f"{day:%a}", size=12, color=ink),
                ft.Text(str(day.day), size=17, weight=ft.FontWeight.BOLD, color=ink),
                *([ft.Text(f"{day:%b}", size=12, color=ink)] if month else []),
            ],
            spacing=0,
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        width=48, height=64 if month else 48, border_radius=6, bgcolor=BLUE if special else PALE_BLUE,
    )


def long_date(value: str) -> str:
    """Such as "Sunday 3 January 2027"."""
    day = date.fromisoformat(value)
    return f"{day:%A} {day.day} {day:%B %Y}"


def panel(*controls: ft.Control, **options) -> ft.Control:
    return ft.Container(
        ft.Column(list(controls), spacing=10, tight=True,
                  horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
        padding=16, bgcolor=ft.Colors.WHITE, border=ft.Border.all(1, LINE), border_radius=12,
        **options,
    )


def title(value: str) -> ft.Text:
    return ft.Text(value, size=17, weight=ft.FontWeight.BOLD, color=INK)


def words(text: str, color: str = INK, size: int = 16) -> ft.Text:
    return ft.Text(text, size=size, color=color, weight=ft.FontWeight.W_500)


def warning(value: str) -> ft.Control:
    return ft.Row(
        [
            ft.Icon(ft.Icons.WARNING_AMBER, size=18, color=AMBER),
            ft.Text(value, size=14, color=AMBER, expand=True),
        ],
        spacing=8,
    )


def message(value: str) -> ft.Control:
    """What someone wrote to the church admins."""
    return ft.Container(
        ft.Text(f"“{value}”", size=14, color=INK),
        padding=ft.Padding.symmetric(horizontal=12, vertical=9), bgcolor="#F1F4F9",
        border_radius=8,
    )


def buttons(*controls: ft.Control) -> ft.Control:
    return ft.Row(list(controls), wrap=True, spacing=8, run_spacing=8)


def main_button(label: str, on_click, about: str = "") -> ft.Control:
    """`about` says which job it is for, to people who use a screen reader."""
    return ft.FilledButton(
        label, height=44, bgcolor=BLUE, color=ft.Colors.WHITE, tooltip=about or None,
        on_click=on_click,
    )


def line_button(label: str, on_click, about: str = "") -> ft.Control:
    return ft.OutlinedButton(label, height=44, tooltip=about or None, on_click=on_click)


def job_row(when: dict, job: str, *controls: ft.Control, special: bool = False,
            on_click=None) -> ft.Control:
    """A job on one date. `when` has its date, service and start time."""
    return ft.Container(
        ft.Row(
            [
                date_tile(when["date"], special),
                ft.Column([words(job), note(f"{when['service']}, {when['start']}"), *controls],
                          spacing=4, expand=True),
                *([ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20)] if on_click else []),
            ],
            spacing=14,
            vertical_alignment=ft.CrossAxisAlignment.CENTER if on_click
            else ft.CrossAxisAlignment.START,
        ),
        padding=ft.Padding.symmetric(vertical=10),
        border=ft.Border.only(bottom=ft.BorderSide(1, LINE)), ink=on_click is not None,
        on_click=on_click,
    )


class NoteForm:
    """A box to write to the church admins, with a button to send it.

    `on_send` gets the note, which can be empty only if `is_needed` is false.
    """

    def __init__(self, page: ft.Page, label: str, hint: str, send: str, is_needed: bool,
                 on_send, on_cancel, in_background):
        self.page, self.is_needed, self.on_send = page, is_needed, on_send
        self.field = ft.TextField(
            label=label, multiline=True, min_lines=3, max_lines=6, max_length=300,
            border_color="#8D9BB3", border_radius=8, helper=hint,
        )
        self.controls = [
            self.field,
            buttons(main_button(send, in_background(self._send)),
                    ft.TextButton("Cancel", height=44, on_click=in_background(on_cancel))),
        ]

    def _send(self, _e):
        value = (self.field.value or "").strip()
        self.field.error = "Please write a few words" if self.is_needed and not value else None
        if self.field.error:
            self.page.update()
            return
        self.on_send(value or None)
