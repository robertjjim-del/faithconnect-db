"""My rota and Family rota: the jobs of a member, or of their family, by week or by month.

`MemberRota` creates one `MyRota` and one `FamilyRota` and shows their `view`. On a wide
screen the jobs are written in the days, with the chosen one at the side. On a phone the
days have marks, and the jobs are listed under the calendar.
"""

from datetime import date

import flet as ft

from calendar_fields import tap_box
from calendar_view import CalendarView, shown_dates
from directory_screens import note
from member_screens import AMBER, BLUE, INK, LINE, MUTED, NAVY
from service_parts import (
    DARK_BLUE, GREEN, PAGE_PADDING, PALE_BLUE, PALE_GREEN, NoteForm, buttons, date_tile, line_button, long_date,
    main_button, message, panel, room, title, warning, words,
)

# From this width beside the menu on, the details are beside the calendar, not under it.
BESIDE = 1080
# From this width on, there is room for wider details.
SPACIOUS = 1240
GREY, PALE_GREY = "#6B7488", "#ECEAE4"
ORANGE, PALE_ORANGE = "#D98200", "#FCEFD6"
# For each state of a job: its words, and the background, text and edge of its block.
STATES = {
    "on": ("On the rota", BLUE, ft.Colors.WHITE, BLUE),
    "ask": ("Please answer", PALE_ORANGE, "#6B3F00", "#B36B00"),
    "parent": ("Waiting for a parent", PALE_ORANGE, "#6B3F00", "#B36B00"),
    "offer": ("Offered, waiting", ft.Colors.WHITE, DARK_BLUE, BLUE),
    "no": ("Can’t do this", PALE_GREY, "#4A5468", "#8A8F9C"),
    "refused": ("Not needed", PALE_GREY, "#4A5468", PALE_GREY),
    "done": ("Done", PALE_GREY, "#4A5468", PALE_GREY),
}


def state_of(turn: dict, today: str) -> str:
    """Which of `STATES` a job is in. `today` is a date like the ones of the jobs."""
    if turn["answer"] == "declined":
        return "no"
    if turn["offer"] in ("waiting", "refused"):
        return "offer" if turn["offer"] == "waiting" else "refused"
    if turn["date"] < today:
        return "done"
    if turn["answer"] == "waiting":
        return "ask" if turn["can_answer"] else "parent"
    return "on"


def days_until(value: str, today: date) -> str:
    days = (date.fromisoformat(value) - today).days
    return {0: "Today", 1: "Tomorrow"}.get(days, f"In {days} days")


def name_of(turn: dict) -> str:
    return f"{turn['relative']}: {turn['job']}" if turn["relative"] else turn["job"]


def key_of(turn: dict) -> tuple:
    return turn["job_id"], turn["party_id"], turn["date"]


def mark(state: str) -> ft.Control:
    """The small sign of a state, which differs in shape and not only in colour."""
    if state == "no":
        return ft.Container(width=11, height=4, border_radius=2, bgcolor=GREY)
    if state == "offer":
        return ft.Container(width=9, height=9, border_radius=5, bgcolor=ft.Colors.WHITE,
                            border=ft.Border.all(2, BLUE))
    color = {"on": BLUE, "ask": ORANGE, "parent": ORANGE}.get(state, "#A9AFBB")
    return ft.Container(width=9, height=9, border_radius=5, bgcolor=color)


def switch_box(label: str, value: bool, subtitle: str, on_change) -> ft.Control:
    """A switch in a panel, with On or Off beside it."""
    return panel(ft.Row(
        [
            ft.Column([words(label), note(subtitle)], spacing=2, expand=True),
            ft.Text("On" if value else "Off", size=15, color=DARK_BLUE,
                    weight=ft.FontWeight.W_600),
            ft.Semantics(label=label, content=ft.Switch(
                value=value, active_track_color=BLUE, on_change=on_change)),
        ],
        spacing=12,
    ))


def next_job(turn: dict, *controls: ft.Control, heading: str = "Your next job",
             name: str = "") -> ft.Control:
    """The next job, in the dark blue box at the top of the home screen and of My rota."""
    def line(value: str, size: int = 14, **options) -> ft.Text:
        return ft.Text(value, size=size, color=ft.Colors.WHITE, **options)

    return ft.Container(
        ft.Column(
            [
                ft.Row(
                    [
                        ft.Column(
                            [
                                line(heading, 13),
                                line(name or name_of(turn), 20, weight=ft.FontWeight.W_600),
                                line(f"{turn['service']}, {long_date(turn['date'])[:-5]}, "
                                     f"{turn['start']}"),
                            ],
                            spacing=3, expand=True,
                        ),
                        ft.Container(
                            ft.Text(days_until(turn["date"], date.today()), size=14,
                                    color=DARK_BLUE, weight=ft.FontWeight.W_600),
                            bgcolor=ft.Colors.WHITE, border_radius=16,
                            padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                        ),
                    ],
                    spacing=12,
                ),
                *controls,
            ],
            spacing=10, tight=True,
        ),
        padding=ft.Padding.symmetric(horizontal=18, vertical=16), bgcolor=NAVY,
        border_radius=12,
    )


class MyRota(CalendarView):
    """The member's own jobs and offers. `FamilyRota` changes what is shown and its words."""

    next_heading = "Your next job"
    nothing_next = ("You have no job coming up.",
                    "When you are on a rota, your next job is shown here.")
    # Before "in December", "this week" and "in this week".
    list_name = "Your jobs"
    nobody_has = "You have no job"
    declined = STATES["no"][0]

    def __init__(self, page: ft.Page, call_api, in_background, show_services):
        self.call_api, self.show_services = call_api, show_services
        self.view = ft.ListView(expand=True, padding=16, spacing=14, visible=False)
        super().__init__(page, in_background)

    def clear(self):
        super().clear()
        # The jobs of the member and their family from `since` on.
        self.turns: list[dict] = []
        self.since = self.at
        # On a phone, the day whose jobs are listed, or None for the whole week or month.
        self.day: date | None = None
        # On a wide screen, the `key_of` the job at the side.
        self.chosen: tuple | None = None
        # The `key_of` the job that is being declined, and its box to write in.
        self.declining: tuple | None = None
        self.form: NoteForm | None = None
        # What was just done.
        self.done = ""
        self.layout: tuple | None = None
        self.view.controls = []

    @property
    def is_beside(self) -> bool:
        return room(self.page) >= BESIDE

    def resized(self):
        if self.view.visible and self.layout != (self.is_wide, self.is_beside):
            self.draw()
            self.page.update()

    def refresh(self) -> bool:
        self._close()
        # What is coming is always needed, for the next job and the ones to answer.
        since = min(shown_dates(self.at, self.by_month)[0], date.today())
        turns = self.call_api("GET", f"/my-rota?since={since}")
        if turns is None:
            return False
        self.turns, self.since = turns, since
        self.draw()
        return True

    def go(self, at: date, by_month: bool, day: date | None = None):
        before, self.day = self.day, day
        shown = self.at, self.by_month
        super().go(at, by_month)
        if (self.at, self.by_month) == shown != (at, by_month):
            self.day = before

    def _close(self):
        self.declining = self.form = None
        self.done = ""

    def _shown(self) -> list[dict]:
        """The jobs that this screen is about."""
        return [t for t in self.turns if not t["relative"]]

    def _name(self, turn: dict) -> str:
        return name_of(turn)

    def _words(self, state: str) -> str:
        return self.declined if state == "no" else STATES[state][0]

    def _options(self) -> list[ft.Control]:
        """What the member can set, above the calendar or beside it."""
        return []

    def _more(self) -> ft.Control:
        return ft.Row([ft.TextButton(
            "See all services, or volunteer", icon=ft.Icons.CALENDAR_MONTH, height=44,
            on_click=self.show_services)])

    # --- What the member taps ---
    def _pick(self, day: date):
        """List only the jobs of this day, or all again after a second tap."""
        if self.by_month and day.month != self.at.month:
            self.go(day, True, day)
            return
        self._close()
        self.day = None if day == self.day else day
        self.draw()
        self.page.update()

    def _choose(self, turn: dict):
        self._close()
        self.chosen = key_of(turn)
        self.draw()
        self.page.update()

    def _answer(self, turn: dict, is_accepted: bool, text: str | None, done: str):
        path = f"/my-rota/{turn['job_id']}/{turn['party_id']}/{turn['date']}"
        body = {"is_accepted": is_accepted, "note": text}
        if self.call_api("PUT", path, body) is not None:
            self._saved(done)

    def _take_back(self, turn: dict):
        path = f"/services/jobs/{turn['job_id']}/offers/{turn['date']}"
        if self.call_api("DELETE", path) is not None:
            self._saved(f"You took back your offer for {turn['job']}.")

    def _saved(self, done: str):
        if self.refresh():
            self.done = done
            self.draw()
        self.page.update()

    def _ask_why(self, turn: dict):
        def cancel(_e=None):
            self._close()
            self.draw()
            self.page.update()

        self._close()
        self.declining = key_of(turn)
        self.form = NoteForm(
            self.page, f"Why can’t {turn['relative'] or 'you'} do it?",
            "Only church admins see this.", "Tell my church admin", True,
            lambda text: self._answer(turn, False, text, "Your church admin has been told."),
            cancel, self.in_background,
        )
        self.draw()
        self.page.update()

    # --- Drawing ---
    def draw(self):
        self.layout = self.is_wide, self.is_beside
        self.today = date.today().isoformat()
        self.states = {key_of(t): state_of(t, self.today) for t in self.turns}
        days = self.days()
        coming = [t for t in self._shown() if t["date"] >= self.today]
        following = next((t for t in coming if self._state(t) == "on"), None)
        waiting = [t for t in coming if self._state(t) == "ask"]
        body = (
            self.grid(days, lambda day: [self._block(t) for t in self._on(day)],
                      lambda day: 120 * len(self._on(day)))
            if self.is_wide else self._dots(days)
        )
        self.control.content.controls = [self.header(), body, self._legend()]

        top = [self._next(following)]
        done = [ft.Container(ft.Text(self.done, size=15, color=GREEN), padding=12,
                             bgcolor=PALE_GREEN, border_radius=8)] if self.done else []
        more, options = self._more(), self._options()
        if self.is_wide:
            chosen = next((t for t in self._shown() if key_of(t) == self.chosen), following)
            side = [
                *done,
                *([panel(title("Chosen job"), self._card(chosen))] if chosen else []),
                *self._to_answer(waiting, chosen), more,
            ]
        if self.is_beside:
            self.control.expand = True
            controls = [ft.Row(
                [self.control, ft.Column(
                    options + top + side, spacing=16,
                    width=350 if room(self.page) >= SPACIOUS else 300,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                )],
                spacing=20, vertical_alignment=ft.CrossAxisAlignment.START,
            )]
        else:
            self.control.expand = None
            below = side if self.is_wide else [*done, self._list(), more]
            controls = [*top, *([] if self.is_wide else self._answer_bar(waiting)),
                        *options, self.control, *below]
        self.view.padding = PAGE_PADDING if self.is_wide else 16
        self.view.controls = controls

    def _state(self, turn: dict) -> str:
        return self.states[key_of(turn)]

    def _on(self, day: date) -> list[dict]:
        return [t for t in self._shown() if t["date"] == day.isoformat()]

    def _next(self, turn: dict | None) -> ft.Control:
        if turn is None:
            return panel(words(self.nothing_next[0]), note(self.nothing_next[1]))
        return next_job(turn, heading=self.next_heading, name=self._name(turn))

    def _answer_bar(self, waiting: list[dict]) -> list[ft.Control]:
        """On a phone, a button that opens the first job that needs an answer."""
        if not waiting:
            return []
        day, count = date.fromisoformat(waiting[0]["date"]), len(waiting)
        return [ft.Container(
            ft.Row([
                ft.Text(f"{count} {'job needs' if count == 1 else 'jobs need'} your answer",
                        size=15, color="#6B3F00", weight=ft.FontWeight.W_600, expand=True),
                ft.Icon(ft.Icons.CHEVRON_RIGHT, color="#6B3F00", size=20),
            ]),
            padding=ft.Padding.symmetric(horizontal=16, vertical=13), bgcolor=PALE_ORANGE,
            border=ft.Border.all(1, "#D9A45B"), border_radius=12, ink=True,
            on_click=self.in_background(lambda _e: self.go(day, self.by_month, day)),
        )]

    def _to_answer(self, waiting: list[dict], chosen: dict | None) -> list[ft.Control]:
        """On a wide screen, the jobs that need an answer, without the one shown above."""
        others = [t for t in waiting if t is not chosen]
        if not others:
            return []
        box = panel(title("Please answer"), *(self._card(t) for t in others))
        box.border = ft.Border.all(1, "#D9A45B")
        return [box]

    def _legend(self) -> ft.Control:
        states = ["on", "offer", "no"]
        if any(self._state(t) == "ask" for t in self._shown()):
            states.insert(1, "ask")
        return ft.Row(
            [ft.Row([mark(s), ft.Text(self._words(s), size=13, color=MUTED)], spacing=7, tight=True)
             for s in states],
            wrap=True, spacing=16, run_spacing=6,
        )

    def _block(self, turn: dict) -> ft.Control:
        """A job in a day of a wide calendar."""
        state = self._state(turn)
        status = self._words(state)
        _, background, ink, edge = STATES[state]
        on = key_of(turn) == self.chosen
        choose = self.in_background(lambda _e: self._choose(turn))

        def line(value: str, lines: int = 1, **options) -> ft.Text:
            return ft.Text(value, size=12, color=ink, max_lines=lines,
                           overflow=ft.TextOverflow.ELLIPSIS, **options)

        return ft.Semantics(
            button=True, selected=on, exclude_semantics=True, on_tap=choose,
            label=f"{self._name(turn)}, {turn['service']}, {long_date(turn['date'])} at "
                  f"{turn['start']}, {status}",
            content=ft.Container(
                ft.Column(
                    [
                        line(self._name(turn), 2, weight=ft.FontWeight.W_600),
                        line(f"{turn['start']} {turn['service']}", 2),
                        line(status, 2, weight=ft.FontWeight.W_600),
                    ],
                    spacing=1,
                ),
                width=float("inf"), padding=ft.Padding.symmetric(horizontal=7, vertical=4),
                border=ft.Border.all(2, INK if on else edge), bgcolor=background,
                border_radius=8, ink=True, on_click=choose,
            ),
        )

    def _dots(self, days: list[date]) -> ft.Control:
        """A week or a month on a phone."""
        def cell(day: date) -> ft.Control:
            turns, on = self._on(day), day == self.day
            is_other = self.by_month and day.month != self.at.month
            return tap_box(
                ft.Column(
                    [
                        ft.Text(str(day.day), size=15, color=MUTED if is_other else INK,
                                weight=ft.FontWeight.BOLD if turns else ft.FontWeight.W_400),
                        ft.Row([mark(self._state(t)) for t in turns[:3]], spacing=3, height=9,
                               alignment=ft.MainAxisAlignment.CENTER,
                               vertical_alignment=ft.CrossAxisAlignment.CENTER),
                    ],
                    spacing=2, alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                f"{long_date(day.isoformat())}, " + (", ".join(
                    f"{self._name(t)} {self._words(self._state(t))}" for t in turns) or "no job"),
                self.in_background(lambda _e: self._pick(day)), selected=on, height=46,
                bgcolor=PALE_BLUE if on else "#F1F4F9" if turns and not is_other
                else ft.Colors.WHITE,
                edge=BLUE if on or day == date.today() else ft.Colors.TRANSPARENT,
            )

        return ft.Column(
            [self.letters(days), *(ft.Row([cell(day) for day in days[n:n + 7]], spacing=3)
                                   for n in range(0, len(days), 7))],
            spacing=3,
        )

    def _list(self) -> ft.Control:
        """On a phone, the jobs of the week or month, or only of the chosen day."""
        unit = "month" if self.by_month else "week"
        if self.day:
            turns = self._on(self.day)
            name, empty = long_date(self.day.isoformat())[:-5], f"{self.nobody_has} on this day."
        else:
            turns = [t for day in self.days() if not self.by_month or day.month == self.at.month
                     for t in self._on(day)]
            name = f"{self.list_name} in {self.at:%B}" if self.by_month else (
                f"{self.list_name} this week")
            if not self.by_month and date.today() not in self.days():
                name = f"{self.list_name} in this week"
            empty = f"{self.nobody_has} in this {unit}."
        whole = self.in_background(lambda _e: self._pick(self.day))
        return panel(
            ft.Row([
                ft.Container(title(name), expand=True),
                *([ft.TextButton(f"Whole {unit}", on_click=whole)] if self.day else []),
            ]),
            *([self._card(t) for t in turns] or [note(empty)]),
        )

    def _card(self, turn: dict) -> ft.Control:
        """A job with everything about it, and what the member can do."""
        state = self._state(turn)
        status, controls = self._status(turn, state)
        serving = [t for t in self.turns if self._state(t) in ("on", "ask", "parent") and all(
            t[key] == turn[key] for key in ("date", "service_id", "party_id"))]
        color = {"ask": AMBER, "parent": AMBER, "on": DARK_BLUE, "offer": DARK_BLUE}
        return ft.Container(
            ft.Row(
                [
                    date_tile(turn["date"], month=True),
                    ft.Column(
                        [
                            words(self._name(turn)),
                            note(f"{turn['service']}, {turn['start']} to {turn['end']}"),
                            ft.Row([mark(state), ft.Text(
                                status, size=14, color=color.get(state, MUTED), expand=True,
                                weight=ft.FontWeight.W_500)], spacing=8),
                            *([note(f"With {', '.join(turn['with'])}")] if turn["with"] else []),
                            *controls,
                            *([warning(
                                f"{turn['relative'] + ' has' if turn['relative'] else 'You have'} "
                                f"{len(serving)} jobs at this service. Please ask your church "
                                "admin if that is too many.")]
                              if len(serving) > 1 and turn is serving[-1] else []),
                        ],
                        spacing=5, expand=True,
                    ),
                ],
                spacing=14, vertical_alignment=ft.CrossAxisAlignment.START,
            ),
            padding=ft.Padding.only(top=12, bottom=4),
            border=ft.Border.only(top=ft.BorderSide(1, LINE)),
        )

    def _status(self, turn: dict, state: str) -> tuple[str, list[ft.Control]]:
        """The words for a state, and the buttons or message under them."""
        who, about = turn["relative"] or "You", f"{self._name(turn)}, {turn['service']}"
        text = [message(turn["note"])] if turn["note"] else []
        if turn["date"] < self.today:
            return {"no": f"{who} couldn’t do this", "offer": "You offered to do this",
                    "refused": "You offered. Not needed this time"}.get(state, "Done"), []
        if key_of(turn) == self.declining:
            return self._words(state), self.form.controls
        if state == "refused":
            return "You offered. Not needed this time, thank you", []
        if state == "offer":
            return "You offered. Waiting for your church admin", [*text, buttons(ft.TextButton(
                "Take back my offer", height=44,
                on_click=self.in_background(lambda _e: self._take_back(turn))))]
        if turn["has_login"]:
            if state == "no":
                return "Declined. Your church admin knows", [
                    note(f"Only {who} can change this.")]
            return self._words(state), [note("Has their own login, so only they can answer.")]
        if not turn["can_answer"]:
            return {"no": "A parent declined this", "parent": STATES["parent"][0]}.get(
                state, "A parent accepted this"), []
        on = f"{self._name(turn)} on {long_date(turn['date'])[:-5]}"
        accept = self.in_background(
            lambda _e: self._answer(turn, True, None, f"Thank you. On the rota: {on}."))
        decline = self.in_background(lambda _e: self._ask_why(turn))
        if state == "no":
            return f"{who} can’t do this. Your church admin knows", [*text, buttons(ft.TextButton(
                f"{turn['relative'] or 'I'} can do it after all", height=44, on_click=accept))]
        if state == "ask":
            return f"Please answer for {turn['relative']}", [buttons(
                main_button("Accept", accept, about), line_button("Decline", decline, about))]
        status = "Approved. You are on the rota" if turn["offer"] == "approved" else (
            "Accepted" if turn["answer"] == "accepted" else STATES["on"][0])
        return status, [buttons(
            line_button(f"{turn['relative'] or 'I'} can’t do this", decline, about))]


class FamilyRota(MyRota):
    """The jobs of everyone in the member's family and, if they like, their own."""

    next_heading = "Next in your family"
    nothing_next = ("Nobody in your family has a job coming up.",
                    "The jobs of your family are shown here. A relative with their own login "
                    "has to agree first, in My family.")
    list_name = "Your family’s jobs"
    nobody_has = "Nobody in your family has a job"
    declined = "Declined"

    def __init__(self, page: ft.Page, call_api, in_background, show_family):
        self.show_family = show_family
        super().__init__(page, call_api, in_background, show_services=None)

    def clear(self):
        super().clear()
        self.with_mine = False

    def _shown(self) -> list[dict]:
        return [t for t in self.turns if t["relative"] or self.with_mine]

    def _name(self, turn: dict) -> str:
        return name_of(turn) if turn["relative"] else f"You: {turn['job']}"

    def _options(self) -> list[ft.Control]:
        return [switch_box(
            "Include my jobs", self.with_mine,
            "Showing your family and you" if self.with_mine else "Showing only your family",
            self.in_background(self._include_mine),
        )]

    def _include_mine(self, _e):
        self._close()
        self.with_mine = not self.with_mine
        self.draw()
        self.page.update()

    def _more(self) -> ft.Control:
        return ft.Row([ft.TextButton(
            "See or change my family", icon=ft.Icons.FAMILY_RESTROOM, height=44,
            on_click=self.show_family)])
