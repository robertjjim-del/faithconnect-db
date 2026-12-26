"""The screens about services for every member: the calendar, who is serving, and My rota.

`mobile_app.py` creates one `MemberRota` and opens it with `show_services` or
`show_my_rota`. A member can say that they can't do a job, and offer to do one that
nobody does. The backend decides who may do what.
"""

from datetime import date

import flet as ft

from directory_screens import heading, note
from member_screens import AMBER, INK, LINE, MUTED
from service_calendar import ServiceCalendar
from service_parts import (
    DARK_BLUE, GREEN, WIDE, buttons, job_row, line_button, long_date, main_button, message, panel,
    title, warning, words,
)

# How many open jobs the page suggests.
SUGGESTED = 5


def answers_summary(turns: list[dict]) -> str:
    """How many jobs of their children a parent has not answered, for the home screen."""
    count = sum(1 for t in turns if t["child"] and t["answer"] == "waiting")
    if not count:
        return "See when you are serving"
    return f"{count} {'job' if count == 1 else 'jobs'} to accept for your children"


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


class MemberRota:
    def __init__(self, page: ft.Page, call_api, in_background, show_screen, show_home):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.show_home = show_home
        self.calendar = ServiceCalendar(
            page, lambda first, last: call_api(
                "GET", f"/services/calendar?first={first}&last={last}"),
            on_open=lambda s: self._open(s["service_id"], s["date"]),
            in_background=in_background, to_fill=lambda s: s["to_offer"] and f"{s['to_offer']} needed",
        )
        self.services_view, self.date_view, self.my_rota_view = (
            ft.ListView(expand=True, padding=16, spacing=16, visible=False) for _ in range(3)
        )
        self.form = ft.Column(
            spacing=18, horizontal_alignment=ft.CrossAxisAlignment.STRETCH, visible=False
        )
        self.views = [self.services_view, self.date_view, self.my_rota_view, self.form]
        self.was_wide = False

    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        for view in self.views:
            view.controls = []
        self.calendar.clear()

    def resized(self, _e=None):
        self._fit_form()
        if self.services_view.visible and self.was_wide != self.calendar.is_wide:
            self.in_background(self.show_services)()

    def _fit_form(self):
        self.form.width = 560 if (self.page.width or 0) >= WIDE else None

    # --- The calendar ---
    def show_services(self, _e=None):
        turns = self.call_api("GET", "/my-rota")
        open_jobs = turns is not None and self.call_api("GET", "/services/open-jobs")
        if not isinstance(open_jobs, list) or not self.calendar.refresh():
            return
        is_wide = self.was_wide = self.calendar.is_wide
        mine = [t for t in turns if not t["child"] and t["offer"] in (None, "approved")
                and t["answer"] != "declined"]

        def rows(items: list[dict]) -> ft.Control:
            return ft.Column([
                job_row(i, i["job"], on_click=self.in_background(
                    lambda _e, i=i: self._open(i["service_id"], i["date"])))
                for i in items
            ], spacing=0)

        side = [
            panel(title("When you are serving"),
                  rows(mine) if mine else note("You are not on a rota at the moment.")),
            *([panel(title("Could you help?"),
                     note("These jobs have nobody yet. Tap one to volunteer."),
                     rows(open_jobs[:SUGGESTED]))] if open_jobs else []),
        ]
        controls: list[ft.Control] = [
            ft.Column(
                [
                    *([ft.Text("Services", size=28, color=INK, weight=ft.FontWeight.BOLD)]
                      if is_wide else []),
                    note("Tap a service to see who is serving, or to volunteer"),
                ],
                spacing=2,
            ),
            self.calendar.control,
        ]
        if is_wide:
            controls.append(ft.Row(
                [
                    panel(*self._chosen(), expand=True),
                    ft.Column(side, spacing=16, expand=True,
                              horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
                ],
                spacing=16, vertical_alignment=ft.CrossAxisAlignment.START,
            ))
        else:
            controls += side
        self.services_view.padding = 28 if is_wide else 16
        self.services_view.controls = controls
        self.show_screen(self.services_view, "Services", on_back=self.show_home, scroll=False)

    def _chosen(self) -> list[ft.Control]:
        """Who is serving at the chosen service, beside the lists on a wide screen."""
        found = self.calendar.chosen and self._load(*self.calendar.chosen)
        if not found:
            return [note("Tap a service in the calendar.")]
        return [title(found["name"]), *self._jobs(found, self.show_services)]

    # --- One service on one date ---
    def _load(self, service_id: int, day: str) -> dict | None:
        return self.call_api("GET", f"/services/{service_id}/rota/{day}")

    def _open(self, service_id: int, day: str):
        self.calendar.chosen = (service_id, day)
        if self.calendar.is_wide:
            self.show_services()
        else:
            self._show_date(service_id, day)

    def _show_date(self, service_id: int, day: str):
        found = self._load(service_id, day)
        if found is None:
            return
        self.date_view.controls = [
            panel(*self._jobs(found, lambda _e=None: self._show_date(service_id, day)))
        ]
        self.show_screen(self.date_view, found["name"], on_back=self.show_services, scroll=False)

    def _jobs(self, found: dict, back) -> list[ft.Control]:
        """The jobs, with buttons for the member. `back` opens the screen they are on."""
        rows = [
            note(f"{long_date(found['date'])}, {found['start']} to {found['end']}"),
            *(self._job(found, job, back) for job in found["jobs"]),
        ]
        if not found["jobs"]:
            rows.append(note("Nobody was put on a rota." if found["is_past"]
                             else "No jobs are planned for this service yet."))
        return rows

    def _job(self, found: dict, job: dict, back) -> ft.Control:
        about = f"{job['name']}, {found['name']}"
        when = {"date": found["date"], "service": found["name"], "start": found["start"],
                "job": job["name"], "job_id": job["id"], "party_id": found["party_id"],
                "child": None}
        controls: list[ft.Control] = [heading(job["name"])]
        if job["me"] == "serving":
            controls.append(words("You are serving", DARK_BLUE))
        if job["people"]:
            controls.append(words(", ".join(job["people"])))
        if job["me"] == "serving" and found["can_decline"]:
            controls.append(buttons(line_button(
                "I can’t do this", self.in_background(lambda _e: self._decline(when, back)), about)))
        elif job["me"] == "declined":
            controls += self._declined(when, job["note"], back)
        elif job["me"] in ("waiting", "refused"):
            controls += self._offered(when, job["me"], job["note"], back)
        elif not job["people"] and job["me"] is None:
            if job["can_offer"]:
                controls += [
                    words("Needs someone", AMBER),
                    buttons(main_button("Volunteer", self.in_background(
                        lambda _e: self._volunteer(when, back)), about)),
                ]
            else:
                controls.append(words("Nobody yet", MUTED))
        return ft.Container(
            ft.Column(controls, spacing=5), padding=ft.Padding.only(top=10, bottom=4),
            border=ft.Border.only(top=ft.BorderSide(1, LINE)),
        )

    def _declined(self, turn: dict, text: str | None, back) -> list[ft.Control]:
        """`turn` has the `job_id`, `party_id`, `date` and, for a child, their name."""
        child = turn["child"]
        return [
            words(f"{child or 'You'} can’t do this. Your church admin has been told.", AMBER, 14),
            *([message(text)] if text else []),
            buttons(ft.TextButton(
                f"{child or 'I'} can do it after all", height=44,
                on_click=self.in_background(lambda _e: self._answer(turn, True, None, back)),
            )),
        ]

    def _offered(self, turn: dict, offer: str, text: str | None, back) -> list[ft.Control]:
        if offer == "refused":
            return [words("You offered. Not needed this time, thank you.", MUTED, 14)]

        def take_back(_e):
            path = f"/services/jobs/{turn['job_id']}/offers/{turn['date']}"
            if self.call_api("DELETE", path) is not None:
                back()

        return [
            words("You offered. Waiting for your church admin.", DARK_BLUE, 14),
            *([message(text)] if text else []),
            buttons(ft.TextButton("Take back my offer", height=44,
                                  on_click=self.in_background(take_back))),
        ]

    # --- Declining and volunteering ---
    def _answer(self, turn: dict, is_accepted: bool, text: str | None, back):
        path = f"/my-rota/{turn['job_id']}/{turn['party_id']}/{turn['date']}"
        body = {"is_accepted": is_accepted, "note": text}
        if self.call_api("PUT", path, body) is not None:
            back()

    def _decline(self, turn: dict, back):
        child = turn["child"]
        self._show_form(f"{child or 'I'} can’t do this", turn, NoteForm(
            self.page, f"Why can’t {child or 'you'} do it?",
            "Only church admins see this.", "Tell my church admin",
            True, lambda text: self._answer(turn, False, text, back), back, self.in_background,
        ), "Your church admin will find someone else. Until then you can still change your mind.",
            back)

    def _volunteer(self, turn: dict, back):
        def send(text: str | None):
            path = f"/services/jobs/{turn['job_id']}/offers"
            if self.call_api("POST", path, {"date": turn["date"], "note": text}) is not None:
                back()

        self._show_form("Volunteer", turn, NoteForm(
            self.page, "Add a message (you can leave this empty)", "Only church admins see this.",
            "Send my offer", False, send, back, self.in_background,
        ), "Your church admin decides. You will see the answer in My rota.", back)

    def _show_form(self, name: str, turn: dict, form: NoteForm, explanation: str, back):
        self.form.controls = [
            panel(job_row(turn, turn["job"]), note(long_date(turn["date"]))),
            *form.controls, note(explanation),
        ]
        self._fit_form()
        self.show_screen(self.form, name, on_back=back)

    # --- My rota ---
    def show_my_rota(self, _e=None):
        turns = self.call_api("GET", "/my-rota")
        if turns is not None:
            self._draw_my_rota(turns)
            self.show_screen(self.my_rota_view, "My rota", on_back=self.show_home, scroll=False)

    def _status(self, turn: dict) -> list[ft.Control]:
        """What was answered to this job, and what the member can do about it."""
        child, answer = turn["child"], turn["answer"]
        about = f"{turn['job']}, {turn['service']}"

        def reply(_e):
            self._answer(turn, True, None, self.show_my_rota)

        def decline(_e):
            self._decline(turn, self.show_my_rota)

        if turn["offer"] in ("waiting", "refused"):
            return self._offered(turn, turn["offer"], turn["note"], self.show_my_rota)
        if answer == "declined":
            if turn["can_answer"]:
                return self._declined(turn, turn["note"], self.show_my_rota)
            return [note("A parent declined this")]
        if not turn["can_answer"]:
            return [note("A parent accepted this" if answer == "accepted"
                         else "Waiting for a parent to accept")]
        if answer == "waiting":
            return [
                words("Please answer for your child", AMBER, 14),
                buttons(main_button("Accept", self.in_background(reply), about),
                        line_button("Decline", self.in_background(decline), about)),
            ]
        return [
            *([words("Approved. You are on the rota.", GREEN, 14)]
              if turn["offer"] == "approved" else []),
            *([words("Accepted", GREEN, 14)] if answer == "accepted" else []),
            buttons(line_button(f"{child or 'I'} can’t do this", self.in_background(decline),
                                about)),
        ]

    def _draw_my_rota(self, turns: list[dict]):
        serving = [t for t in turns if t["offer"] in (None, "approved")
                   and t["answer"] != "declined"]
        has_children = any(t["child"] for t in turns)
        controls: list[ft.Control] = [ft.Text(
            ("When you and your children are serving. Please accept or decline for your children."
             if has_children else "When you are serving, and the jobs you offered to do.")
            if turns else "You are not on a rota at the moment.",
            size=16, color=MUTED,
        )]
        month = None
        for turn in turns:
            day = date.fromisoformat(turn["date"])
            if (day.year, day.month) != month:
                month = (day.year, day.month)
                controls.append(heading(f"{day:%B %Y}"))
            same_service = [
                t for t in serving if all(
                    t[key] == turn[key] for key in ("date", "service_id", "party_id"))
            ]
            controls.append(job_row(
                turn, f"{turn['child']}: {turn['job']}" if turn["child"] else turn["job"],
                *([note(f"With {', '.join(turn['with'])}")] if turn["with"] else []),
                *self._status(turn),
            ))
            if len(same_service) > 1 and turn is same_service[-1]:
                controls.append(warning(
                    f"{turn['child'] + ' has' if turn['child'] else 'You have'} "
                    f"{len(same_service)} jobs at the same service. Please ask "
                    "your church admin if that is too many."))
        controls.append(buttons(ft.TextButton(
            "See all services, or volunteer", icon=ft.Icons.CALENDAR_MONTH, height=44,
            on_click=self.in_background(self.show_services))))
        self.my_rota_view.spacing = 8
        self.my_rota_view.controls = controls
