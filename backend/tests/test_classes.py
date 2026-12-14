"""Scheduling, booking rules, the waitlist and class attendance (Sprint 9)."""

import datetime as dt
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.classes import service as classes
from app.modules.classes.models import ClassSession, ClassType
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.memberships import service as memberships
from app.modules.memberships.models import MembershipPlan
from tests.factories import make_gym

TODAY = dt.datetime.now(dt.UTC).date()  # test gyms are on UTC


def ahead(days: int) -> str:
    return str(TODAY + dt.timedelta(days=days))


def code(response) -> str:
    return response.json()["error"]["code"]


class Studio:
    def __init__(self, sign_in, db, gym):
        self.gym, self.db, self.sign_in = gym, db, sign_in
        self.owner = sign_in(gym.email("owner"))
        self.desk = sign_in(gym.email("receptionist"))  # North
        self.trainer_id = str(gym.members["trainer"].id)  # North
        body = {"name": "Monthly", "duration_value": 60, "duration_unit": "days", "price": "100"}
        self.plan = self.owner.post(f"{gym.url}/membership-plans", json=body).json()["data"]["id"]
        self.yoga = self.new_type("Yoga")
        self.phones = 0

    def new_type(self, name, **values) -> str:
        body = {"name": name, "duration_minutes": 60, "capacity": 2} | values
        response = self.owner.post(f"{self.gym.url}/class-types", json=body)
        assert response.status_code == 201, response.text
        return response.json()["data"]["id"]

    def member(self, sell=True, **sale) -> str:
        self.phones += 1
        body = {
            "full_name": f"Person {self.phones}",
            "phone": f"+91900000{self.phones:04}",
            "home_branch_id": str(self.gym.north.id),
            "status": "active",
        }
        member_id = self.owner.post(f"{self.gym.url}/members", json=body).json()["data"]["id"]
        if sell:
            url = f"{self.gym.url}/members/{member_id}/subscriptions"
            response = self.owner.post(url, json={"plan_id": self.plan, **sale})
            assert response.status_code == 201, response.text
        return member_id

    def schedule(self, days=1, starts="10:00", client=None, branch=None, **values):
        body = {
            "class_type_id": self.yoga,
            "trainer_id": self.trainer_id,
            "date": ahead(days),
            "starts": starts,
        } | values
        url = f"{self.gym.url}/branches/{(branch or self.gym.north).id}/class-sessions"
        return (client or self.owner).post(url, json=body)

    def session(self, **values) -> str:
        response = self.schedule(**values)
        assert response.status_code == 201, response.text
        return response.json()["data"]["created"][0]["id"]

    def book(self, session, member, client=None):
        url = f"{self.gym.url}/class-sessions/{session}/bookings"
        return (client or self.desk).post(url, json={"member_id": member})

    def roster(self, session, client=None) -> dict:
        response = (client or self.owner).get(f"{self.gym.url}/class-sessions/{session}")
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def statuses(self, session) -> list[str]:
        return [b["status"] for b in self.roster(session)["bookings"]]

    def booking(self, session, member) -> str:
        rows = self.roster(session)["bookings"]
        return next(b["id"] for b in rows if b["member_id"] == member)

    def cancel(self, session, member, client=None):
        url = f"{self.gym.url}/bookings/{self.booking(session, member)}/cancel"
        return (client or self.desk).post(url, json={})

    def mark(self, session, member, status, client=None):
        url = f"{self.gym.url}/bookings/{self.booking(session, member)}/attendance"
        return (client or self.desk).post(url, json={"status": status})

    def rules(self, **changes):
        body = dict(classes.DEFAULT_SETTINGS) | changes
        assert self.owner.put(f"{self.gym.url}/classes/settings", json=body).status_code == 200

    def move(self, session, **back) -> None:
        """Moves a class into the past, or to just before it starts."""
        row = self.db.get(ClassSession, uuid.UUID(session))
        start = dt.datetime.now(dt.UTC) - dt.timedelta(**back)
        row.date = start.date()
        row.starts_minute = min(start.hour * 60 + start.minute, 1439)
        row.ends_minute = min(row.starts_minute + 59, 1440)  # a class ends by midnight
        self.db.commit()


@pytest.fixture
def studio(sign_in, db, gym):
    return Studio(sign_in, db, gym)


def test_trainers_and_rooms_cannot_be_double_booked(studio, gym):
    spin = studio.new_type("Spin")
    second = str(gym.members["admin"].id)
    studio.session(room="Studio A")

    clash = studio.schedule(starts="10:30", class_type_id=spin)
    assert code(clash) == "trainer_busy"
    assert studio.schedule(starts="11:00").status_code == 201
    assert code(studio.schedule(trainer_id=second)) == "trainer_unavailable"
    assert code(studio.schedule(days=-1)) == "in_the_past"
    assert code(studio.schedule(starts="23:30")) == "invalid_time"

    other = studio.sign_in(gym.email("owner"))
    roles = {"roles": [{"role": "trainer"}, {"role": "gym_admin"}]}
    assert other.put(f"{gym.url}/users/{second}/roles", json=roles).status_code == 200
    taken = studio.schedule(trainer_id=second, room="studio a")
    assert code(taken) == "room_busy"
    assert studio.schedule(trainer_id=second, room="Studio B").status_code == 201


def test_a_weekly_repeat_skips_closed_days(studio, gym):
    holiday = {"date": ahead(8), "name": "Closed"}
    assert studio.owner.post(f"{gym.url}/holidays", json=holiday).status_code == 201

    result = studio.schedule(repeat_until=ahead(22)).json()["data"]

    assert [s["date"] for s in result["created"]] == [ahead(1), ahead(15), ahead(22)]
    assert [s["date"] for s in result["skipped"]] == [ahead(8)]
    assert all(s["repeats"] for s in result["created"])
    first = result["created"][1]["id"]
    url = f"{gym.url}/class-sessions/{first}/cancel"
    assert studio.owner.post(url, json={"reason": "x", "later": True}).status_code == 200
    week = studio.desk.get(
        f"{gym.url}/branches/{gym.north.id}/class-sessions", params={"days": 31}
    ).json()["data"]
    assert [s["status"] for s in week] == ["scheduled", "cancelled", "cancelled"]


def test_a_full_class_has_a_waitlist_that_fills_freed_places_in_order(studio):
    session = studio.session()
    one, two, three, four = (studio.member() for _ in range(4))
    for member in (one, two, three, four):
        assert studio.book(session, member).status_code == 201

    assert studio.statuses(session) == ["booked", "booked", "waitlisted", "waitlisted"]
    assert code(studio.book(session, one)) == "already_booked"
    studio.cancel(session, one)

    assert studio.statuses(session) == ["cancelled", "booked", "booked", "waitlisted"]
    info = studio.roster(session)
    assert (info["session"]["booked"], info["session"]["waiting"]) == (2, 1)
    assert info["bookings"][2]["promoted"] is True

    url = f"{studio.gym.url}/class-sessions/{session}"
    assert studio.owner.patch(url, json={"capacity": 3}).status_code == 200
    assert studio.statuses(session) == ["cancelled", "booked", "booked", "booked"]
    assert code(studio.owner.patch(url, json={"capacity": 2})) == "below_booked"


def test_someone_no_longer_eligible_is_passed_over_and_flagged(studio, gym):
    session = studio.session()
    one, two, lapsed, last = (studio.member() for _ in range(4))
    for member in (one, two, lapsed, last):
        studio.book(session, member)
    status = f"{gym.url}/members/{lapsed}/status"
    studio.owner.post(status, json={"status": "suspended", "reason": "x"})

    studio.cancel(session, one)

    rows = studio.roster(session)["bookings"]
    assert [r["status"] for r in rows] == ["cancelled", "booked", "waitlisted", "booked"]
    assert rows[2]["problem"] == "The member is suspended."


def test_the_waitlist_has_a_limit(studio):
    studio.rules(waitlist_size=0)
    session = studio.session(capacity=1)
    studio.book(session, studio.member())

    assert code(studio.book(session, studio.member())) == "class_full"


def test_booking_needs_a_membership_on_the_day_of_the_class(studio):
    near, far = studio.session(days=1), studio.session(days=10)
    none = studio.member(sell=False)
    later = studio.member(start_date=ahead(5))

    assert code(studio.book(near, none)) == "not_eligible"
    assert code(studio.book(near, later)) == "not_eligible"
    assert studio.book(far, later).status_code == 201


def test_booking_limits(studio):
    studio.rules(max_per_day=2, max_upcoming=3, booking_days_ahead=5)
    second = studio.new_type("Spin")
    member = studio.member()
    morning = studio.session(starts="08:00")
    overlapping = studio.session(
        starts="08:30", class_type_id=second, trainer_id=studio.trainer_id, days=2
    )
    assert studio.book(morning, member).status_code == 201
    noon, evening = studio.session(starts="12:00"), studio.session(starts="18:00")
    assert studio.book(noon, member).status_code == 201

    assert code(studio.book(evening, member)) == "daily_limit"
    assert studio.book(overlapping, member).status_code == 201
    assert code(studio.book(studio.session(days=3), member)) == "upcoming_limit"
    assert code(studio.book(studio.session(days=9), member)) == "booking_not_open"


def test_overlapping_classes_cannot_both_be_booked(studio, gym):
    second = str(gym.members["admin"].id)
    roles = {"roles": [{"role": "trainer"}, {"role": "gym_admin"}]}
    studio.owner.put(f"{gym.url}/users/{second}/roles", json=roles)
    member = studio.member()
    studio.book(studio.session(), member)
    other = studio.session(starts="10:30", trainer_id=second)

    assert code(studio.book(other, member)) == "overlapping_booking"


def test_cancelling_late_is_recorded_and_not_possible_once_started(studio):
    early, late, gone = studio.member(), studio.member(), studio.member()
    session = studio.session(capacity=5)
    for member in (early, late, gone):
        studio.book(session, member)

    assert studio.cancel(session, early).status_code == 200
    studio.move(session, minutes=-30)  # starts in half an hour, inside the two-hour cut-off
    assert studio.cancel(session, late).status_code == 200
    studio.move(session, minutes=5)
    assert code(studio.cancel(session, gone)) == "class_started"

    rows = studio.roster(session)["bookings"]
    assert [r["late_cancel"] for r in rows] == [False, True, False]


def test_cancelling_a_class_cancels_its_bookings(studio, gym):
    session, member = studio.session(), studio.member()
    studio.book(session, member)
    url = f"{gym.url}/class-sessions/{session}/cancel"

    assert studio.owner.post(url, json={"reason": "Trainer ill"}).status_code == 200

    assert studio.statuses(session) == ["cancelled"]
    assert code(studio.book(session, member)) == "class_cancelled"
    history = studio.desk.get(f"{gym.url}/members/{member}/bookings").json()
    assert (history["meta"]["total"], history["data"][0]["status"]) == (1, "cancelled")


def test_the_trainer_marks_attendance_for_their_own_class(studio, gym):
    session, member = studio.session(), studio.member()
    studio.book(session, member)
    trainer = studio.sign_in(gym.email("trainer"))

    assert code(studio.mark(session, member, "attended", trainer)) == "too_early"
    studio.move(session, minutes=10)
    assert studio.mark(session, member, "attended", trainer).status_code == 200
    assert studio.statuses(session) == ["attended"]
    assert studio.mark(session, member, "no_show").status_code == 200

    mine = trainer.get(f"{gym.url}/my/classes").json()["data"]
    assert [s["id"] for s in mine] == [session]
    studio.move(session, days=9)
    assert studio.mark(session, member, "attended", trainer).status_code == 403
    assert studio.mark(session, member, "attended", studio.owner).status_code == 200


def test_losing_a_trainer_is_flagged_on_their_classes(studio, gym):
    session = studio.session()
    url = f"{gym.url}/staff/{studio.trainer_id}"
    assert studio.owner.put(url, json={"engagement_status": "on_leave"}).status_code == 200

    assert studio.roster(session)["session"]["warnings"] == ["trainer unavailable"]


def test_trainers_other_branches_and_other_gyms_are_kept_out(studio, gym, other_gym):
    admin = str(gym.members["admin"].id)
    roles = {"roles": [{"role": "trainer"}, {"role": "gym_admin"}]}
    studio.owner.put(f"{gym.url}/users/{admin}/roles", json=roles)
    south = studio.session(branch=gym.south, trainer_id=admin)
    north, member = studio.session(), studio.member()
    trainer = studio.sign_in(gym.email("trainer"))

    assert trainer.get(f"{gym.url}/class-sessions/{north}").status_code == 200
    assert trainer.get(f"{gym.url}/class-sessions/{south}").status_code == 404
    assert studio.book(north, member, trainer).status_code == 403
    assert trainer.get(f"{gym.url}/class-types").status_code == 403
    assert studio.desk.get(f"{gym.url}/class-sessions/{south}").status_code == 404
    assert studio.schedule(days=2, client=studio.desk).status_code == 403

    stranger = studio.sign_in(other_gym.email("owner"))
    assert stranger.get(f"{other_gym.url}/class-sessions/{north}").status_code == 404
    url = f"{other_gym.url}/class-sessions/{north}/bookings"
    assert stranger.post(url, json={"member_id": member}).status_code == 404


@pytest.fixture
def committed(database):
    yield database
    with database.begin() as connection:
        connection.execute(text("TRUNCATE tenants, users CASCADE"))


def test_the_last_place_cannot_be_taken_twice(committed):
    with Session(committed) as session:
        gym = make_gym(session, "race-class")
        actor = members.Actor(gym.members["owner"].user_id, "Owner")
        tenant_id = gym.tenant.id
        plan = MembershipPlan(
            tenant_id=tenant_id,
            name="Monthly",
            duration_value=30,
            duration_unit="days",
            price=1,
        )
        yoga = ClassType(tenant_id=tenant_id, name="Yoga", duration_minutes=60, capacity=1)
        people = [
            Member(
                tenant_id=tenant_id,
                home_branch_id=gym.north.id,
                member_number=number,
                full_name=f"Racer {number}",
                phone=f"+91900000000{number}",
                status="active",
                joined_on=TODAY,
            )
            for number in (1, 2)
        ]
        session.add_all([plan, yoga, *people])
        session.commit()
        for person in people:
            memberships.subscribe(
                session, person, actor, plan.id, start_date=None, price=None, is_senior=True
            )
        item = ClassSession(
            tenant_id=tenant_id,
            class_type_id=yoga.id,
            branch_id=gym.north.id,
            trainer_id=gym.members["trainer"].id,
            date=TODAY + dt.timedelta(days=1),
            starts_minute=600,
            ends_minute=660,
            capacity=1,
        )
        session.add(item)
        session.commit()
        ids, session_id = [p.id for p in people], item.id
    barrier = Barrier(2)

    def arrive(member_id) -> str:
        with Session(committed) as session:
            barrier.wait(timeout=10)
            try:
                return classes.book(session, tenant_id, session_id, member_id, actor).status
            except AppError as error:
                return error.code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(arrive, ids)) == ["booked", "waitlisted"]
