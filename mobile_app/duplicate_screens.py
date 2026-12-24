"""The admin's screens that keep one record for each person.

- Register member: before a login is created, the app shows who may be the same
  person, and the admin decides.
- Possible duplicates: people who may be entered twice. The admin compares them,
  and merges them or keeps them apart.
- Person: someone's record, with "Invite to app" if they have no login.

`mobile_app.py` creates one `DuplicateScreens`. The backend finds the matches and
does the merging; these screens never decide that two people are the same.
"""

import re
from datetime import datetime

import flet as ft

from church_screens import fact
from directory_screens import card, heading, note, picture, primary_button, text_field
from member_screens import AMBER, BLUE, INK, LINE, MUTED, format_date
from rota_screens import form_view, long_date, warning

STRENGTHS = {
    "very_likely": "Very likely the same person",
    "probable": "Probably the same person",
    "possible": "Possible match, please check",
    "family": "May be family",
}
FIELDS = {"name": "Name", "mobile": "Mobile", "email": "Email", "address": "Home address"}
OTHER = {"a": "b", "b": "a"}


def duplicates_summary(count: int) -> str:
    return f"{count} to check" if count else "Nobody is entered twice"


def why(pair: dict) -> str:
    """Such as "Same name, same mobile"."""
    return ", ".join(pair["reasons"])


def about(person: dict) -> str:
    """Such as "Husband of Rini Sample, no app login"."""
    place = (
        f"{person['relationship'].capitalize()} of {person['family_of']}"
        if person["family_of"] else "No family listed"
    )
    login = f"signs in with {person['username']}" if person["username"] else "no app login"
    waiting = ", waiting for approval" if person["is_waiting"] else ""
    return f"{place}, {login}{waiting}"


def merge_time(value: str) -> str:
    """Such as "05/01/2027 at 19:40"."""
    return f"{datetime.fromisoformat(value).astimezone():%d/%m/%Y at %H:%M}"


def ids(person: dict) -> dict:
    """How the choice of a person is sent to the backend."""
    return {key: person[key] for key in ("party_id", "user_id")}


def pair_title(pair: dict) -> str:
    names = [pair[side]["name"] for side in ("a", "b")]
    return names[0] if names[0].lower() == names[1].lower() else ", ".join(names)


def comparable(label: str, value: str | None) -> str:
    """A detail without the spaces, capitals and country code that make no difference."""
    value = "".join((value or "").lower().split())
    return re.sub(r"^(\+44|0044|44)?0?", "", re.sub(r"[()-]", "", value)) \
        if label == "Mobile" else value


def first_choice(sides: dict, field: str) -> str:
    """The side whose detail is chosen at first: the person's own, unless it is empty."""
    own = "a" if sides["a"]["username"] or not sides["b"]["username"] else "b"
    return own if sides[own][field] else OTHER[own]


def big(value: str) -> ft.Text:
    return ft.Text(value, size=20, weight=ft.FontWeight.BOLD, color=INK)


def done_box(value: str) -> ft.Control:
    return ft.Container(
        content=ft.Row(
            [
                ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE, size=20, color="#1B5E20"),
                ft.Text(value, size=15, color="#1B5E20", expand=True),
            ],
            spacing=10,
        ),
        padding=14, border_radius=10, bgcolor="#E4F3E5",
    )


def outlined(label: str, on_click) -> ft.Control:
    return ft.OutlinedButton(label, height=48, on_click=on_click)


class Choice(ft.Container):
    """One detail with a value from each record, to tap the right one."""

    def __init__(self, label: str, options: list[tuple[str, str, str]], value: str):
        """`options` are the side, its value and which record it comes from."""
        self.group = ft.RadioGroup(
            value=value,
            content=ft.Column(
                [
                    ft.Radio(
                        value=side, active_color=BLUE, label=f"{text}\n{source}",
                        label_style=ft.TextStyle(size=15, color=INK),
                    )
                    for side, text, source in options
                ],
                spacing=10,
            ),
        )
        super().__init__(content=card(heading(label), self.group))

    @property
    def side(self) -> str:
        return self.group.value


class DuplicateScreens:
    def __init__(self, page: ft.Page, call_api, in_background, show_screen, show_home):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.show_home = show_home
        # The screen that a finished step goes back to.
        self.on_back = show_home

        self.first = text_field("First name", expand=True)
        self.last = text_field("Last name", expand=True)
        self.email = text_field(
            "Email, used to sign in", keyboard_type=ft.KeyboardType.EMAIL)
        self.mobile = text_field("Mobile (optional)", keyboard_type=ft.KeyboardType.PHONE)
        self.password = self._password_field()
        self.password_note = note("")
        self.register_view = form_view()
        self.register_view.controls = [
            note(
                "We check if this person is already in your church before creating a login."
            ),
            ft.Row([self.first, self.last], spacing=10),
            self.email,
            self.mobile,
            self.password,
            primary_button("Continue", in_background(self._register)),
            self.password_note,
        ]
        self.list_view = form_view()
        # The possible match, the comparison, and a person's record.
        self.step_view = form_view()
        self.views = [self.register_view, self.list_view, self.step_view]

    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        self._empty_form()
        self.list_view.controls, self.step_view.controls = [], []

    def _password_field(self) -> ft.TextField:
        return text_field(
            "Temporary password", password=True, can_reveal_password=True,
            helper="At least 8 characters",
        )

    def _empty_form(self):
        for field in (self.first, self.last, self.email, self.mobile, self.password):
            field.value, field.error = "", None

    def _step(self, title: str, controls: list[ft.Control], on_back):
        self.step_view.controls = controls
        self.show_screen(self.step_view, title, on_back=on_back)

    # --- Register member ---
    def show_register(self, on_back, waiting: dict | None = None):
        """Open the form, or go on with a login that was waiting for a decision."""
        options = self.call_api("GET", "/register/options")
        if options is None:
            return
        self._empty_form()
        self.on_back = on_back
        if waiting:
            self.first.value, self.last.value = waiting["firstname"], waiting["lastname"]
            self.email.value, self.mobile.value = waiting["username"], waiting["mobile"] or ""
        # Where the app can send email, new members choose their own password.
        self.password.visible = not options["can_send_email"]
        self.password_note.value = (
            "They get an email with a link to choose their own password."
            if options["can_send_email"] else
            "The app can't send emails yet, so please share this password with the member. They "
            "sign in with their email and this password."
        )
        self._show_form()

    def _show_form(self, _e=None):
        self.show_screen(self.register_view, "Register member", on_back=self.on_back)

    def _read_form(self) -> dict | None:
        first, last, email, mobile = (
            (field.value or "").strip()
            for field in (self.first, self.last, self.email, self.mobile)
        )
        password = (self.password.value or "") if self.password.visible else None
        self.first.error = None if first else "Enter a name"
        self.last.error = None if last else "Enter a name"
        self.email.error = (
            None if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) else "Enter an email address"
        )
        self.mobile.error = (
            "Enter a phone number"
            if mobile and not re.fullmatch(r"\+?[0-9 ()-]{7,20}", mobile) else None
        )
        self.password.error = (
            "Must be at least 8 characters" if password is not None and len(password) < 8 else None
        )
        if any(field.error for field in
               (self.first, self.last, self.email, self.mobile, self.password)):
            return None
        return {"firstname": first, "lastname": last, "username": email, "mobile": mobile or None,
                "password": password}

    def _register(self, _e=None):
        new = self._read_form()
        if new is None:
            self.page.update()
            return
        self._send_registration(new)

    def _send_registration(self, new: dict, **decision):
        answer = self.call_api("POST", "/register", {**new, **decision})
        if answer is None:
            return
        if answer["status"] == "match":
            self._ask_match(new, answer["matches"], [])
        elif answer["status"] == "waiting":
            self._empty_form()
            self.show_list(message="Saved for later. No login was created.")
        else:
            self._empty_form()
            what = "Login connected." if decision.get("decision") == "same" else "Login created."
            self._show_created(answer["party_id"], what, answer["emailed"], new["username"])

    def _show_created(self, party_id: int | None, what: str, emailed: bool, username: str):
        message = f"{what} " + (
            f"We emailed {username} a link to choose a password." if emailed else
            "Please share the temporary password safely with the member."
        )
        if party_id is None:
            self._step("Register member", [done_box(message)], self.on_back)
        else:
            self.show_person(party_id, self.on_back, message)

    def _ask_match(self, new: dict, matches: list[dict], different: list[dict]):
        """Ask about one person at a time, the likeliest first."""
        match, *others = matches
        typed = f"{new['firstname']} {new['lastname']}"
        rows = [("Name", typed, match["name"]), ("Mobile", new["mobile"], match["mobile"]),
                ("Email", new["username"], match["email"])]
        name = Choice(
            "Which name is right?",
            [("new", typed, "Entered now"), ("known", match["name"], "Already here")], "new",
        ) if typed.lower() != match["name"].lower() and not match["username"] else None

        def same(_e):
            if match["username"]:
                self._already_has_login(match)
                return
            self._send_registration(
                new, decision="same", same_as=match["party_id"],
                use_new_name=name is None or name.side == "new",
            )

        def not_same(_e):
            apart = [*different, ids(match)]
            if others:
                self._ask_match(new, others, apart)
            else:
                self._send_registration(new, decision="different", different_from=apart)

        count = f"{len(matches)} people to check. " if others else ""
        self._step("Possible match", [
            ft.Column([
                ft.Text("Is this the same person?", size=22, weight=ft.FontWeight.BOLD, color=INK),
                ft.Text(f"{STRENGTHS[match['strength']]}: {why(match).lower()}", size=15,
                        color=AMBER, weight=ft.FontWeight.W_500),
            ], spacing=6),
            self._table(rows, "Already here"),
            note(f"{count}{match['name']}: {about(match)}."),
            *([name] if name else []),
            note(
                "Families can share a mobile or email, so please check with the person if you are "
                "not sure."
            ),
            primary_button("Yes, same person", self.in_background(same)),
            outlined("No, different person", self.in_background(not_same)),
            ft.TextButton(
                "Not sure, decide later",
                on_click=self.in_background(
                    lambda _e: self._send_registration(new, decision="later")),
            ),
            note(
                "If you decide later, no login is created yet. You will find this under Possible "
                "duplicates."
            ),
        ], self._show_form)

    def _table(self, rows: list[tuple[str, str | None, str | None]], known: str) -> ft.Control:
        """The new login beside someone who is here already."""
        def cell(value: str, **style) -> ft.Control:
            return ft.Text(value, size=15, expand=True, **style)

        lines: list[ft.Control] = [ft.Row([
            cell("New login", weight=ft.FontWeight.W_500, color=INK),
            cell(known, weight=ft.FontWeight.W_500, color=INK),
        ], spacing=12)]
        for label, new, old in rows:
            is_same = bool(new and old) and comparable(label, new) == comparable(label, old)
            lines.append(ft.Column([
                ft.Row([
                    ft.Text(label, size=13, color=MUTED, expand=True),
                    ft.Text("Same" if is_same else "", size=13, color="#1B5E20",
                            weight=ft.FontWeight.W_500),
                ]),
                ft.Row(
                    [cell(new or "Not given", color=INK if new else MUTED),
                     cell(old or "Not given", color=INK if old else MUTED)],
                    spacing=12, vertical_alignment=ft.CrossAxisAlignment.START,
                ),
            ], spacing=3))
        return card(*lines)

    def _already_has_login(self, match: dict):
        self._step("Possible match", [
            big(f"{match['name']} already has a login"),
            note(
                f"They sign in with {match['username']}, so no new login was created. If they "
                "can't sign in, check in Members that their account is active, and ask them to "
                "tap Forgot Password."
            ),
            primary_button("Done", self.in_background(self.on_back)),
        ], self._show_form)

    # --- Possible duplicates ---
    def show_list(self, _e=None, message: str = ""):
        found = self.call_api("GET", "/admin/duplicates")
        if found is None:
            return
        controls: list[ft.Control] = [done_box(message)] if message else []
        rows = [self._waiting_row(login) for login in found["logins"]]
        rows += [
            self._pair_row(
                pair_title(pair),
                [f"{'2 records, ' if pair_title(pair) == pair['a']['name'] else ''}{why(pair)}"
                 .capitalize(), STRENGTHS[pair["strength"]]],
                pair,
            )
            for pair in found["pairs"]
        ]
        if rows:
            controls += [
                note("These people may be entered twice. Tap one to compare."),
                heading("To check"), ft.Column(rows, spacing=0),
            ]
        else:
            controls.append(ft.Text("Nobody to check.", size=16, color=INK))
        if found["decided"]:
            controls += [heading("Decided"), ft.Column([
                self._pair_row(
                    ", ".join(pair[side]["name"] for side in ("a", "b")),
                    [f"Different people, {format_date(pair['decided_on'], '')}"], pair,
                )
                for pair in found["decided"]
            ], spacing=0)]
        controls.append(note("Only admins can see this page."))
        self.list_view.controls = controls
        self.show_screen(self.list_view, "Possible duplicates", on_back=self.show_home)

    def _line(self, title: str, lines: list[str], on_click) -> ft.Control:
        words = [ft.Text(title, size=16, weight=ft.FontWeight.W_500, color=INK), note(lines[0])]
        words += [ft.Text(line, size=14, color=AMBER) for line in lines[1:]]
        return ft.Container(
            content=ft.Row(
                [
                    picture(title.split(",")[0], 42),
                    ft.Column(words, spacing=2, expand=True),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20),
                ],
                spacing=12,
            ),
            padding=ft.Padding.symmetric(vertical=11),
            border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
            ink=True,
            on_click=self.in_background(on_click),
        )

    def _pair_row(self, title: str, lines: list[str], pair: dict) -> ft.Control:
        return self._line(title, lines, lambda _e: self.show_compare(pair, self.show_list))

    def _waiting_row(self, login: dict) -> ft.Control:
        return self._line(
            f"{login['firstname']} {login['lastname']}",
            [f"New login for {login['username']}", "Waiting for your decision"],
            lambda _e: self._show_waiting(login),
        )

    def _show_waiting(self, login: dict):
        """A login that the admin wanted to decide about later."""
        def remove(_e):
            if self.call_api("DELETE", f"/admin/login-requests/{login['request_id']}"):
                self.show_list(message="Removed. No login was created.")

        self._step("Possible duplicates", [
            big(f"{login['firstname']} {login['lastname']}"),
            note("You wanted to decide later whether this person is in your church already. No "
                 "login has been created."),
            card(fact("Signs in with", login["username"]),
                 fact("Mobile", login["mobile"]),
                 fact("Asked on", format_date(login["asked_on"], ""))),
            primary_button(
                "Decide now",
                self.in_background(lambda _e: self.show_register(self.show_list, login)),
            ),
            ft.TextButton("Don't create this login", on_click=self.in_background(remove)),
        ], self.show_list)

    # --- Merge ---
    def show_compare(self, pair: dict, on_back):
        body = {side: ids(pair[side]) for side in ("a", "b")}
        found = self.call_api("POST", "/admin/duplicates/compare", body)
        if found is None:
            return
        sides = {side: found[side] for side in ("a", "b")}
        choices, same = self._choices(sides)

        def different(_e):
            if self.call_api("POST", "/admin/duplicates/different", body):
                if on_back == self.show_list:
                    self.show_list(message="Saved. The app won't ask about these two again.")
                else:
                    on_back()

        def go_on(_e):
            picked = {field: choice.side for field, choice in choices.items()}
            self._show_confirm(
                {**body, "version": found["version"], **picked}, sides, on_back,
                back_to_compare=lambda _e: self._step("Merge duplicates", controls, on_back),
            )

        controls = [
            ft.Column([
                big(f"{pair_title(pair)}, 2 records"),
                note(
                    "Tap the right details." if choices else "Both records have the same details."
                ),
            ], spacing=6),
            *([card(*same)] if same else []),
            *choices.values(),
            primary_button("Continue", self.in_background(go_on)),
        ]
        if "decided_on" not in pair:
            controls.append(outlined("They are different people", self.in_background(different)))
        else:
            controls.append(note(
                f"On {format_date(pair['decided_on'], '')} these were marked as different people."
            ))
        self._step("Merge duplicates", controls, on_back)

    def _choices(self, sides: dict) -> tuple[dict[str, Choice], list[ft.Control]]:
        """What to choose, and the details that are the same in both records."""
        def source(side: str) -> str:
            person = sides[side]
            if person["username"] and sides[OTHER[side]]["username"]:
                return f"Login {person['username']}"
            if person["username"]:
                return "App login"
            return person["family"][0] if person["family"] else "No app login"

        choices, same = {}, []
        for field, label in FIELDS.items():
            values = {side: sides[side][field] for side in ("a", "b")}
            if values["a"] == values["b"]:
                if values["a"]:
                    same.append(fact(label, values["a"]))
                continue
            choices[field] = Choice(
                label, [(side, values[side] or "None", source(side)) for side in ("a", "b")],
                first_choice(sides, field),
            )
        if sides["a"]["username"] and sides["b"]["username"]:
            choices["login"] = Choice(
                "Both have an app login. Which one stays?",
                [
                    (side, sides[side]["username"],
                     "Can sign in now" if sides[side]["login_is_active"] else "Inactive")
                    for side in ("a", "b")
                ],
                "a" if sides["a"]["login_is_active"] else "b",
            )
        return choices, same

    def _show_confirm(self, body: dict, sides: dict, on_back, back_to_compare):
        name = sides[body.get("name", "a")]["name"]
        logins = [side for side in ("a", "b") if sides[side]["username"]]
        kept = body.get("login") or next(iter(logins), None)

        def both(key: str) -> list[str]:
            return list(dict.fromkeys([*sides["a"][key], *sides["b"][key]]))

        def count(key: str, one: str, many: str) -> str:
            total = sides["a"][key] + sides["b"][key]
            return f"{total} {one if total == 1 else many}" if total else "None"

        rows = [
            fact("Login kept", sides[kept]["username"] if kept else "No app login"),
            fact("Family", ", ".join(both("family")) or "None"),
            fact("Roles", ", ".join(both("roles")) or "None"),
            fact("Checks", count("checks", "safeguarding check", "safeguarding checks")),
            fact("Rota", count("rota", "date", "dates")),
        ]
        rows += [
            fact(FIELDS[field], sides[body.get(field, "a")][field] or "None")
            for field in ("mobile", "email", "address")
        ]
        notes = ["The second record is then removed. Their own directory choices are kept."]
        if len(logins) == 2:
            notes.append(f"{sides[OTHER[kept]]['username']} can no longer sign in.")
        if any(sides[side]["is_waiting"] for side in ("a", "b")):
            notes.append("This also approves the request to add them to the family.")

        def merge(_e):
            record = self.call_api("POST", "/admin/duplicates/merge", body)
            if record is not None:
                self.on_back = on_back
                self._draw_person(record, "2 records merged into one.")

        self._step("Merge duplicates", [
            big(f"Merge into one {name}?"),
            card(*rows),
            note(" ".join(notes)),
            warning(
                "You can't undo a merge in the app, so please be sure they are the same person."
            ),
            primary_button("Merge records", self.in_background(merge)),
            ft.TextButton("Cancel", on_click=back_to_compare),
        ], back_to_compare)

    # --- One person's record ---
    def show_person(self, party_id: int, on_back, message: str = ""):
        self._show_record(f"/admin/people/{party_id}", on_back, message)

    def show_member(self, user_id: str, on_back):
        self._show_record(f"/admin/members/{user_id}/record", on_back)

    def _show_record(self, path: str, on_back, message: str = ""):
        record = self.call_api("GET", path)
        if record is not None:
            self.on_back = on_back
            self._draw_person(record, message)

    def _draw_person(self, record: dict, message: str = ""):
        listed = "Yes" if record["is_listed"] else "No"
        if record["needs_confirming"]:
            listed += ", waiting for them to confirm"
        controls = [done_box(message)] if message else []
        controls += [
            ft.Row([
                picture(record["name"], 56),
                ft.Column([
                    big(record["name"]),
                    note("Has an app login" if record["username"] else "No app login"),
                ], spacing=2, expand=True),
            ], spacing=14),
            card(
                *([fact("Signs in with", record["username"])] if record["username"] else []),
                fact("Family", ", ".join(record["family"]) or "None"),
                fact("Serving as", ", ".join(record["roles"]) or "None"),
                *([fact("Next on the rota", long_date(record["next_rota"]))]
                  if record["next_rota"] else []),
                fact("In the directory", listed),
            ),
        ]
        if not record["username"] and not record["is_waiting"]:
            controls += self._invitation(record)
        if record["merges"]:
            controls += [heading("History"), *(
                card(
                    ft.Text(f"Merged by {merge['merged_by'] or 'an admin'}", size=15,
                            weight=ft.FontWeight.W_500, color=INK),
                    note(
                        f"{merge_time(merge['merged_on'])}. The other record was {merge['name']}."
                    ),
                )
                for merge in record["merges"]
            )]
        self._step("Person", controls, self.on_back)

    def _invitation(self, record: dict) -> list[ft.Control]:
        options = self.call_api("GET", "/register/options")
        if options is None:
            return []
        first_name = record["name"].split()[0]
        email = text_field(f"{first_name}’s email", record["email"],
                           keyboard_type=ft.KeyboardType.EMAIL)
        password = self._password_field()
        password.visible = not options["can_send_email"]

        def invite(_e):
            address = (email.value or "").strip()
            email.error = (
                None if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address)
                else "Enter an email address"
            )
            password.error = (
                "Must be at least 8 characters"
                if password.visible and len(password.value or "") < 8 else None
            )
            if email.error or password.error:
                self.page.update()
                return
            body = {"email": address, "password": password.value if password.visible else None}
            saved = self.call_api("POST", f"/admin/people/{record['party_id']}/invite", body)
            if saved is not None:
                self._draw_person(saved, (
                    f"Invited. We emailed {saved['username']} a link to choose a password."
                    if saved["emailed"] else
                    "Login created. Please share the temporary password safely with them."
                ))

        return [
            ft.Text("Invite to app", size=18, weight=ft.FontWeight.BOLD, color=INK),
            note(
                f"We email {first_name} a link to choose a password. The login is connected to "
                "this record."
                if options["can_send_email"] else
                "The app can't send emails yet, so choose a temporary password and share it with "
                f"{first_name}. The login is connected to this record."
            ),
            email, password,
            primary_button(
                "Send invite" if options["can_send_email"] else "Create login",
                self.in_background(invite),
            ),
        ]
