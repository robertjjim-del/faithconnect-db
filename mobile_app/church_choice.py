"""The screen where someone who belongs to several churches chooses which one to open.

It opens after signing in, and from **Change church** in the menu. `mobile_app.py`
creates one `ChurchChoice`.
"""

import flet as ft

from directory_screens import note, person_row
from member_screens import INK
from service_parts import panel


class ChurchChoice:
    """`on_chosen` gets the new session, which is like the response of POST /login."""

    def __init__(self, page: ft.Page, call_api, in_background, show_screen, on_chosen):
        self.page, self.call_api, self.in_background = page, call_api, in_background
        self.show_screen, self.on_chosen = show_screen, on_chosen
        self.view = ft.Column(
            spacing=16, horizontal_alignment=ft.CrossAxisAlignment.STRETCH, visible=False)
        self.clear()

    def clear(self):
        self.churches: list[dict] = []
        # The church that is open now, by id. None right after signing in.
        self.now: str | None = None
        self.view.controls = []

    @property
    def is_needed(self) -> bool:
        return len(self.churches) > 1

    def show(self, on_back=None):
        """Without `on_back` there is no menu, because no church is open yet."""
        def row(church: dict) -> ft.Control:
            is_open = on_back is not None and church["tenant_id"] == self.now
            return person_row(
                church["tenant_name"], "Open now" if is_open else "Tap to open",
                on_back if is_open else self.in_background(
                    lambda _e: self._choose(church["tenant_id"])))

        self.view.controls = [
            *([] if on_back else [ft.Text("Which church?", size=20, color=INK,
                                          weight=ft.FontWeight.W_600)]),
            note("Your login opens more than one church. You can change to another one in the "
                 "menu at any time."),
            panel(*(row(church) for church in self.churches)),
        ]
        self.show_screen(self.view, "Change church" if on_back else None, on_back=on_back)

    def _choose(self, tenant_id: str):
        session = self.call_api("POST", "/switch-church", {"tenant_id": tenant_id})
        if session:
            self.on_chosen(session)
