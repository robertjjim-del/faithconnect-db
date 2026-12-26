"""The Country field of an address. A tap opens a sheet with a search box and the countries."""

import unicodedata

import flet as ft

from member_screens import INK, LINE, MUTED


def plain(name: str) -> str:
    """Lower case without accents, such as "curacao"."""
    letters = unicodedata.normalize("NFKD", name.casefold())
    return "".join(c for c in letters if not unicodedata.combining(c))


def find_countries(countries: list[dict], search: str) -> list[dict]:
    """Countries that start with what was typed, then those with a later word that does."""
    wanted = plain(search.strip())
    first = [c for c in countries if plain(c["name"]).startswith(wanted)]
    return first + [c for c in countries if c not in first and f" {wanted}" in plain(c["name"])]


class CountryField(ft.TextField):
    """`code` is the chosen country, such as "UK". `on_change` is called after another is chosen."""

    def __init__(self, page: ft.Page, countries: list[dict], code: str, on_change):
        self.code, self.countries = code, countries
        self._page, self._changed = page, on_change
        super().__init__(
            label="Country", value=self._chosen()["name"], read_only=True,
            suffix_icon=ft.Icons.ARROW_DROP_DOWN, border_color="#8D9BB3", border_radius=8,
            on_click=self._open,
        )

    def _chosen(self) -> dict:
        return next((c for c in self.countries if c["code"] == self.code),
                    {"name": self.code, "has_postcodes": True})

    @property
    def has_postcodes(self) -> bool:
        return self._chosen()["has_postcodes"]

    def _open(self, _e):
        page = self._page
        rows = ft.ListView(expand=True)
        search = ft.TextField(
            hint_text="Search countries", prefix_icon=ft.Icons.SEARCH, border_radius=8,
            border_color="#8D9BB3", autofocus=True,
        )

        def pick(country: dict):
            page.pop_dialog()
            self.code, self.value = country["code"], country["name"]
            self._changed()
            page.update()

        def draw():
            found = find_countries(self.countries, search.value or "")
            rows.controls = [
                ft.Container(
                    ft.Text(c["name"], size=16, color=INK), ink=True,
                    padding=ft.Padding.symmetric(horizontal=6, vertical=13),
                    border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
                    on_click=lambda _e, c=c: pick(c),
                )
                for c in found
            ] or [ft.Text("No country with this name", size=15, color=MUTED)]

        def typed(_e):
            draw()
            page.update()

        search.on_change = typed
        draw()
        page.show_dialog(ft.BottomSheet(
            ft.Container(
                ft.Column(
                    [
                        ft.Row([
                            ft.Text("Country", size=20, weight=ft.FontWeight.BOLD, color=INK,
                                    expand=True),
                            ft.IconButton(ft.Icons.CLOSE, tooltip="Close", icon_color=INK,
                                          on_click=lambda _e: page.pop_dialog()),
                        ]),
                        search, rows,
                    ],
                    spacing=10, horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                ),
                padding=ft.Padding.only(left=16, right=16, top=12, bottom=8),
                height=min(640, (page.height or 700) - 40),
            ),
            bgcolor=ft.Colors.WHITE, scrollable=True, use_safe_area=True,
        ))
