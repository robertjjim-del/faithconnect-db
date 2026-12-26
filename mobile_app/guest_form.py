"""The form for a guest, who does a job on the rota without being in the church.

`rota_screens.py` opens it from "Choose person", to add a guest or to change one.
"""

import re

import flet as ft

from directory_screens import confirm_button, note, primary_button, text_field


def guest_words(guest: dict) -> str:
    """Such as "Guest, Grace Church, Croydon"."""
    return f"Guest, {guest['comes_from']}" if guest["comes_from"] else "Guest"


class GuestForm:
    """`on_save` gets the details. `on_remove` is only given for a guest who is saved."""

    def __init__(self, page: ft.Page, in_background, guest: dict, save: str, on_save,
                 on_remove=None):
        self.page, self.on_save = page, on_save
        words = ft.TextCapitalization.WORDS
        self.name = text_field("Name", guest.get("name"), max_length=100, capitalization=words)
        self.comes_from = text_field(
            "Where they are from (optional)", guest.get("comes_from"), max_length=100,
            hint_text="Such as Grace Church, Croydon", helper="Members see this",
            capitalization=words,
        )
        self.phone = text_field(
            "Phone (optional)", guest.get("phone"), helper="Only admins see this",
            keyboard_type=ft.KeyboardType.PHONE,
        )
        self.controls = [
            note("A guest does not register. They get no login and no messages, and are not in "
                 "the church directory."),
            self.name, self.comes_from, self.phone,
            primary_button(save, in_background(self._save)),
            *([confirm_button(
                page, "Remove this guest", f"Remove {guest['name']}?",
                "They are taken off every coming rota, and their phone number is deleted. "
                "Rotas from the past keep their name.",
                in_background(on_remove), yes="Remove",
            )] if on_remove else []),
        ]

    def _save(self, _e):
        name, comes_from, phone = (
            (field.value or "").strip() for field in (self.name, self.comes_from, self.phone))
        self.name.error = None if name else "Please enter a name"
        self.phone.error = (
            "Enter a phone number"
            if phone and not re.fullmatch(r"\+?[0-9 ()-]{7,20}", phone) else None
        )
        if self.name.error or self.phone.error:
            self.page.update()
            return
        self.on_save({"name": name, "comes_from": comes_from or None, "phone": phone or None})
