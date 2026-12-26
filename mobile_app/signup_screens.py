"""The admin's screens for people who register themselves.

- Invite by QR code: the church's code, to share, to save or to show on a big screen.
- New sign-ups: who registered with it, for an admin to approve or decline.

`mobile_app.py` creates one `SignupScreens`. The page that the code opens is in
`join_screens.py`.
"""

import io
import re
from datetime import datetime
from urllib.parse import quote, urlsplit

import flet as ft
import flet.canvas as cv
import segno

from church_screens import fact
from directory_screens import card, confirm_button, note, picture, primary_button
from duplicate_screens import STRENGTHS, Choice, about, big, done_box, ids, outlined, why
from member_screens import AMBER, BLUE, INK, LINE, MUTED
from rota_screens import form_view, warning
from service_parts import DARK_BLUE, GREEN, PALE_BLUE, PALE_GREEN

FAMILY = "family"


# The white edge that cameras need, and the colour of the code.
EDGE, DARK = 4, "#14213D"


def qr_code(address: str) -> segno.QRCode:
    return segno.make(address, error="m", micro=False)


def qr_picture(address: str, scale: int) -> bytes:
    """The code as a PNG picture, to save."""
    out = io.BytesIO()
    qr_code(address).save(out, kind="png", scale=scale, border=EDGE, dark=DARK, light="white")
    return out.getvalue()


def qr_drawing(address: str, size: float) -> ft.Control:
    """The code on the screen, at most `size` wide.

    It is drawn as shapes. Browsers show an `ft.Image` only at an https address or at
    localhost, and a phone on the same Wi-Fi opens the app at a plain http one.
    """
    rows = [list(row) for row in qr_code(address).matrix_iter(border=EDGE)]
    # Whole pixels, so that no thin lines show between the squares.
    square = max(1, int(size // len(rows)))
    marks = [
        cv.Path.Rect(x * square, y * square, square, square)
        for y, row in enumerate(rows) for x, is_dark in enumerate(row) if is_dark
    ]
    side = square * len(rows)
    return ft.Semantics(
        image=True, label="QR code to register",
        content=ft.Container(
            cv.Canvas([cv.Path(marks, paint=ft.Paint(color=DARK, anti_alias=False))],
                      width=side, height=side),
            width=side, height=side, bgcolor=ft.Colors.WHITE),
    )


def reach(address: str) -> str:
    """Who can open the address: "everyone", "wifi" for the same Wi-Fi, or "here"."""
    host = urlsplit(address).hostname or ""
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1", ""):
        return "here"
    is_private = re.match(r"(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.", host)
    return "wifi" if is_private or host.endswith(".local") else "everyone"


def asked_on(value: str) -> str:
    """Such as "27/12/2026 at 11:42"."""
    return f"{datetime.fromisoformat(value).astimezone():%d/%m/%Y at %H:%M}"


def tag(label: str, ink: str, background: str) -> ft.Control:
    return ft.Row([ft.Container(
        ft.Text(label, size=13, color=ink, weight=ft.FontWeight.W_500),
        padding=ft.Padding.symmetric(horizontal=10, vertical=3), bgcolor=background,
        border_radius=12,
    )])


def has_similar_name(row: dict) -> bool:
    """Whether someone in the church has a name like theirs, not only the same contact."""
    return any(m["strength"] != FAMILY for m in row["matches"])


class SignupScreens:
    def __init__(self, page: ft.Page, call_api, in_background, show_screen, show_home):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.show_home = show_home
        self.invite_view = form_view()
        self.big_view = ft.Container(visible=False, bgcolor=ft.Colors.WHITE)
        self.list_view = form_view()
        self.step_view = form_view()
        self.views = [self.invite_view, self.big_view, self.list_view, self.step_view]
        self.files, self.clipboard = ft.FilePicker(), ft.Clipboard()
        self.clear()

    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        self.rows: list[dict] = []
        self.big_view.content = None
        for view in (self.invite_view, self.list_view, self.step_view):
            view.controls = []

    # --- Invite by QR code ---
    def show_invite(self, _e=None):
        found = self.call_api("GET", "/admin/join-code")
        if found:
            self._draw_invite(found)

    def _address(self, found: dict) -> str:
        """The web address in the code. By default it is the one this admin has open."""
        base = found["app_url"]
        if not base:
            here = urlsplit(self.page.url or "")
            is_web = self.page.web and here.netloc
            base = f"{'https' if here.scheme in ('https', 'wss') else 'http'}://{here.netloc}" \
                if is_web else "http://127.0.0.1:8550"
        return f"{base}/join/{found['code']}"

    def _draw_invite(self, found: dict, done: str = ""):
        def switch(e):
            saved = self.call_api("PUT", "/admin/join-code", {"is_open": bool(e.control.value)})
            if saved:
                self._draw_invite(saved)
            else:
                e.control.value = found["is_open"]
                self.page.update()

        def replace():
            saved = self.call_api("POST", "/admin/join-code/replace")
            if saved:
                self._draw_invite(saved, "This is your new code. The old one no longer works.")

        toggle = ft.Switch(value=found["is_open"], active_track_color=BLUE,
                           on_change=self.in_background(switch))
        controls: list[ft.Control] = [done_box(done)] if done else []
        controls += [self._code_card(found), ft.Row(
            [
                ft.Column([ft.Text("Accept new sign-ups", size=16, color=INK,
                                   weight=ft.FontWeight.W_500),
                           note("You approve each person")], spacing=2, expand=True),
                toggle,
            ],
        )]
        if found["is_open"]:
            controls += self._ways_to_share(found)
            controls += [ft.Divider(color=LINE), confirm_button(
                self.page, "Make a new code", "Make a new code?",
                "The code and link you have shared stop working at once.",
                self.in_background(replace), yes="Make a new code",
            ), note("Use this if the old code reached the wrong people.")]
        self.invite_view.controls = controls
        self.show_screen(self.invite_view, "Invite by QR code", on_back=self.show_home)

    def _code_card(self, found: dict) -> ft.Control:
        if found["is_open"]:
            address = self._address(found)
            body = [
                qr_drawing(address, 230),
                note("Scan to register as a member"),
                ft.Text(address, size=13, color=MUTED, selectable=True,
                        text_align=ft.TextAlign.CENTER),
            ]
        else:
            body = [ft.Container(ft.Text(
                "The code is off. Turn it on, and people can register themselves.", size=15,
                color=MUTED, text_align=ft.TextAlign.CENTER), padding=40)]
        return ft.Container(
            ft.Column(
                [ft.Text(found["church"], size=18, weight=ft.FontWeight.BOLD, color=INK,
                         text_align=ft.TextAlign.CENTER), *body],
                spacing=8, horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=16, bgcolor=ft.Colors.WHITE, border=ft.Border.all(1, "#B9C5D8"),
            border_radius=12, alignment=ft.Alignment.CENTER,
        )

    def _ways_to_share(self, found: dict) -> list[ft.Control]:
        address = self._address(found)
        words = f"Join {found['church']} on FaithConnect. Open this link to register: {address}"

        async def save(_e):
            await self.files.save_file(
                file_name="register-qr-code.png", src_bytes=qr_picture(address, 30))

        async def copy(_e):
            try:
                await self.clipboard.set(address)
                result = "Link copied"
            except RuntimeError:  # Some browsers allow it only for an https address.
                result = "Your browser did not allow this. Please copy the address under the code."
            self.page.show_dialog(ft.SnackBar(ft.Text(result)))

        warnings = {
            "here": "Phones can't open this code, because the app runs only on this computer. "
                    "To test it, open the app at your PC's Wi-Fi address, such as "
                    "http://192.168.1.10:8550, and come back to this page.",
            "wifi": "Only phones on the same Wi-Fi as this computer can open this code. Put the "
                    "app online before you share it with your church.",
        }
        problem = warnings.get(reach(address))
        return [
            *([warning(problem)] if problem else []),
            *([] if found["confirms_email"] else [note(
                "Email sending is not set up, so people don't have to confirm their address. "
                "Please check each person before you approve them.")]),
            # The button opens the link itself, because browsers block a late pop-up.
            ft.FilledButton("Share on WhatsApp", icon=ft.Icons.SHARE, height=50, bgcolor=BLUE,
                            color=ft.Colors.WHITE, url=f"https://wa.me/?text={quote(words)}"),
            ft.OutlinedButton("Show on the church screen", icon=ft.Icons.TV, height=48,
                              on_click=lambda _e: self._show_big(found)),
            ft.Row([
                ft.OutlinedButton("Save picture", icon=ft.Icons.DOWNLOAD, height=48,
                                  expand=True, on_click=save),
                ft.OutlinedButton("Copy link", icon=ft.Icons.LINK, height=48, expand=True,
                                  on_click=copy),
            ], spacing=12),
        ]

    # --- The church screen ---
    def _show_big(self, found: dict):
        self.big = found
        self._draw_big()
        self.show_screen(self.big_view, bare=True)

    def resized(self):
        if self.big_view.visible:
            self._draw_big()
            self.page.update()

    def _draw_big(self):
        """As large as the window allows: side by side, or one above the other on a phone."""
        width, height = self.page.width or 1280, self.page.height or 720
        is_wide = width > height
        size = min(height * 0.72, width * 0.42) if is_wide else min(width * 0.8, height * 0.45)
        unit = min(width / 1280, height / 720) if is_wide else 0.62

        def step(number: int, words: str) -> ft.Control:
            return ft.Row([
                ft.Container(ft.Text(str(number), size=24 * unit, color=DARK_BLUE,
                                     weight=ft.FontWeight.BOLD),
                             width=48 * unit, height=48 * unit, border_radius=24 * unit,
                             bgcolor=PALE_BLUE, alignment=ft.Alignment.CENTER),
                ft.Text(words, size=28 * unit, color=INK, expand=True),
            ], spacing=18 * unit)

        text = ft.Column(
            [
                ft.Text(self.big["church"], size=30 * unit, color=MUTED),
                ft.Text("Join us on FaithConnect", size=56 * unit, color=INK,
                        weight=ft.FontWeight.BOLD),
                step(1, "Point your phone camera at the code"),
                step(2, "Enter your name and email"),
                step(3, "Your church admin approves you"),
                ft.TextButton("Close", on_click=self.in_background(self.show_invite)),
            ],
            spacing=22 * unit, tight=True, expand=is_wide,
        )
        code = qr_drawing(self._address(self.big), size)
        self.big_view.width, self.big_view.height = width, height
        self.big_view.padding = 40 * unit
        self.big_view.alignment = ft.Alignment.CENTER
        self.big_view.content = ft.Row(
            [code, text], spacing=56 * unit, vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ) if is_wide else ft.Column(
            [code, text], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            scroll=ft.ScrollMode.AUTO)

    # --- New sign-ups ---
    def show_list(self, _e=None, done: str = ""):
        rows = self.call_api("GET", "/admin/sign-ups")
        if rows is None:
            return
        self.rows = rows
        people = f"{len(rows)} people" if len(rows) > 1 else "1 person"
        self.list_view.controls = [
            *([done_box(done)] if done else []),
            note(f"{people} registered with your QR code. Nobody can sign in until you approve "
                 "them." if rows else
                 "Nobody is waiting. People who register with your QR code are shown here."),
            ft.Column([self._line(r) for r in rows], spacing=0),
            outlined("Show the QR code", self.in_background(self.show_invite)),
        ]
        self.show_screen(self.list_view, "New sign-ups", on_back=self.show_home)

    def _line(self, row: dict) -> ft.Control:
        name = f"{row['firstname']} {row['lastname']}"
        if row["is_member"]:
            label = tag("Has a login already", AMBER, "#FBE9CF")
        elif has_similar_name(row):
            label = tag("May be in your church already", AMBER, "#FBE9CF")
        elif row["matches"]:
            label = tag("Same mobile or email as someone", AMBER, "#FBE9CF")
        elif row["has_login"]:
            label = tag("Has a login at another church", DARK_BLUE, PALE_BLUE)
        else:
            label = tag("New person", GREEN, PALE_GREEN)
        return ft.Container(
            ft.Row(
                [
                    picture(name, 42),
                    ft.Column([ft.Text(name, size=16, weight=ft.FontWeight.W_500, color=INK),
                               note(asked_on(row["asked_on"])), label], spacing=4, expand=True),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20),
                ],
                spacing=12,
            ),
            padding=ft.Padding.symmetric(vertical=12), ink=True,
            border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
            on_click=self.in_background(lambda _e: self._show_one(row, [])),
        )

    def _show_one(self, row: dict, different: list[dict]):
        """`different` are the similar people that the admin says are somebody else."""
        name = f"{row['firstname']} {row['lastname']}"
        match = next((m for m in row["matches"] if ids(m) not in different), None)
        confirmed = "Yes" if row["email_confirmed"] else "No"

        def answer(done: str, **decision):
            path = f"/admin/sign-ups/{row['request_id']}/approve"
            saved = self.call_api("POST", path, decision)
            if saved is None:
                return
            if saved["status"] == "match":  # Someone was added in the meantime.
                self._show_one({**row, "matches": saved["matches"]}, different)
                return
            told = " We emailed them." if saved["emailed"] else " Please tell them."
            self.show_list(done=f"{done}{told}")

        def approve_new(apart: list[dict]):
            answer(f"{name} can now sign in.", decision="different", different_from=apart)

        def decline():
            if self.call_api("DELETE", f"/admin/login-requests/{row['request_id']}"):
                self.show_list(done=f"{name} was declined. No login was created.")

        controls: list[ft.Control] = [
            ft.Column([big(name), note(f"Registered on {asked_on(row['asked_on'])} with the QR "
                                       "code")], spacing=2),
            card(fact("Email", row["username"]), fact("Email confirmed", confirmed),
                 fact("Mobile", row["mobile"] or "Not given"), fact("Age", "18 or over")),
        ]
        if not row["email_confirmed"]:
            controls.append(warning(
                "Nobody has checked that this email is theirs. Please ask the person before you "
                "approve them."))
        if row["has_login"] and not row["is_member"]:
            controls.append(note(
                "They already have a FaithConnect login at another church. If you approve them, "
                "it opens your church too, with the password they have now."))
        if row["is_member"]:
            controls.append(self._box("This email already has a login in your church", (
                "Ask them to sign in with it, or to tap Forgot Password. Then you can decline "
                "this sign-up.")))
        elif match:
            controls += self._about_match(row, name, match, answer, different, approve_new)
        else:
            controls.append(primary_button(
                "Approve", self.in_background(lambda _e: approve_new(different))))
        controls += [
            confirm_button(
                self.page, "Decline this sign-up", f"Decline {name}?",
                "What they entered is deleted. They can register again while the code is on.",
                self.in_background(decline), yes="Decline",
            ),
            note("New members get the Member role. You can change it later under People with "
                 "logins."),
        ]
        self.step_view.controls = controls
        self.show_screen(self.step_view, "Approve sign-up",
                         on_back=self.in_background(self.show_list))

    @staticmethod
    def _box(name: str, text: str) -> ft.Control:
        return ft.Container(
            ft.Column([ft.Text(name, size=16, weight=ft.FontWeight.BOLD, color="#5E3300"),
                       ft.Text(text, size=15, color="#5E3300")], spacing=4),
            padding=14, bgcolor="#FBE9CF", border_radius=12,
        )

    def _about_match(self, row: dict, name: str, match: dict, answer, different: list[dict],
                     approve_new) -> list[ft.Control]:
        apart = [*different, ids(match)]
        is_last = all(ids(m) in apart for m in row["matches"])
        choice = Choice(
            "Which name is right?",
            [("new", name, "Entered by them"), ("known", match["name"], "Already here")], "new",
        ) if name.lower() != match["name"].lower() and not match["username"] else None

        def same(_e):
            answer(f"{name} is connected and can now sign in.", decision="same",
                   same_as=match["party_id"],
                   use_new_name=choice is None or choice.side == "new")

        def not_same(_e):
            if is_last:
                approve_new(apart)
            else:
                self._show_one(row, apart)

        return [
            self._box(STRENGTHS[match["strength"]],
                      f"{match['name']} {'was' if match['has_left'] else 'is already'} in your "
                      f"church. {why(match)}. "
                      f"{about(match)}."),
            *([] if match["username"] else [
                *([choice] if choice else []),
                primary_button("Same person, connect and approve", self.in_background(same)),
            ]),
            *([note("If this is the same person, decline this sign-up, and ask them to use the "
                    "login they have.")] if match["username"] else []),
            outlined("Different person, approve as new" if is_last else
                     "Different person, check the next one", self.in_background(not_same)),
        ]
