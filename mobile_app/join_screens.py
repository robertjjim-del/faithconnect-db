"""The page that a church's QR code opens, where people register themselves.

`mobile_app.py` creates one `JoinScreens`, and opens it when the web address is
`/join/<code>`. An admin approves everyone afterwards (see `signup_screens.py`).
"""

import re
from urllib.parse import unquote, urlsplit

import flet as ft

from directory_screens import card, note, primary_button, text_field
from member_screens import BLUE, INK, NAVY
from service_parts import GREEN, PALE_GREEN

JOIN_PATH = "/join/"
# Typing mistakes in the ending of an email address, and what was meant.
MEANT = {
    "gmial.com": "gmail.com", "gmai.com": "gmail.com", "gmal.com": "gmail.com",
    "gamil.com": "gmail.com", "gnail.com": "gmail.com", "gmaill.com": "gmail.com",
    "gmail.co": "gmail.com", "gmail.con": "gmail.com", "gmail.cm": "gmail.com",
    "gmail.co.uk": "gmail.com", "googlemail.co.uk": "googlemail.com",
    "hotmial.com": "hotmail.com", "hotmai.com": "hotmail.com", "hotmal.com": "hotmail.com",
    "hotmail.con": "hotmail.com", "hotmial.co.uk": "hotmail.co.uk",
    "yaho.com": "yahoo.com", "yahooo.com": "yahoo.com", "yahoo.con": "yahoo.com",
    "yaho.co.uk": "yahoo.co.uk", "outlok.com": "outlook.com", "outloo.com": "outlook.com",
    "outlook.con": "outlook.com", "iclod.com": "icloud.com", "icloud.con": "icloud.com",
}
BAD_EMAIL = "Please enter a valid email address"


def code_from_route(route: str | None) -> str | None:
    """The code when the app was opened with a QR code or its link."""
    path = unquote(urlsplit(route or "").path)
    return path.removeprefix(JOIN_PATH).strip("/") or None if path.startswith(JOIN_PATH) else None


def meant_email(email: str) -> str | None:
    """The address that was probably meant, such as gmail.com for gmial.com."""
    name, _, ending = email.strip().lower().rpartition("@")
    return f"{name}@{MEANT[ending]}" if name and ending in MEANT else None


def is_email(email: str) -> bool:
    return bool(re.fullmatch(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)*\.[^@\s.\d]{2,}", email.strip()))


class JoinScreens:
    """`on_sign_in` opens the sign-in page, with an email address if there is one."""

    def __init__(self, page: ft.Page, call_api, in_background, show_screen, on_sign_in):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.on_sign_in = on_sign_in
        self.code = self.church = self.ticket = ""
        self.view = ft.Column(
            spacing=0, visible=False, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        self.views = [self.view]

        phone, address = ft.KeyboardType.PHONE, ft.KeyboardType.EMAIL
        self.first = text_field("First name", expand=True, max_length=100, counter="")
        self.last = text_field("Last name", expand=True, max_length=100, counter="")
        self.email = text_field("Email, used to sign in", keyboard_type=address,
                                on_blur=self._left_email, on_change=self._typing_email)
        self.fix = ft.TextButton(visible=False, on_click=self._use_meant)
        self.mobile = text_field("Mobile (optional)", keyboard_type=phone)
        self.password = text_field("Password", password=True, can_reveal_password=True,
                                   helper="At least 8 characters")
        self.adult = ft.Checkbox("I am 18 or over", active_color=BLUE)
        self.number = text_field(
            "Code", keyboard_type=ft.KeyboardType.NUMBER, max_length=6, counter="",
            text_size=26, text_align=ft.TextAlign.CENTER,
            on_submit=in_background(self._confirm),
        )

    def _page(self, *controls: ft.Control):
        """The church's name over a column that is not too wide on a computer."""
        self.view.controls = [
            ft.Container(ft.Row([
                ft.Icon(ft.Icons.CHURCH_OUTLINED, size=34, color=ft.Colors.WHITE),
                ft.Column([
                    ft.Text("Join on FaithConnect", size=14, color=ft.Colors.WHITE),
                    ft.Text(self.church, size=19, color=ft.Colors.WHITE,
                            weight=ft.FontWeight.W_500),
                ], spacing=0, expand=True),
            ], spacing=14), bgcolor=NAVY, padding=ft.Padding.symmetric(horizontal=24, vertical=14)),
            # On a screen narrower than 480 the outer container makes it as wide as the screen.
            # Do not use `page.width` here: a phone can report a wrong size for a moment.
            ft.Container(ft.Container(
                ft.Column(list(controls), spacing=16,
                          horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                padding=24, width=480,
            ), alignment=ft.Alignment.TOP_CENTER),
        ]
        self.show_screen(self.view, bare=True)

    @staticmethod
    def _title(value: str) -> ft.Control:
        return ft.Text(value, size=24, weight=ft.FontWeight.BOLD, color=INK)

    @staticmethod
    def _words(value: str) -> ft.Control:
        return ft.Text(value, size=16, color=INK)

    def _sign_in_row(self, words: str) -> ft.Control:
        return ft.Row([ft.Text(words, size=15, color=INK), ft.TextButton(
            "Sign in", on_click=lambda _e: self.on_sign_in())], spacing=0, wrap=True)

    # --- The form ---
    def open(self, code: str):
        self.code = code
        found = self.call_api("GET", f"/join/{code}")
        if found is None:
            self.church = "FaithConnect"
            self._page(
                self._title("We can't open this code"),
                self._words("It may be old or turned off. Please ask your church for a new one, "
                            "or check your connection and try again."),
                primary_button("Try again", self.in_background(lambda _e: self.open(code))),
                self._sign_in_row("Already have a login?"),
            )
            return
        self.church = found["church"]
        self.show_form()

    def show_form(self, _e=None):
        self._page(
            self._title("Create your login"),
            ft.Row([self.first, self.last], spacing=12,
                   vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Column([self.email, self.fix], spacing=2,
                      horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
            self.mobile, self.password, self.adult,
            primary_button("Continue", self.in_background(self._send)),
            note("Children don't register here. A parent adds them under My family."),
            self._sign_in_row("Already have a login?"),
        )

    def _check_email(self) -> bool:
        email = (self.email.value or "").strip()
        better = meant_email(email)
        self.email.error = None if is_email(email) and not better else BAD_EMAIL
        self.fix.visible = better is not None
        self.fix.content = f"Use {better}"
        return self.email.error is None

    def _left_email(self, _e):
        if (self.email.value or "").strip():
            self._check_email()
            self.page.update()

    def _typing_email(self, _e):
        """Take the complaint away as soon as the address is right."""
        if self.email.error and self._check_email():
            self.page.update()

    def _use_meant(self, _e):
        self.email.value = meant_email(self.email.value or "") or self.email.value
        self._check_email()
        self.page.update()

    def _read(self) -> dict | None:
        first, last, email, mobile = (
            (f.value or "").strip() for f in (self.first, self.last, self.email, self.mobile))
        password = self.password.value or ""
        self.first.error = None if first else "Enter your name"
        self.last.error = None if last else "Enter your name"
        self.mobile.error = (
            "Enter a phone number"
            if mobile and not re.fullmatch(r"\+?[0-9 ()-]{7,20}", mobile) else None)
        self.password.error = None if len(password) >= 8 else "Must be at least 8 characters"
        self.adult.error = not self.adult.value
        email_ok = self._check_email()
        if not email_ok or not self.adult.value or any(
                f.error for f in (self.first, self.last, self.mobile, self.password)):
            return None
        return {"firstname": first, "lastname": last, "email": email, "mobile": mobile or None,
                "password": password, "is_adult": True}

    def _send(self, _e=None):
        new = self._read()
        if new is None:
            self.page.update()
            return
        answer = self.call_api("POST", f"/join/{self.code}", new)
        if answer is None:
            return
        if answer["status"] == "check_email":
            self.ticket = answer["ticket"]
            self.number.value, self.number.error = "", None
            self._show_number()
        else:
            self._show_done(answer["email_confirmed"])

    # --- The code in the email ---
    def _show_number(self):
        self._page(
            ft.Row([ft.Icon(ft.Icons.MAIL_OUTLINE, size=46, color=BLUE)]),
            self._title("Check your email"),
            self._words(f"We sent an email to {self.email.value.strip()}. Enter the 6-digit code "
                        "in it to show that the address is yours."),
            self.number,
            primary_button("Confirm email", self.in_background(self._confirm)),
            ft.Row([ft.TextButton("Send a new code", on_click=self.in_background(self._send)),
                    ft.TextButton("Change email", on_click=self.show_form)],
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            note("The code works for 15 minutes. Look in your spam folder if you can't see it."),
        )

    def _confirm(self, _e=None):
        number = (self.number.value or "").strip()
        self.number.error = None if re.fullmatch(r"\d{6}", number) else "Enter the 6 digits"
        if self.number.error:
            self.page.update()
            return
        answer = self.call_api("POST", f"/join/{self.code}/confirm",
                               {"ticket": self.ticket, "number": number})
        if answer:
            self._show_done(True, answer["has_login"])

    # --- Afterwards ---
    def _show_done(self, email_confirmed: bool, has_login: bool = False):
        """`has_login` is known only once the email is confirmed."""
        first, email = self.first.value.strip(), self.email.value.strip()
        self.password.value = self.ticket = ""
        self._page(
            ft.Row([ft.Container(ft.Icon(ft.Icons.CHECK, size=32, color=GREEN), width=56,
                                 height=56, border_radius=28, bgcolor=PALE_GREEN,
                                 alignment=ft.Alignment.CENTER)]),
            self._title(f"Thank you, {first}"),
            self._words("Your church admin will check your registration. " + (
                "We will email you when you can sign in." if email_confirmed else
                "They will tell you when you can sign in.")),
            card(
                ft.Text("What happens next", size=16, weight=ft.FontWeight.W_500, color=INK),
                self._words("1. Your church admin approves you."),
                self._words(f"2. You sign in with {email} and the password " + (
                    "of the FaithConnect login you already have." if has_login else
                    "you chose.")),
                self._words("3. You check your details and choose what other members can see."),
            ),
            *([] if email_confirmed else [note(
                "If you used this email in FaithConnect before, at any church, use the password "
                "you have already.")]),
            note("Until then, you can't see anything about other members."),
            self._sign_in_row("Already approved?"),
        )
