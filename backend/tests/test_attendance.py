"""Check-in, check-out, history, daily counts and their boundaries (Sprint 7)."""

import datetime as dt
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.modules.attendance import service as attendance
from app.modules.attendance.models import Visit
from app.modules.configuration.service import DayHours
from app.modules.members import service as members
from app.modules.members.models import Member
from app.modules.memberships import service as memberships
from app.modules.memberships.models import MembershipPlan
from tests.factories import make_gym

TODAY = dt.datetime.now(dt.UTC).date()  # test gyms are on UTC


def code(response) -> str:
    return response.json()["error"]["code"]


class Desk:
    def __init__(self, sign_in, gym):
        self.gym = gym
        self.owner = sign_in(gym.email("owner"))
        self.desk = sign_in(gym.email("receptionist"))  # works at North
        self.plan = self.new_plan("Anywhere")
        self.phones = 0

    def new_plan(self, name, **values) -> str:
        body = {"name": name, "duration_value": 30, "duration_unit": "days", "price": "100"}
        response = self.owner.post(f"{self.gym.url}/membership-plans", json=body | values)
        return response.json()["data"]["id"]

    def member(self, branch=None, plan=None, sell=True) -> str:
        self.phones += 1
        body = {
            "full_name": f"Person {self.phones}",
            "phone": f"+91900000{self.phones:04}",
            "home_branch_id": str((branch or self.gym.north).id),
        }
        member_id = self.owner.post(f"{self.gym.url}/members", json=body).json()["data"]["id"]
        if sell:
            url = f"{self.gym.url}/members/{member_id}/subscriptions"
            assert self.owner.post(url, json={"plan_id": plan or self.plan}).status_code == 201
        return member_id

    def check_in(self, member_id, client=None, branch=None, **values):
        url = f"{self.gym.url}/branches/{(branch or self.gym.north).id}/check-ins"
        return (client or self.desk).post(url, json={"member_id": member_id, **values})

    def act(self, visit, action, client=None, **body):
        url = f"{self.gym.url}/visits/{visit['id']}/{action}"
        return (client or self.desk).post(url, json=body or None)


@pytest.fixture
def desk(sign_in, gym):
    return Desk(sign_in, gym)


def age(db, visit_id: str, **back) -> None:
    """Moves a visit into the past."""
    visit = db.get(Visit, uuid.UUID(visit_id))
    visit.checked_in_at -= dt.timedelta(**back)
    visit.visit_date = visit.checked_in_at.date()
    db.commit()


@pytest.mark.parametrize(
    ("source", "intervals", "minute", "expected"),
    [
        ("not_configured", [], 0, True),
        ("gym_schedule", [], 600, False),
        ("gym_schedule", [(360, 1320)], 359, False),
        ("gym_schedule", [(360, 1320)], 360, True),
        ("gym_schedule", [(360, 1320)], 1320, False),
        ("gym_schedule", [(0, 1440)], 1439, True),
    ],
)
def test_opening_hours_boundaries(source, intervals, minute, expected):
    hours = DayHours(dt.date(2027, 1, 1), source, None, intervals)

    assert attendance.is_open(hours, minute) is expected


def test_a_member_is_checked_in_once_and_checked_out(desk):
    member = desk.member()

    first = desk.check_in(member)
    again = desk.check_in(member)

    assert first.status_code == 201, first.text
    visit = first.json()["data"]["visit"]
    assert (visit["branch_name"], visit["visit_date"]) == ("North", str(TODAY))
    assert again.status_code == 200
    assert again.json()["data"] == {"visit": visit, "duplicate": True}

    out = desk.act(visit, "check-out").json()["data"]
    assert out["duration_minutes"] == 0 and out["out_time"]
    assert code(desk.act(visit, "check-out")) == "already_checked_out"
    # Coming back after leaving is a new visit, even inside the window.
    assert desk.check_in(member).status_code == 201


def test_after_the_window_it_is_a_new_visit_and_a_forgotten_one_stays_open(desk, db):
    member = desk.member()
    old = desk.check_in(member).json()["data"]["visit"]
    age(db, old["id"], hours=25)

    assert desk.check_in(member).status_code == 201
    assert code(desk.act(old, "check-out")) == "checkout_too_late"


def test_ineligible_members_are_refused_and_only_seniors_admit_them(desk):
    member = desk.member(sell=False)
    reason = "Trial visit"

    refused = desk.check_in(member)
    assert (refused.status_code, code(refused)) == (409, "no_membership")
    assert desk.check_in(member, override_reason=reason).status_code == 403

    admitted = desk.check_in(member, desk.owner, override_reason=reason)
    assert admitted.status_code == 201, admitted.text
    assert admitted.json()["data"]["visit"]["override_reason"] == reason


@pytest.mark.parametrize("action", ["suspend", "cancel"])
def test_suspended_and_cancelled_memberships_do_not_admit(desk, action):
    member = desk.member()
    url = f"{desk.gym.url}/members/{member}/subscriptions"
    subscription = desk.owner.get(url).json()["data"]["subscriptions"][0]["id"]
    desk.owner.post(f"{url}/{subscription}/{action}", json={"reason": "x"})

    assert code(desk.check_in(member)) == "no_membership"


def test_a_suspended_member_cannot_be_admitted_at_all(desk):
    member = desk.member(sell=False)
    status = f"{desk.gym.url}/members/{member}/status"
    desk.owner.post(status, json={"status": "active"})
    desk.owner.post(status, json={"status": "suspended", "reason": "x"})

    assert code(desk.check_in(member, desk.owner, override_reason="x")) == "member_status"


def test_an_expired_membership_admits_only_within_the_grace_days(desk):
    member = desk.member(sell=False)
    url = f"{desk.gym.url}/members/{member}/subscriptions"
    two_days = desk.new_plan("Two days", duration_value=2)
    body = {"plan_id": two_days, "start_date": str(TODAY - dt.timedelta(days=4))}
    assert desk.owner.post(url, json=body).status_code == 201

    assert code(desk.check_in(member)) == "no_membership"
    policy = {
        "checkout_required": False,
        "duplicate_checkin_window_minutes": 60,
        "allow_checkin_outside_hours": False,
        "membership_grace_days": 3,
        "expiry_reminder_days": 7,
    }
    assert desk.owner.put(f"{desk.gym.url}/policies", json=policy).status_code == 200
    assert desk.check_in(member).status_code == 201


def test_a_plan_limited_to_one_branch_does_not_admit_elsewhere(desk):
    north_only = desk.new_plan("North only", branch_ids=[str(desk.gym.north.id)])
    member = desk.member(plan=north_only)

    refused = desk.check_in(member, desk.owner, branch=desk.gym.south)

    assert code(refused) == "wrong_branch"
    assert desk.check_in(member).status_code == 201


def test_nobody_walks_in_when_the_branch_is_closed(desk):
    member = desk.member()
    holiday = {"date": str(TODAY), "name": "Closed"}
    assert desk.owner.post(f"{desk.gym.url}/holidays", json=holiday).status_code == 201

    assert code(desk.check_in(member)) == "outside_hours"
    assert desk.check_in(member, desk.owner, override_reason="Event").status_code == 201


def test_the_desk_finds_visitors_from_other_branches_only_exactly(desk):
    desk.member()  # M000001, North
    desk.member(branch=desk.gym.south)  # M000002, South
    url = f"{desk.gym.url}/branches/{desk.gym.north.id}/check-in-candidates"

    def names(term):
        return [c["full_name"] for c in desk.desk.get(url, params={"q": term}).json()["data"]]

    assert names("Person") == ["Person 1"]
    assert names("M2") == names("+919000000002") == ["Person 2"]
    assert names("9000000") == ["Person 1"]
    candidate = desk.desk.get(url, params={"q": "M000002"}).json()["data"][0]
    assert (candidate["home_branch"], candidate["allowed"]) == ("South", True)


def test_history_and_daily_counts_match_the_visits(desk, db):
    one, two = desk.member(), desk.member(branch=desk.gym.south)
    yesterday = desk.check_in(one).json()["data"]["visit"]
    age(db, yesterday["id"], days=1)
    desk.check_in(one)
    desk.check_in(two, desk.owner, branch=desk.gym.south)
    mistake = desk.check_in(two).json()["data"]["visit"]
    assert desk.act(mistake, "cancel", reason="Wrong person").status_code == 200

    def read(client, path, **params):
        response = client.get(f"{desk.gym.url}{path}", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    day = read(desk.owner, "/attendance/summary")["data"]
    assert (day["visits"], day["members"], day["not_checked_out"]) == (2, 2, 2)
    assert sorted((b["branch"], b["visits"]) for b in day["by_branch"]) == [
        ("North", 1),
        ("South", 1),
    ]
    assert sum(h["visits"] for h in day["by_hour"]) == 2
    assert [d["visits"] for d in day["last_7_days"]][-2:] == [1, 2]
    stored = db.scalars(select(Visit).where(Visit.cancelled_at.is_(None))).all()
    assert sum(d["visits"] for d in day["last_7_days"]) == len(stored)

    # The receptionist sees North only, the cancelled check-in included.
    assert read(desk.desk, "/attendance/summary")["data"]["visits"] == 1
    assert read(desk.desk, "/visits")["meta"]["total"] == 3
    assert read(desk.owner, "/visits", first=str(TODAY))["meta"]["total"] == 3
    south = str(desk.gym.south.id)
    assert read(desk.owner, "/visits", branch_id=south)["meta"]["total"] == 1
    assert read(desk.desk, f"/members/{one}/visits")["meta"]["total"] == 2


def test_only_seniors_cancel_an_earlier_days_check_in(desk, db):
    visit = desk.check_in(desk.member()).json()["data"]["visit"]
    age(db, visit["id"], days=2)

    assert desk.act(visit, "cancel", reason="x").status_code == 403
    assert desk.act(visit, "cancel", desk.owner, reason="x").status_code == 200
    assert code(desk.act(visit, "cancel", desk.owner, reason="x")) == "visit_cancelled"


def test_other_branches_gyms_and_roles_are_kept_out(desk, sign_in, gym, other_gym):
    member = desk.member(branch=gym.south)
    visit = desk.check_in(member, desk.owner, branch=gym.south).json()["data"]["visit"]

    assert desk.check_in(member, branch=gym.south).status_code == 404
    assert desk.act(visit, "check-out").status_code == 404
    assert desk.desk.get(f"{gym.url}/members/{member}/visits").status_code == 404
    assert desk.check_in(str(uuid.uuid4())).status_code == 404
    trainer = sign_in(gym.email("trainer"))
    assert trainer.get(f"{gym.url}/visits").status_code == 403
    assert desk.check_in(member, trainer).status_code == 403

    stranger = sign_in(other_gym.email("owner"))
    url = f"{other_gym.url}/branches/{other_gym.north.id}/check-ins"
    assert stranger.post(url, json={"member_id": member}).status_code == 404
    assert stranger.post(f"{other_gym.url}/visits/{visit['id']}/check-out").status_code == 404
    assert stranger.get(f"{other_gym.url}/visits").json()["meta"]["total"] == 0


@pytest.fixture
def committed(database):
    yield database
    with database.begin() as connection:
        connection.execute(text("TRUNCATE tenants, users CASCADE"))


def test_two_check_ins_at_the_same_moment_record_one_visit(committed):
    with Session(committed) as session:
        gym = make_gym(session, "race-desk")
        actor = members.Actor(gym.members["owner"].user_id, "Owner")
        plan = MembershipPlan(
            tenant_id=gym.tenant.id,
            name="Monthly",
            duration_value=30,
            duration_unit="days",
            price=1,
        )
        member = Member(
            tenant_id=gym.tenant.id,
            home_branch_id=gym.north.id,
            member_number=1,
            full_name="Racer",
            phone="+919000000001",
            status="active",
            joined_on=TODAY,
        )
        session.add_all([plan, member])
        session.commit()
        memberships.subscribe(
            session, member, actor, plan.id, start_date=None, price=None, is_senior=True
        )
        ids = (gym.tenant.id, gym.north.id, member.id)

    barrier = Barrier(2)

    def arrive(_) -> bool:
        with Session(committed) as session:
            barrier.wait(timeout=10)
            return attendance.check_in(session, *ids, actor)[1]

    with ThreadPoolExecutor(2) as pool:
        duplicates = sorted(pool.map(arrive, range(2)))

    assert duplicates == [False, True]
    with Session(committed) as session:
        assert session.scalar(text("SELECT count(*) FROM visits")) == 1
