"""The home screen: what matters to the person today, with the buttons to deal with it.

`mobile_app.py` creates one `HomeScreen`, shows its `view` and calls `load`. What it
opens is in `open_screen`, by the names in `menu.py`. Members see their next job, what they
have to answer and the services to come. Admins see what waits for them first.
"""

from datetime import date, timedelta

import flet as ft

from directory_screens import SHARING, note, sharing_question, sharing_reason
from duplicate_screens import duplicates_summary
from member_screens import AMBER, BLUE, INK, LINE, MUTED, NAVY
from menu import ITEMS, badge
from my_rota import key_of, name_of, next_job, state_of
from service_parts import (
    COLORS, DARK_BLUE, GREEN, GROUND, OTHER_COLORS, PALE_BLUE, PALE_GREEN, NoteForm, buttons,
    date_tile, is_roomy, job_row, line_button, long_date, main_button, panel, title, words,
)
from services_page import answer_row

DAY = timedelta(days=1)
# How far the home screen looks ahead, and how much of each thing it lists.
AHEAD = 13 * DAY
SERVICES, JOBS, WAITING = 5, 4, 3
EDGE = "#D9A45B"


def service_lines(service: dict, turns: list[dict], today: str) -> list[tuple[str, str]]:
    """What the member and their family do at a service, and the colour of each line."""
    lines = []
    for turn in turns:
        if (turn["service_id"], turn["date"]) != (service["service_id"], service["date"]):
            continue
        state = state_of(turn, today)
        name = name_of(turn) if turn["relative"] else f"You: {turn['job']}"
        if state in ("on", "ask", "parent"):
            lines.append((name if state == "on" else f"{name}, waiting for an answer",
                          DARK_BLUE if state == "on" else AMBER))
        elif state == "offer":
            lines.append((f"You offered: {turn['job']}. Waiting for your church admin", DARK_BLUE))
    return lines


def request_words(request: dict) -> str:
    kind = {"add": "add", "change": "change", "remove": "remove"}[request["kind"]]
    return f"Asked to {kind} {request['name']}"


class HomeScreen:
    """`rota` and `my_rota` are the screens that change rotas, for admins and for members.

    `on_request` opens a family request and `on_find` looks for a name in the directory.
    """

    def __init__(self, page: ft.Page, call_api, in_background, open_screen: dict, rota, my_rota,
                 on_request, on_find, show_home):
        self.page, self.call_api, self.in_background = page, call_api, in_background
        self.open_screen, self.rota, self.my_rota = open_screen, rota, my_rota
        self.on_request, self.on_find, self.show_home = on_request, on_find, show_home
        self.view = ft.ListView(expand=True, padding=16, spacing=16, visible=False)
        self.clear()

    def clear(self):
        self.first_name, self.is_admin = "", False
        # None until it is loaded, so that nobody reads "no jobs" too early.
        self.turns: list[dict] | None = None
        self.services: list[dict] = []
        self.open_jobs: list[dict] = []
        # The relatives who wait for a yes or no about sharing jobs.
        self.asking: list[dict] = []
        self.admin: dict = {}
        self.done = ""
        # The `key_of` the job that is being declined, and its box to write in.
        self.declining: tuple | None = None
        self.form: NoteForm | None = None
        self.was_roomy = False
        self.view.controls = []

    # --- Data ---
    def load(self, done: str = "") -> bool:
        """`done` says what was just done. False if something could not be loaded."""
        self.declining = self.form = None
        self.done = done
        today = date.today()
        turns = self.call_api("GET", "/my-rota")
        services = turns is not None and self.call_api(
            "GET", f"/services/calendar?first={today}&last={today + AHEAD}")
        if not isinstance(services, list):
            return False
        extra = self.call_api("GET", "/admin/home" if self.is_admin else "/services/open-jobs")
        sharing = extra is not None and self.call_api("GET", "/directory/sharing")
        if not isinstance(sharing, list):
            return False
        self.asking = [p for p in sharing if p["is_asked"]]
        self.turns, self.services = turns, services
        self.admin, self.open_jobs = (extra, []) if self.is_admin else ({}, extra)
        self.draw()
        return True

    def counts(self) -> dict[str, int]:
        """The numbers in the menu."""
        found = {"family_rota": len(self._to_answer()), "family": len(self.asking)}
        if self.admin:
            found |= {"services": len(self.admin["answers"]),
                      "requests": len(self.admin["requests"]),
                      "checks": len(self.admin["checks"]),
                      "duplicates": self.admin["duplicates"],
                      "signups": self.admin["signups"]}
        return found

    def resized(self):
        if self.view.visible and self.was_roomy != is_roomy(self.page):
            self.draw()
            self.page.update()

    def _coming(self, state: str) -> list[dict]:
        today = date.today().isoformat()
        return [t for t in self.turns or [] if state_of(t, today) == state]

    def _own_jobs(self) -> list[dict]:
        """The member's own coming jobs. Those of their family are in Family rota."""
        return [t for t in self._coming("on") if not t["relative"]]

    def _to_answer(self) -> list[dict]:
        return self._coming("ask")

    # --- What the person taps ---
    def _answer(self, turn: dict, is_accepted: bool, text: str | None, done: str):
        path = f"/my-rota/{turn['job_id']}/{turn['party_id']}/{turn['date']}"
        if self.call_api("PUT", path, {"is_accepted": is_accepted, "note": text}) is not None:
            self.show_home(done=done)

    def _ask_why(self, turn: dict):
        def cancel(_e=None):
            self.declining = self.form = None
            self.draw()
            self.page.update()

        self.done, self.declining = "", key_of(turn)
        self.form = NoteForm(
            self.page, f"Why can’t {turn['relative'] or 'you'} do it?",
            "Only church admins see this.", "Tell my church admin", True,
            lambda text: self._answer(turn, False, text, "Your church admin has been told."),
            cancel, self.in_background,
        )
        self.draw()
        self.page.update()

    def _open(self, key: str, label: str) -> ft.Control:
        return ft.Row([ft.TextButton(label, height=44, on_click=self.open_screen[key])])

    def _do(self, action, *options):
        return self.in_background(lambda _e: action(*options))

    # --- Drawing ---
    def draw(self):
        roomy = self.was_roomy = is_roomy(self.page)
        today = date.today()
        self.view.padding = 28 if roomy else 16
        controls: list[ft.Control] = [ft.Column(
            [
                ft.Text(f"Hello, {self.first_name}" if self.first_name else "Hello",
                        size=30 if roomy else 26, color=INK, weight=ft.FontWeight.BOLD),
                ft.Text(f"{today:%A} {today.day} {today:%B}", size=15, color=MUTED),
            ],
            spacing=2,
        )]
        if self.done:
            controls.append(ft.Container(ft.Text(self.done, size=15, color=GREEN), padding=12,
                                         bgcolor=PALE_GREEN, border_radius=8))
        if self.turns is not None:
            controls += self._admin(roomy) if self.is_admin else self._member(roomy)
        self.view.controls = controls

    @staticmethod
    def _columns(left: list[ft.Control], right: list[ft.Control]) -> ft.Control:
        def column(controls: list[ft.Control], share: int) -> ft.Control:
            return ft.Column(controls, spacing=16, expand=share,
                             horizontal_alignment=ft.CrossAxisAlignment.STRETCH)

        return ft.Row([column(left, 3), column(right, 2)], spacing=20,
                      vertical_alignment=ft.CrossAxisAlignment.START)

    def _member(self, roomy: bool) -> list[ft.Control]:
        if roomy:
            return [self._columns([*self._next(), self._services()],
                                  [*self._children(), *self._sharing(), *self._later(), self._find()])]
        return [*self._next(), *self._children(), *self._sharing(), self._services(),
                self._tiles("family", "listing")]

    def _admin(self, roomy: bool) -> list[ft.Control]:
        mine = self._next() if self._own_jobs() else []
        if roomy:
            return [self._week(), self._columns(
                [self._needs()], [*self._children(), *self._sharing(), self._to_fill(), *mine])]
        return [self._needs(), *self._children(), *self._sharing(), self._to_fill(), *mine,
                self._tiles("members", "register", "invite")]

    # --- For everyone ---
    def _next(self) -> list[ft.Control]:
        """The next job, and the box to say why not under it."""
        turn = next(iter(self._own_jobs()), None)
        if turn is None:
            return [ft.Container(
                ft.Column(
                    [
                        ft.Text("You have no jobs coming up", size=20, color=ft.Colors.WHITE,
                                weight=ft.FontWeight.W_600),
                        ft.Text("Would you like to help? The services below show where someone "
                                "is needed." if self.open_jobs else
                                "When you are on a rota, your next job is shown here.",
                                size=15, color=ft.Colors.WHITE),
                    ],
                    spacing=6,
                ),
                padding=18, bgcolor=NAVY, border_radius=12,
            )]
        about = f"{name_of(turn)}, {turn['service']}"
        row = [
            *([ft.FilledButton(
                "I can’t do this", height=44, bgcolor=ft.Colors.WHITE,
                color=DARK_BLUE, tooltip=about, on_click=self._do(self._ask_why, turn),
            )] if turn["can_answer"] and self.declining != key_of(turn) else []),
            ft.OutlinedButton(
                "See my rota", height=44, on_click=self.open_screen["rota"],
                style=ft.ButtonStyle(color=ft.Colors.WHITE,
                                     side=ft.BorderSide(1, ft.Colors.WHITE)),
            ),
        ]
        return [
            next_job(turn, *([note_on_dark(f"With {', '.join(turn['with'])}")]
                             if turn["with"] else []), buttons(*row)),
            *([panel(*self.form.controls)] if self.declining == key_of(turn) else []),
        ]

    def _children(self) -> list[ft.Control]:
        """The jobs of their children that a parent has not answered."""
        turns = self._to_answer()
        if not turns:
            return []

        def row(turn: dict) -> ft.Control:
            on = f"{name_of(turn)} on {long_date(turn['date'])[:-5]}"
            about = f"{name_of(turn)}, {turn['service']}"
            controls = self.form.controls if key_of(turn) == self.declining else [buttons(
                main_button("Accept", self._do(
                    self._answer, turn, True, None, f"Thank you. On the rota: {on}."), about),
                line_button("Decline", self._do(self._ask_why, turn), about),
            )]
            return job_row(turn, name_of(turn),
                           words(f"Please answer for {turn['relative']}", AMBER, 14), *controls)

        return [waiting_panel("Needs your answer", len(turns), [row(t) for t in turns])]

    def _share(self, person: dict, is_sharing: bool):
        path = f"/directory/my-family/{person['party_id']}/sharing"
        if self.call_api("PUT", path, {"is_sharing": is_sharing}) is not None:
            name = person["first_name"]
            self.show_home(done=(
                f"You and {name} see each other’s jobs in Family rota." if person["they_share"]
                else f"Thank you. You see each other’s jobs once {name} agrees too."
            ) if is_sharing else f"You and {name} don’t see each other’s jobs.")

    def _sharing(self) -> list[ft.Control]:
        """The relatives who have the member in their family and would like to share jobs."""
        def row(person: dict) -> ft.Control:
            return ft.Container(
                ft.Column([
                    words(person["name"]), note(sharing_reason(person)),
                    words(sharing_question(person), AMBER, 14),
                    buttons(
                        main_button("Yes, share", self._do(self._share, person, True),
                                    person["name"]),
                        line_button("No, thanks", self._do(self._share, person, False),
                                    person["name"])),
                ], spacing=5),
                padding=ft.Padding.symmetric(vertical=10),
                border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
            )

        return [waiting_panel("Share jobs with your family", len(self.asking),
                              [*(row(p) for p in self.asking), note(SHARING)])
                ] if self.asking else []

    def _tiles(self, *keys: str) -> ft.Control:
        def tile(key: str) -> ft.Control:
            name, icon = ITEMS[key]
            return ft.Container(
                ft.Column(
                    [ft.Icon(icon, size=26, color=BLUE),
                     ft.Text(name, size=15, color=INK, weight=ft.FontWeight.W_600)],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                height=104, padding=14, expand=True, bgcolor=ft.Colors.WHITE, border_radius=12,
                border=ft.Border.all(1, LINE), ink=True, on_click=self.open_screen[key],
            )

        return ft.Row([tile(key) for key in keys], spacing=12)

    # --- For members ---
    def _services(self) -> ft.Control:
        today = date.today().isoformat()

        def row(service: dict) -> ft.Control:
            key = service["service_id"], service["date"]
            lines = service_lines(service, self.turns, today)
            jobs = [j for j in self.open_jobs if (j["service_id"], j["date"]) == key]
            if len(jobs) > 1:
                lines.append((f"{len(jobs)} jobs need someone", AMBER))
            elif jobs:
                lines.append((f"{jobs[0]['job']} needs someone", AMBER))
            # With several jobs, the member chooses one on the page of the service.
            help_out = self._do(self.my_rota.volunteer, jobs[0], self.show_home) if (
                len(jobs) == 1) else self._do(self.my_rota.open, *key)
            return ft.Container(
                ft.Row(
                    [
                        date_tile(service["date"], month=True),
                        ft.Column(
                            [
                                words(service["name"]),
                                note(f"{service['start']} to {service['end']}"),
                                *(words(*line, 14) for line in lines),
                                *([buttons(line_button("I can help", help_out,
                                                       f"{service['name']}, {lines[-1][0]}"))]
                                  if jobs else []),
                            ],
                            spacing=4, expand=True,
                        ),
                        ft.Icon(ft.Icons.CHEVRON_RIGHT, color=MUTED, size=20),
                    ],
                    spacing=14,
                ),
                padding=ft.Padding.symmetric(vertical=12), ink=True,
                border=ft.Border.only(top=ft.BorderSide(1, LINE)),
                on_click=self._do(self.my_rota.open, *key),
            )

        return panel(
            title("Coming up"),
            *([row(s) for s in self.services[:SERVICES]]
              or [note("No services in the next two weeks.")]),
            self._open("services", "See all services"),
        )

    def _later(self) -> list[ft.Control]:
        turns = self._own_jobs()[1:1 + WAITING]
        return [panel(title("Your jobs after that"),
                      *(job_row(t, name_of(t)) for t in turns))] if turns else []

    def _find(self) -> ft.Control:
        def find(_e):
            self.on_find((field.value or "").strip())

        field = ft.TextField(
            hint_text="Type a name", border_color="#8D9BB3", border_radius=8, expand=True,
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            on_submit=self.in_background(find),
        )
        return panel(title("Find a person or family"), ft.Row([
            field, ft.IconButton(ft.Icons.SEARCH, tooltip="Find", icon_color=BLUE,
                                 on_click=self.in_background(find))]))

    # --- For admins ---
    def _needs(self) -> ft.Control:
        found = self.admin
        answers, requests, checks = found["answers"], found["requests"], found["checks"]
        rows = [answer_row(a, self.rota, self.show_home) for a in answers[:WAITING]]
        if len(answers) > WAITING:
            rows.append(self._open("services", f"See all {len(answers)} rota answers"))
        rows += [
            icon_row(ft.Icons.FAMILY_RESTROOM, PALE_BLUE, DARK_BLUE, r["family_of"],
                     request_words(r), line_button(
                         "Look at request", self._do(self.on_request, r["party_id"]),
                         request_words(r)))
            for r in requests[:WAITING]
        ]
        if len(requests) > WAITING:
            rows.append(self._open("requests", f"See all {len(requests)} family requests"))
        rows += [
            icon_row(ft.Icons.VERIFIED_USER_OUTLINED, "#FCEFD6", "#6B3F00", c["name"],
                     f"{c['type']}: {c['status'].lower()}",
                     line_button("See the checks", self.open_screen["checks"], c["name"]))
            for c in checks[:WAITING]
        ]
        if len(checks) > WAITING:
            rows.append(self._open("checks", f"See all {len(checks)} safeguarding checks"))
        if found["duplicates"]:
            rows.append(icon_row(
                ft.Icons.MERGE_TYPE, PALE_BLUE, DARK_BLUE, "Possible duplicates",
                duplicates_summary(found["duplicates"]),
                line_button("Compare them", self.open_screen["duplicates"])))
        if found["signups"]:
            rows.insert(0, icon_row(
                ft.Icons.GROUP_ADD_OUTLINED, PALE_BLUE, DARK_BLUE, "New sign-ups",
                f"{found['signups']} registered with your QR code",
                line_button("Look at sign-ups", self.open_screen["signups"])))
        count = (len(answers) + len(requests) + len(checks) + found["duplicates"]
                 + found["signups"])
        if count:
            return waiting_panel("Needs you", count, rows)
        return panel(ft.Row([
            ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE, color=GREEN, size=26),
            ft.Text("Nothing needs you today", size=17, color=GREEN, weight=ft.FontWeight.W_600,
                    expand=True)], spacing=12))

    def _to_fill(self) -> ft.Control:
        jobs = [j for j in self.admin["to_fill"] if j["date"] <= str(date.today() + AHEAD)]
        if jobs:
            rows = [job_row(j, j["job"], buttons(line_button(
                "Choose someone", self._do(self.rota.choose_for, j, self.show_home),
                f"{j['job']}, {j['service']}"))) for j in jobs[:JOBS]]
        else:
            rows = [note("Every job in the next two weeks is filled." if any(
                s["jobs"] for s in self.services) else
                "Add your services and their jobs, to plan who does what.")]
        return panel(
            ft.Row([title("Jobs still to fill"), *([badge(len(jobs), "#ECEAE4", INK)]
                                                   if jobs else [])], spacing=10),
            *rows, self._open("services", "See services and rota"))

    def _week(self) -> ft.Control:
        """The next seven days side by side."""
        today = date.today()

        def block(service: dict) -> ft.Control:
            background, ink = COLORS.get(service["name"], OTHER_COLORS)
            to_fill = service["to_fill"]
            tag, color = (f"{to_fill} to fill", AMBER) if to_fill else (
                ("All filled", GREEN) if service["jobs"] else ("No jobs", MUTED))
            open_it = self._do(self.rota.open_date, service)
            return ft.Semantics(
                button=True, exclude_semantics=True, on_tap=open_it,
                label=f"{service['name']}, {long_date(service['date'])} at {service['start']}, "
                      f"{tag}",
                content=ft.Container(
                    ft.Column(
                        [
                            ft.Text(service["name"], size=13, color=ink, max_lines=2,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                    weight=ft.FontWeight.W_600),
                            ft.Text(service["start"], size=13, color=ink),
                            ft.Container(
                                ft.Text(tag, size=12, color=color, weight=ft.FontWeight.W_600),
                                padding=ft.Padding.symmetric(horizontal=8, vertical=1),
                                bgcolor=ft.Colors.WHITE, border_radius=10),
                        ],
                        spacing=2,
                    ),
                    width=float("inf"), padding=8, bgcolor=background, border_radius=8,
                    ink=True, on_click=open_it,
                ),
            )

        def day_box(day: date) -> ft.Control:
            services = [s for s in self.services if s["date"] == day.isoformat()]
            return ft.Container(
                ft.Column(
                    [ft.Text("Today" if day == today else f"{day:%a} {day.day}", size=14,
                             color=DARK_BLUE if day == today else INK,
                             weight=ft.FontWeight.W_600), *map(block, services)],
                    spacing=6,
                ),
                expand=True, padding=8, bgcolor=GROUND, border_radius=10,
                # As tall as the fullest day.
                height=48 + 88 * max(1, fullest),
            )

        days = [today + n * DAY for n in range(7)]
        fullest = max(sum(s["date"] == day.isoformat() for s in self.services) for day in days)
        return panel(title("Next seven days"),
                     ft.Row([day_box(day) for day in days], spacing=6))


def note_on_dark(value: str) -> ft.Text:
    return ft.Text(value, size=14, color=ft.Colors.WHITE)


def waiting_panel(name: str, count: int, rows: list[ft.Control]) -> ft.Control:
    """A panel with an orange edge, for what waits for this person."""
    box = panel(ft.Row([title(name), badge(count)], spacing=10), *rows)
    box.border = ft.Border.all(1, EDGE)
    return box


def icon_row(icon, background: str, ink: str, name: str, about: str,
             button: ft.Control) -> ft.Control:
    """Like `job_row`, for something without a date."""
    return ft.Container(
        ft.Row(
            [
                ft.Container(ft.Icon(icon, color=ink, size=24), width=48, height=48,
                             bgcolor=background, border_radius=6,
                             alignment=ft.Alignment.CENTER),
                ft.Column([words(name), note(about), buttons(button)], spacing=4, expand=True),
            ],
            spacing=14, vertical_alignment=ft.CrossAxisAlignment.START,
        ),
        padding=ft.Padding.symmetric(vertical=10),
        border=ft.Border.only(bottom=ft.BorderSide(1, LINE)),
    )
