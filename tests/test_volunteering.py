"""Declining a job, offering to do one, and the calendar that members see."""

import pytest
from sqlalchemy import text

from tests.test_auth_security import add_second_church
from tests.test_directory import MARIA, Person, church, db  # noqa: F401
from tests.test_rota import (  # noqa: F401
    SOON, TODAY, WEEK, had_a_rota_last_week, maria, rota, special,
)


@pytest.fixture
def team(rota, church):  # noqa: F811
    """A Welcome Team job with Joseph on it, and what he and Grace can do in the app."""

    class Team:
        job = rota.job(2)

        def open(self, job=None, is_open=True):
            rota.admin("PUT", f"/admin/jobs/{job or self.job}", {"open_to_volunteers": is_open})

        def answers(self):
            return [(a["kind"], a["name"], a["note"], a["is_filled"])
                    for a in rota.admin("GET", "/admin/rota-answers")]

        def decline(self, who=church.joseph, name="Joseph Fernandes", note="I am working",
                    is_accepted=False, day=SOON, expect=None):
            party = rota.person(name)["party_id"]
            return who("PUT", f"/my-rota/{self.job}/{party}/{day}",
                       {"is_accepted": is_accepted, "note": note}, expect)

        def offer(self, who=church.grace, job=None, day=SOON, note=None, expect=None):
            return who("POST", f"/services/jobs/{job or self.job}/offers",
                       {"date": str(day), "note": note}, expect)

        def answer(self, name, is_approved, day=SOON, expect=None):
            return rota.admin(
                "PUT", f"/admin/jobs/{self.job}/offers/{rota.person(name)['party_id']}/{day}",
                {"is_approved": is_approved}, expect)

        def page(self, who=church.grace, day=SOON, n=0):
            return who("GET", f"/services/{rota.id}/rota/{day}")["jobs"][n]

        def to_fill(self):
            return rota.admin("GET", "/admin/services")["coming"][0]["to_fill"]

    rota.put("Joseph Fernandes", Team.job)
    Team().open()
    return Team()


def test_an_adult_says_why_they_can_not_do_a_job(rota, church, team):  # noqa: F811
    own, = church.joseph("GET", "/my-rota")
    assert (own["answer"], own["note"], own["offer"]) == (None, None, None)
    for missing in (None, "", "   ", "x" * 301):
        response = church.joseph.client.put(
            f"/my-rota/{team.job}/{own['party_id']}/{SOON}",
            json={"is_accepted": False, "note": missing}, headers=church.joseph.headers)
        assert response.status_code == 422
    own, = team.decline()
    assert (own["answer"], own["note"]) == ("declined", "I am working")
    assert team.to_fill() == 1
    assert team.answers() == [("declined", "Joseph Fernandes", "I am working", False)]
    person = rota.on()["jobs"][0]["people"][0]
    assert (person["answer"], person["note"]) == ("declined", "I am working")

    # Other members see that the job is open, but not who declined or why.
    seen = team.page()
    assert (seen["people"], seen["me"], seen["note"], seen["can_offer"]) == ([], None, None, True)
    assert team.page(church.joseph)["me"] == "declined"

    own, = team.decline(is_accepted=True)
    assert (own["answer"], own["note"]) == (None, None)
    assert team.answers() == [] and team.to_fill() == 0
    # Nobody can answer for another adult, not even the admin.
    for who in (church.grace, church.admin):
        assert "only answer for" in team.decline(who, expect=404)


def test_an_admin_chooses_someone_else(rota, church, team):  # noqa: F811
    team.decline()
    joseph = rota.person("Joseph Fernandes")["party_id"]
    path = f"/admin/jobs/{team.job}/people"
    rota.admin("POST", path, {**rota.person("Grace Okafor"), "date": str(SOON), "instead_of": joseph})
    assert rota.names() == {"Welcome Team": ["Grace Okafor"]}
    assert team.answers() == [] and church.joseph("GET", "/my-rota") == []
    assert "no longer" in team.decline(is_accepted=True, expect=404)

    # Only someone who declined is replaced.
    grace = rota.person("Grace Okafor")["party_id"]
    rota.admin("POST", path, {"party_id": joseph, "date": str(SOON), "instead_of": grace})
    assert rota.names() == {"Welcome Team": ["Grace Okafor", "Joseph Fernandes"]}

    # The admin still hears about it when someone else is on the same job.
    team.decline()
    assert team.answers() == [("declined", "Joseph Fernandes", "I am working", True)]
    # After talking to him, the admin can put the same person on again.
    rota.put("Joseph Fernandes", team.job)
    assert team.answers() == [] and church.joseph("GET", "/my-rota")[0]["answer"] is None


def test_a_member_offers_and_an_admin_approves(rota, church, team, db):  # noqa: F811
    assert "already" in team.offer(expect=409)  # Joseph does it.
    sound = rota.job(16)
    team.open(sound)
    assert [(j["job"], j["date"]) for j in church.grace("GET", "/services/open-jobs")][:2] == [
        ("Sound Desk Operator", str(SOON)), ("Welcome Team", str(SOON + WEEK))]
    team.job = sound
    for note in ("Happy to help", "I have done it before"):  # Sending it again changes the note.
        team.offer(note=note)
    assert team.answers() == [("offer", "Grace Okafor", "I have done it before", False)]
    # An offer puts nobody on the rota, and other members don't see it.
    assert rota.names()["Sound Desk Operator"] == [] and team.to_fill() == 1
    assert team.page(church.joseph, n=1)["people"] == []
    mine = team.page(n=1)
    assert (mine["me"], mine["note"], mine["can_offer"]) == ("waiting", "I have done it before", False)
    assert str(SOON) not in [j["date"] for j in church.grace("GET", "/services/open-jobs")]
    turn, = church.grace("GET", "/my-rota")
    assert (turn["offer"], turn["job"], turn["service"]) == (
        "waiting", "Sound Desk Operator", "Sunday Worship")

    team.answer("Grace Okafor", True)
    assert rota.names()["Sound Desk Operator"] == ["Grace Okafor"] and team.answers() == []
    turn, = church.grace("GET", "/my-rota")
    assert (turn["offer"], turn["answer"]) == ("approved", None)
    assert "answered already" in team.answer("Grace Okafor", True, expect=404)
    assert "answered" in church.grace(
        "DELETE", f"/services/jobs/{sound}/offers/{SOON}", expect=409)
    saved = db.execute(text(
        "SELECT createdby::text, lastupdatedby::text FROM activityassignment_offer")).one()
    db.commit()
    assert tuple(saved) == (church.grace.id, church.admin.id)

    # They can still decline later, and are not asked to offer for the same job.
    team.decline(church.grace, "Grace Okafor")
    assert church.grace("GET", "/my-rota")[0]["answer"] == "declined"
    assert "can't do this job" in team.offer(expect=409)


def test_an_admin_chooses_which_jobs_are_open(rota, church, team):  # noqa: F811
    team.job = rota.job(16)

    def seen():
        day = church.grace("GET", f"/services/calendar?first={SOON}&last={SOON}")[0]
        return (day["to_fill"], day["to_offer"], team.page(n=1)["can_offer"],
                "Sound Desk Operator" in [
                    j["job"] for j in church.grace("GET", "/services/open-jobs")])

    # A new job is closed until an admin opens it.
    assert seen() == (1, 0, False, False)
    assert "not open to volunteers" in team.offer(expect=409)
    team.open()
    assert seen() == (1, 1, True, True)
    job = rota.on()["jobs"][1]
    assert (job["open_to_volunteers"], job["open_to_under_18s"]) == (True, False)
    # One switch leaves the other as it is.
    rota.admin("PUT", f"/admin/jobs/{team.job}", {"open_to_under_18s": True})
    assert rota.admin("GET", "/admin/services")["weekly"][0]["needs"][1]["open_to_volunteers"]
    # An offer from before it was closed can still be approved.
    team.offer()
    team.open(is_open=False)
    assert team.page(n=1)["me"] == "waiting"
    team.answer("Grace Okafor", True)
    assert rota.names()["Sound Desk Operator"] == ["Grace Okafor"]
    church.grace("PUT", f"/admin/jobs/{team.job}", {"open_to_volunteers": True}, 403)


def test_an_offer_that_is_not_needed_or_taken_back(rota, church, team):  # noqa: F811
    next_week = SOON + WEEK
    team.offer(day=next_week)
    church.grace("DELETE", f"/services/jobs/{team.job}/offers/{next_week}")
    assert team.answers() == [] and church.grace("GET", "/my-rota") == []

    team.offer(day=next_week)
    team.answer("Grace Okafor", False, next_week)
    assert church.grace("GET", "/my-rota")[0]["offer"] == "refused"
    assert team.page(day=next_week)["me"] == "refused"
    assert "speak to them" in team.offer(day=next_week, expect=409)
    # Choosing them after all counts as a yes.
    rota.put("Grace Okafor", team.job, next_week)
    assert church.grace("GET", "/my-rota")[0]["offer"] == "approved"
    # Off the rota again, they can offer again.
    grace = rota.person("Grace Okafor")["party_id"]
    rota.admin("DELETE", f"/admin/jobs/{team.job}/people/{grace}/{next_week}")
    assert church.grace("GET", "/my-rota") == []
    team.offer(day=next_week)

    # Stopping the job ends the offers too.
    rota.admin("POST", f"/admin/jobs/{team.job}/stop", {"from_date": str(next_week)})
    assert team.answers() == []
    assert "not needed" in team.offer(day=next_week, expect=409)
    assert "past" in team.offer(day=TODAY - WEEK, expect=409)
    assert "not needed" in team.offer(day=SOON + (WEEK / 7), expect=409)


def test_someone_without_a_person_record_can_offer(rota, church, team):  # noqa: F811
    assert rota.person("Grace Okafor")["party_id"] is None
    team.offer(day=SOON + WEEK)
    assert rota.person("Grace Okafor")["party_id"] is not None


def test_what_members_see_of_children(rota, church, maria):  # noqa: F811
    maria.open()
    maria.put()
    seen = church.grace("GET", f"/services/{rota.id}/rota/{SOON}")
    assert seen["jobs"][0]["people"] == ["Maria"]
    assert "Fernandes" not in str(seen)
    maria.answer(church.joseph, False)
    seen = church.grace("GET", f"/services/{rota.id}/rota/{SOON}")
    assert seen["jobs"][0]["people"] == [] and "Away" not in str(seen)
    answer, = rota.admin("GET", "/admin/rota-answers")
    assert (answer["name"], answer["is_under_18"], answer["note"]) == (
        "Maria Fernandes", True, "Away that weekend")


def test_someone_under_18_does_not_answer_or_offer(rota, church, team, db):  # noqa: F811
    rota.admin("PUT", f"/admin/jobs/{team.job}", {"open_to_under_18s": True})
    db.execute(text("UPDATE party SET isunder18 = true WHERE partyname = 'Joseph Fernandes'"))
    db.commit()
    seen = church.joseph("GET", f"/services/{rota.id}/rota/{SOON}")
    assert seen["can_decline"] is False
    party = seen["party_id"]
    assert "only answer for" in church.joseph(
        "PUT", f"/my-rota/{team.job}/{party}/{SOON}", {"is_accepted": False, "note": "No"}, 404)
    assert "under 18" in team.offer(church.joseph, day=SOON + WEEK, expect=409)
    assert church.joseph("GET", "/services/open-jobs") == []


def test_the_calendar(rota, church, team, db):  # noqa: F811
    rota.job(16)
    had_a_rota_last_week(db, rota, team.job)
    rota.admin("POST", "/admin/services", special((SOON, "17:00", "18:00")))

    def between(who, first, last, expect=None):
        return who("GET", f"/services/calendar?first={first}&last={last}", expect=expect)

    found = between(church.joseph, SOON - WEEK, SOON + WEEK)
    assert [(s["date"], s["name"], s["special"], s["to_fill"], s["is_mine"]) for s in found] == [
        (str(SOON - WEEK), "Sunday Worship", False, 0, True),
        (str(SOON), "Sunday Worship", False, 1, True),
        (str(SOON), "Christmas Service", True, 0, False),
        (str(SOON + WEEK), "Sunday Worship", False, 2, False)]
    assert [s["is_mine"] for s in between(church.grace, SOON, SOON)] == [False, False]
    past = church.grace("GET", f"/services/{rota.id}/rota/{SOON - WEEK}")
    assert past["is_past"] and not past["can_decline"]
    assert [(j["name"], j["can_offer"]) for j in past["jobs"]] == [("Welcome Team", False)]
    team.decline()
    assert not between(church.joseph, SOON, SOON)[0]["is_mine"]
    assert "six weeks" in between(church.joseph, TODAY, TODAY + 6 * WEEK, 409)
    assert "six weeks" in between(church.joseph, SOON, TODAY, 409)


def test_answers_belong_to_one_church(rota, church, team, db):  # noqa: F811
    team.decline()
    team.offer()
    add_second_church(db)
    other = Person.__new__(Person)
    other.client = church.joseph.client
    other.sign_in("admin2@x.org")
    assert other("GET", "/admin/rota-answers") == []
    assert other("GET", "/admin/home")["answers"] == []
    assert other("GET", f"/services/calendar?first={TODAY}&last={TODAY + WEEK}") == []
    assert other("GET", "/services/open-jobs") == []
    grace = rota.person("Grace Okafor")["party_id"]
    path = f"/services/jobs/{team.job}/offers"
    other("GET", f"/services/{rota.id}/rota/{SOON}", expect=404)
    other("POST", path, {"date": str(SOON)}, 404)
    other("DELETE", f"{path}/{SOON}", expect=409)
    other("PUT", f"/admin/jobs/{team.job}/offers/{grace}/{SOON}", {"is_approved": True}, 404)
    # A member can't answer offers.
    church.grace("GET", "/admin/rota-answers", expect=403)
    church.grace("PUT", f"/admin/jobs/{team.job}/offers/{grace}/{SOON}", {"is_approved": True}, 403)
    assert len(rota.admin("GET", "/admin/home")["answers"]) == 2


def test_an_offer_moves_when_two_records_are_merged(rota, church, team, db):  # noqa: F811
    team.offer(day=SOON + WEEK)
    from app.services.duplicates import _move_rota

    grace = rota.person("Grace Okafor")["party_id"]
    joseph = rota.person("Joseph Fernandes")["party_id"]
    team.offer(church.joseph, day=SOON + WEEK)
    _move_rota(db, joseph, grace, church.admin.id)
    db.commit()
    assert [a[1] for a in team.answers()] == ["Joseph Fernandes"]


def test_the_home_screen_of_an_admin(rota, church, team, db):  # noqa: F811
    home = lambda: rota.admin("GET", "/admin/home")  # noqa: E731
    sound = rota.job(16)
    empty = home()["to_fill"]
    # Joseph is on the Welcome Team this week. Nobody can offer to do the sound.
    assert [(j["job"], j["date"], j["open_to_volunteers"]) for j in empty[:3]] == [
        ("Sound Desk Operator", str(SOON), False), ("Welcome Team", str(SOON + WEEK), True),
        ("Sound Desk Operator", str(SOON + WEEK), False)]
    assert "Sound Desk Operator" not in [
        j["job"] for j in church.grace("GET", "/services/open-jobs")]
    rota.put("Grace Okafor", sound)
    team.decline()
    assert [j["job"] for j in home()["to_fill"] if j["date"] == str(SOON)] == ["Welcome Team"]

    church.ask(church.joseph, {**MARIA, "first_name": "Rose"})
    request, = home()["requests"]
    assert (request["kind"], request["name"], request["family_of"]) == (
        "add", "Rose Fernandes", "Joseph Fernandes")
    assert set(request) == {"party_id", "kind", "name", "relationship", "family_of"}

    church.grace("GET", "/admin/home", expect=403)
    add_second_church(db)
    other = Person.__new__(Person)
    other.client = church.joseph.client
    other.sign_in("admin2@x.org")
    assert other("GET", "/admin/home") == {
        "answers": [], "to_fill": [], "requests": [], "checks": [], "duplicates": 0, "signups": 0}
