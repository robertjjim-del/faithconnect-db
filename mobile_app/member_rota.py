"""The screens about services for every member: the calendar and who is serving.

Their own jobs, in My rota, and those of their family, in Family rota, are in `my_rota.py`.

`mobile_app.py` creates one `MemberRota` and opens it with `show_services`,
`show_my_rota` or `show_family_rota`. A member can say that they can't do a job, and offer to do one that
nobody does. The backend decides who may do what.
"""

import flet as ft

from directory_screens import heading, note
from member_screens import AMBER, LINE, MUTED
from my_rota import FamilyRota, MyRota
from service_calendar import ServiceCalendar
from service_parts import (
    DARK_BLUE, PAGE_PADDING, WIDE, NoteForm, buttons, job_row, line_button, long_date, main_button, message,
    panel, title, words,
)

# How many open jobs the page suggests.
SUGGESTED = 5


class MemberRota:
    def __init__(self, page: ft.Page, call_api, in_background, show_screen, show_home,
                 show_family):
        self.page = page
        self.call_api = call_api
        self.in_background = in_background
        self.show_screen = show_screen
        self.show_home = show_home
        self.calendar = ServiceCalendar(
            page, lambda first, last: call_api(
                "GET", f"/services/calendar?first={first}&last={last}"),
            on_open=lambda s: self.open(s["service_id"], s["date"]),
            in_background=in_background, to_fill=lambda s: s["to_offer"] and f"{s['to_offer']} needed",
        )
        self.my_rota = MyRota(
            page, call_api, in_background, show_services=in_background(self.show_services))
        self.family_rota = FamilyRota(page, call_api, in_background, show_family=show_family)
        self.services_view, self.date_view = (
            ft.ListView(expand=True, padding=16, spacing=16, visible=False) for _ in range(2)
        )
        self.form = ft.Column(
            spacing=18, horizontal_alignment=ft.CrossAxisAlignment.STRETCH, visible=False
        )
        self.views = [self.services_view, self.date_view, self.my_rota.view,
                      self.family_rota.view, self.form]
        self.was_wide = False

    def clear(self):
        """Forget everything, so the next person to sign in starts fresh."""
        for view in self.views:
            view.controls = []
        self.calendar.clear()
        self.my_rota.clear()
        self.family_rota.clear()

    def resized(self, _e=None):
        self._fit_form()
        if self.services_view.visible and self.was_wide != self.calendar.is_wide:
            self.in_background(self.show_services)()
        self.my_rota.resized()
        self.family_rota.resized()

    def _fit_form(self):
        self.form.width = 560 if (self.page.width or 0) >= WIDE else None

    # --- The calendar ---
    def show_services(self, _e=None):
        turns = self.call_api("GET", "/my-rota")
        open_jobs = turns is not None and self.call_api("GET", "/services/open-jobs")
        if not isinstance(open_jobs, list) or not self.calendar.refresh():
            return
        is_wide = self.was_wide = self.calendar.is_wide
        mine = [t for t in turns if not t["relative"] and t["offer"] in (None, "approved")
                and t["answer"] != "declined"]

        def rows(items: list[dict]) -> ft.Control:
            return ft.Column([
                job_row(i, i["job"], on_click=self.in_background(
                    lambda _e, i=i: self.open(i["service_id"], i["date"])))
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
            note("Tap a service to see who is serving, or to volunteer"),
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
        self.services_view.padding = PAGE_PADDING if is_wide else 16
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

    def open(self, service_id: int, day: str):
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
                "job": job["name"], "job_id": job["id"], "party_id": found["party_id"]}
        controls: list[ft.Control] = [heading(job["name"])]
        if job["me"] == "serving":
            controls.append(words("You are serving", DARK_BLUE))
        if job["people"]:
            controls.append(words(", ".join(job["people"])))
        for guest in job["guests"]:
            controls.append(words(f"{guest['name']} (guest)"))
            if guest["comes_from"]:
                controls.append(note(guest["comes_from"]))
        if job["me"] == "serving" and found["can_decline"]:
            controls.append(buttons(line_button(
                "I can’t do this", self.in_background(lambda _e: self._decline(when, back)), about)))
        elif job["me"] == "declined":
            controls += self._declined(when, job["note"], back)
        elif job["me"] in ("waiting", "refused"):
            controls += self._offered(when, job["me"], job["note"], back)
        elif not (job["people"] or job["guests"]) and job["me"] is None:
            if job["can_offer"]:
                controls += [
                    words("Needs someone", AMBER),
                    buttons(main_button("Volunteer", self.in_background(
                        lambda _e: self.volunteer(when, back)), about)),
                ]
            else:
                controls.append(words("Nobody yet", MUTED))
        return ft.Container(
            ft.Column(controls, spacing=5), padding=ft.Padding.only(top=10, bottom=4),
            border=ft.Border.only(top=ft.BorderSide(1, LINE)),
        )

    def _declined(self, turn: dict, text: str | None, back) -> list[ft.Control]:
        """`turn` has the `job_id`, `party_id` and `date`."""
        return [
            words("You can’t do this. Your church admin has been told.", AMBER, 14),
            *([message(text)] if text else []),
            buttons(ft.TextButton(
                "I can do it after all", height=44,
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
        self._show_form("I can’t do this", turn, NoteForm(
            self.page, "Why can’t you do it?",
            "Only church admins see this.", "Tell my church admin",
            True, lambda text: self._answer(turn, False, text, back), back, self.in_background,
        ), "Your church admin will find someone else. Until then you can still change your mind.",
            back)

    def volunteer(self, turn: dict, back):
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
        if self.my_rota.refresh():
            self.show_screen(self.my_rota.view, "My rota", on_back=self.show_home, scroll=False)

    def show_family_rota(self, _e=None):
        if self.family_rota.refresh():
            self.show_screen(
                self.family_rota.view, "Family rota", on_back=self.show_home, scroll=False)
