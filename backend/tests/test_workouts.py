"""Exercise library, plan versions, assignment, workout records and access (Sprint 10)."""

import datetime as dt
import uuid

import pytest
from sqlalchemy import select

from app.modules.workouts.models import PlanAssignment

TODAY = dt.datetime.now(dt.UTC).date()  # test gyms are on UTC


def code(response) -> str:
    return response.json()["error"]["code"]


class Floor:
    def __init__(self, sign_in, db, gym):
        self.gym, self.db, self.sign_in = gym, db, sign_in
        self.owner = sign_in(gym.email("owner"))
        self.trainer = sign_in(gym.email("trainer"))  # North
        self.squat = self.exercise("Squat")
        self.row = self.exercise("Row")

    def url(self, path: str) -> str:
        return f"{self.gym.url}{path}"

    def exercise(self, name, client=None, **values) -> str:
        body = {"name": name} | values
        response = (client or self.trainer).post(self.url("/exercises"), json=body)
        assert response.status_code == 201, response.text
        return response.json()["data"]["id"]

    def body(self, name="Starter", sets=3) -> dict:
        items = [{"exercise_id": e, "sets": sets, "reps": "8-12"} for e in (self.squat, self.row)]
        return {"name": name, "days": [{"name": "Full body", "items": items}]}

    def plan(self, name="Starter", client=None) -> str:
        url = self.url("/workout-plans")
        response = (client or self.trainer).post(url, json=self.body(name))
        assert response.status_code == 201, response.text
        return response.json()["data"]["id"]

    def member(self, number=1, branch=None, trainer=True) -> str:
        body = {
            "full_name": f"Person {number}",
            "phone": f"+91900000{number:04}",
            "home_branch_id": str((branch or self.gym.north).id),
            "status": "active",
        }
        member_id = self.owner.post(self.url("/members"), json=body).json()["data"]["id"]
        if trainer:
            assign = {"trainer_id": str(self.gym.members["trainer"].id)}
            url = self.url(f"/members/{member_id}/trainer")
            assert self.owner.put(url, json=assign).status_code == 200
        return member_id

    def assign(self, member, plan, client=None):
        url = self.url(f"/members/{member}/workouts/plan")
        return (client or self.trainer).put(url, json={"workout_plan_id": plan})

    def view(self, member, client=None) -> dict:
        response = (client or self.trainer).get(self.url(f"/members/{member}/workouts"))
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def log(self, member, assignment, on=TODAY, **values):
        body = {"assignment_id": assignment, "day_number": 1, "performed_on": str(on)} | values
        return self.trainer.post(self.url(f"/members/{member}/workouts/logs"), json=body)

    def backdate(self, assignment: str, days: int) -> None:
        row = self.db.scalars(
            select(PlanAssignment).where(PlanAssignment.id == uuid.UUID(assignment))
        ).one()
        row.started_at -= dt.timedelta(days=days)
        self.db.commit()


@pytest.fixture
def floor(sign_in, db, gym):
    return Floor(sign_in, db, gym)


def test_an_update_is_a_new_version_and_members_stay_on_theirs_until_moved(floor):
    member, plan = floor.member(), floor.plan()
    assert floor.assign(member, plan).status_code == 200
    assert code(floor.assign(member, plan)) == "already_assigned"

    url = floor.url(f"/workout-plans/{plan}")
    unchanged = floor.trainer.put(url, json=floor.body("Renamed")).json()["data"]
    changed = floor.trainer.put(url, json=floor.body("Renamed", sets=5)).json()["data"]
    assert (unchanged["version"], changed["version"]) == (1, 2)

    current = floor.view(member)["current"]
    assert (current["version"], current["newer_version"]) == (1, True)
    assert current["days"][0]["items"][0]["sets"] == 3
    assert floor.assign(member, plan).status_code == 200

    data = floor.view(member)
    assert data["current"]["version"] == 2
    assert [(h["version"], h["end_reason"]) for h in data["history"]] == [
        (1, "Updated to a newer version.")
    ]
    assert [v["number"] for v in floor.trainer.get(url).json()["data"]["versions"]] == [2, 1]


def test_names_retired_exercises_and_retired_plans(floor):
    assert code(floor.trainer.post(floor.url("/exercises"), json={"name": "squat"})) == (
        "name_taken"
    )
    bad = {"name": "Video", "media_url": "javascript:alert(1)"}
    assert floor.trainer.post(floor.url("/exercises"), json=bad).status_code == 422
    plan = floor.plan()
    floor.trainer.patch(floor.url(f"/exercises/{floor.row}"), json={"is_active": False})

    kept = floor.trainer.put(floor.url(f"/workout-plans/{plan}"), json=floor.body(sets=4))
    assert kept.status_code == 200
    new = floor.trainer.post(floor.url("/workout-plans"), json=floor.body("Other"))
    assert code(new) == "unknown_exercise"
    floor.trainer.patch(floor.url(f"/workout-plans/{plan}"), json={"is_active": False})
    assert code(floor.assign(floor.member(), plan)) == "plan_inactive"


def test_workouts_are_recorded_once_and_show_in_the_weekly_trend(floor):
    member, plan = floor.member(), floor.plan()
    floor.assign(member, plan)
    assignment = floor.view(member)["current"]["id"]

    assert floor.log(member, assignment, skipped=[2], effort=4).status_code == 201
    assert code(floor.log(member, assignment)) == "already_recorded"
    last_week = TODAY - dt.timedelta(days=7)
    assert code(floor.log(member, assignment, on=last_week)) == "invalid_date"
    assert code(floor.log(member, assignment, on=TODAY + dt.timedelta(days=1))) == "invalid_date"
    assert code(floor.log(member, assignment, day_number=2)) == "unknown_day"
    floor.backdate(assignment, 30)
    assert floor.log(member, assignment, on=last_week).status_code == 201

    data = floor.view(member)
    assert data["today"] == str(TODAY)
    assert data["logs"][0]["skipped"] == ["Row"]
    assert [(w["workouts"], w["exercises_done"]) for w in data["weeks"][-2:]] == [(1, 2), (1, 1)]

    log = data["logs"][0]["id"]
    url = floor.url(f"/members/{member}/workouts/logs/{log}/cancel")
    assert floor.trainer.post(url, json={"reason": "Wrong day"}).status_code == 200
    assert floor.view(member)["weeks"][-1]["workouts"] == 0
    assert floor.log(member, assignment).status_code == 201


def test_a_replaced_plan_keeps_its_records_and_accepts_dates_from_its_time(floor):
    member = floor.member()
    floor.assign(member, floor.plan())
    old = floor.view(member)["current"]["id"]
    floor.log(member, old)
    floor.assign(member, floor.plan("Next"))

    data = floor.view(member)

    assert (data["current"]["plan_name"], data["history"][0]["plan_name"]) == ("Next", "Starter")
    assert len(data["logs"]) == 1
    end = floor.url(f"/members/{member}/workouts/plan/end")
    assert floor.trainer.post(end, json={"reason": "Break"}).status_code == 200
    assert floor.view(member)["current"] is None


def test_measurements_are_kept_in_date_order_and_can_be_voided(floor):
    member = floor.member()
    url = floor.url(f"/members/{member}/measurements")
    for days, weight in ((0, 79.5), (14, 82)):
        body = {"measured_on": str(TODAY - dt.timedelta(days=days)), "weight_kg": weight}
        assert floor.trainer.post(url, json=body).status_code == 201
    assert floor.trainer.post(url, json={"measured_on": str(TODAY)}).status_code == 422
    future = {"measured_on": str(TODAY + dt.timedelta(days=1)), "weight_kg": 70}
    assert code(floor.trainer.post(url, json=future)) == "invalid_date"

    rows = floor.view(member)["measurements"]
    assert [r["weight_kg"] for r in rows] == [82.0, 79.5]
    assert floor.trainer.post(f"{url}/{rows[0]['id']}/cancel", json={"reason": "x"}).is_success
    assert len(floor.view(member)["measurements"]) == 1


def test_only_the_assigned_trainer_and_managers_reach_a_member(floor, gym, other_gym):
    mine, other = floor.member(1), floor.member(2, trainer=False)
    south = floor.member(3, branch=gym.south, trainer=False)
    plan = floor.plan()
    desk = floor.sign_in(gym.email("receptionist"))
    north_admin = floor.sign_in(gym.email("north_admin"))

    assert floor.trainer.get(floor.url(f"/members/{other}/workouts")).status_code == 404
    assert floor.assign(other, plan).status_code == 404
    assert desk.get(floor.url(f"/members/{mine}/workouts")).status_code == 403
    assert desk.get(floor.url("/exercises")).status_code == 403
    assert north_admin.get(floor.url(f"/members/{other}/workouts")).status_code == 200
    assert north_admin.get(floor.url(f"/members/{south}/workouts")).status_code == 404
    assert floor.assign(south, plan, floor.owner).status_code == 200

    end = floor.url(f"/members/{mine}/trainer/end")
    assert floor.owner.post(end, json={"reason": "x"}).status_code == 200
    assert floor.trainer.get(floor.url(f"/members/{mine}/workouts")).status_code == 404

    stranger = floor.sign_in(other_gym.email("owner"))
    assert stranger.get(f"{other_gym.url}/members/{mine}/workouts").status_code == 404
    assert stranger.get(f"{other_gym.url}/workout-plans/{plan}").status_code == 404


def test_a_trainer_changes_only_what_they_wrote(floor, gym):
    theirs = floor.plan("Owner plan", client=floor.owner)
    press = floor.exercise("Press", client=floor.owner)
    mine = floor.plan("Mine")

    url = floor.url(f"/workout-plans/{theirs}")
    assert floor.trainer.put(url, json=floor.body("Changed")).status_code == 403
    exercise = floor.url(f"/exercises/{press}")
    assert floor.trainer.patch(exercise, json={"name": "Z"}).status_code == 403
    listed = floor.trainer.get(floor.url("/workout-plans")).json()["data"]
    assert {p["name"]: p["editable"] for p in listed} == {"Mine": True, "Owner plan": False}
    assert floor.assign(floor.member(), theirs).status_code == 200
    assert floor.owner.put(
        floor.url(f"/workout-plans/{mine}"), json=floor.body("Edited")
    ).is_success
