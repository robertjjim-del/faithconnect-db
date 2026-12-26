"""The menu: at the left of every screen on a computer, and a bar at the bottom on a phone.

`mobile_app.py` creates one `Menu`. The phone has room for four screens, and the rest
are on the More screen.
"""

import flet as ft

from member_screens import AMBER, BLUE, INK, LINE, MUTED
from service_parts import DARK_BLUE, PALE_BLUE, SIDE_MENU, panel

DARK, CHOSEN, GOLD = "#1F2D4D", "#34508A", "#F2B544"
# For each screen: its title, which `Menu.at_title` finds it by, and its icon.
ITEMS = {
    "home": ("Home", ft.Icons.HOME_OUTLINED),
    "services": ("Services", ft.Icons.CALENDAR_MONTH_OUTLINED),
    "rota": ("My rota", ft.Icons.EVENT_AVAILABLE_OUTLINED),
    "family_rota": ("Family rota", ft.Icons.GROUPS_OUTLINED),
    "directory": ("Church directory", ft.Icons.IMPORT_CONTACTS),
    "more": ("More", ft.Icons.MENU),
    "members": ("People with logins", ft.Icons.PEOPLE_OUTLINE),
    "register": ("Add a login", ft.Icons.PERSON_ADD_ALT),
    "invite": ("Invite by QR code", ft.Icons.QR_CODE_2),
    "signups": ("New sign-ups", ft.Icons.GROUP_ADD_OUTLINED),
    "requests": ("Family requests", ft.Icons.HOW_TO_REG),
    "checks": ("Safeguarding checks", ft.Icons.VERIFIED_USER_OUTLINED),
    "roles": ("Roles", ft.Icons.STAR_BORDER),
    "duplicates": ("Possible duplicates", ft.Icons.MERGE_TYPE),
    "church": ("Church details", ft.Icons.CHURCH_OUTLINED),
    "family": ("My family", ft.Icons.FAMILY_RESTROOM),
    "listing": ("My directory listing", ft.Icons.LOCK_OUTLINE),
    "change_church": ("Change church", ft.Icons.SWAP_HORIZ),
    "logout": ("Log out", ft.Icons.LOGOUT),
}
BAR = ("home", "services", "rota", "family_rota", "more")
# At the top on a computer. On a phone the bar has no room for the directory.
TOP = ("home", "services", "rota", "family_rota", "directory")
FOR_ADMINS = ("members", "register", "invite", "signups", "requests", "checks", "roles",
              "duplicates", "church")
# `Menu` leaves out "change_church" for someone with one church.
ABOUT_YOU = ("family", "listing", "change_church", "logout")

# Small enough for "Family rota" to stay on one line on a narrow phone.
BAR_THEME = ft.NavigationBarTheme(label_text_style={
    ft.ControlState.SELECTED: ft.TextStyle(size=11, letter_spacing=0, color=INK),
    ft.ControlState.DEFAULT: ft.TextStyle(size=11, letter_spacing=0, color=MUTED),
})


def badge(count: int, background=AMBER, ink=ft.Colors.WHITE) -> ft.Control:
    """How many things wait."""
    return ft.Container(
        ft.Text(str(count), size=13, color=ink, weight=ft.FontWeight.BOLD),
        height=24, padding=ft.Padding.symmetric(horizontal=8), bgcolor=background,
        border_radius=12, alignment=ft.Alignment.CENTER,
    )


class Menu:
    """`open_screen` has a handler for each of `ITEMS`."""

    def __init__(self, open_screen: dict):
        self.open_screen = open_screen
        self.side = ft.Container(width=SIDE_MENU, bgcolor=DARK, visible=False)
        self.bar = ft.NavigationBar(
            bgcolor=ft.Colors.WHITE, indicator_color=PALE_BLUE, height=72,
            on_change=self._tapped,
        )
        self.more_view = ft.Column(
            spacing=16, horizontal_alignment=ft.CrossAxisAlignment.STRETCH, visible=False)
        self.clear()

    def clear(self):
        self.at, self.is_admin, self.church = "home", False, ""
        self.has_churches = False
        # How many things wait on a screen.
        self.counts: dict[str, int] = {}

    @staticmethod
    def at_title(title: str) -> str | None:
        """The item that opens the screen with this title."""
        return next((key for key, (name, _icon) in ITEMS.items() if name == title), None)

    def _tapped(self, _e):
        key = BAR[self.bar.selected_index]
        # The bar shows where the user is, and that changes only once the screen is open.
        self.bar.selected_index = self._bar_index()
        self.open_screen[key](None)

    def _bar_index(self) -> int:
        return BAR.index(self.at if self.at in BAR else "more")

    def draw(self):
        self.side.content = self._side()
        elsewhere = sum(n for key, n in self.counts.items() if key not in BAR)

        def destination(key: str) -> ft.NavigationBarDestination:
            name, icon = ITEMS[key]
            count = elsewhere if key == "more" else self.counts.get(key)
            return ft.NavigationBarDestination(
                icon=ft.Icon(icon, color=DARK_BLUE if key == BAR[self._bar_index()] else MUTED,
                             badge=ft.Badge(label=str(count), bgcolor=AMBER,
                                            text_color=ft.Colors.WHITE) if count else None),
                label=name,
            )

        self.bar.destinations = [destination(key) for key in BAR]
        self.bar.selected_index = self._bar_index()

    def _groups(self) -> list[tuple[str, tuple]]:
        return [*([("Looking after the church", FOR_ADMINS)] if self.is_admin else []),
                ("About you", tuple(key for key in ABOUT_YOU
                                    if self.has_churches or key != "change_church"))]

    def _item(self, key: str, row: ft.Control, **options) -> ft.Control:
        """`row` as a button, with words for people who use a screen reader."""
        count, open_it = self.counts.get(key), self.open_screen[key]
        return ft.Semantics(
            button=True, selected=key == self.at, exclude_semantics=True, on_tap=open_it,
            label=ITEMS[key][0] + (f", {count} waiting" if count else ""),
            content=ft.Container(row, ink=True, on_click=open_it, **options),
        )

    def _side(self) -> ft.Control:
        def item(key: str) -> ft.Control:
            name, icon = ITEMS[key]
            on, count = key == self.at, self.counts.get(key)
            return self._item(key, ft.Row(
                [
                    ft.Icon(icon, size=21, color=ft.Colors.WHITE),
                    ft.Text(name, size=15, color=ft.Colors.WHITE, expand=True,
                            weight=ft.FontWeight.W_600 if on else ft.FontWeight.W_400),
                    *([badge(count, GOLD, DARK)] if count else []),
                ],
                spacing=12,
            ), height=44, padding=ft.Padding.symmetric(horizontal=12), border_radius=8,
                bgcolor=CHOSEN if on else None)

        def small(text: str) -> ft.Control:
            return ft.Container(ft.Text(text, size=13, color="#B9C6DF"),
                                padding=ft.Padding.only(left=12, top=16, bottom=4))

        return ft.Column(
            [
                ft.Container(ft.Row(
                    [
                        ft.Container(ft.Icon(ft.Icons.CHURCH, size=22, color=DARK), width=38,
                                     height=38, bgcolor=GOLD, border_radius=8,
                                     alignment=ft.Alignment.CENTER),
                        ft.Column(
                            [
                                ft.Text("FaithConnect", size=17, color=ft.Colors.WHITE,
                                        weight=ft.FontWeight.W_600),
                                *([ft.Text(self.church, size=13, color="#D5DDED", max_lines=2,
                                           overflow=ft.TextOverflow.ELLIPSIS)]
                                  if self.church else []),
                            ],
                            spacing=1, expand=True,
                        ),
                    ],
                    spacing=12,
                ), padding=ft.Padding.only(left=8, right=8, top=20, bottom=16)),
                *(item(key) for key in TOP),
                *(control for name, keys in self._groups()
                  for control in (small(name), *(item(key) for key in keys))),
                ft.Container(height=16),
            ],
            spacing=2, scroll=ft.ScrollMode.AUTO, expand=True,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )

    def draw_more(self):
        """The rest of the menu, on a phone."""
        def item(key: str) -> ft.Control:
            name, icon = ITEMS[key]
            count = self.counts.get(key)
            return self._item(key, ft.Row(
                [
                    ft.Icon(icon, size=24, color=BLUE),
                    ft.Text(name, size=16, color=INK, expand=True, weight=ft.FontWeight.W_500),
                    *([badge(count)] if count else []),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, size=20, color=MUTED),
                ],
                spacing=14,
            ), height=54, border=ft.Border.only(top=ft.BorderSide(1, LINE)))

        self.more_view.controls = [
            panel(ft.Text(name, size=15, color=MUTED, weight=ft.FontWeight.W_600),
                  ft.Column([item(key) for key in keys], spacing=0,
                            horizontal_alignment=ft.CrossAxisAlignment.STRETCH))
            for name, keys in [("Your church", ("directory",)), *self._groups()]
        ]
