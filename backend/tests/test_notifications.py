"""Reminders: who gets what, once; retries; tenant boundaries; the scheduler's key."""

import datetime as dt
import smtplib

import pytest
from sqlalchemy import select

from app.api.v1.notifications import get_sender
from app.core.config import get_settings
from app.modules.notifications import service
from app.modules.notifications.models import Kind, Notification
from app.modules.tenants.models import Tenant

KEY = "k" * 40
TODAY = dt.datetime.now(dt.UTC).date()


class Mail:
    def __init__(self):
        self.sent, self.fail = [], None

    def __call__(self, to, subject, body):
        if self.fail:
            raise self.fail
        self.sent.append((to, subject, body))


@pytest.fixture
def clock(monkeypatch):
    """Noon today in UTC, which the test gyms keep, movable by the test."""
    state = {"now": dt.datetime.combine(TODAY, dt.time(12), dt.UTC)}
    monkeypatch.setattr(service, "now", lambda: state["now"])
    return state


@pytest.fixture
def mail():
    return Mail()


@pytest.fixture
def scheduler(api_app, anonymous, mail, clock, monkeypatch):
    monkeypatch.setattr(get_settings(), "automation_key", type(get_settings().db_password)(KEY))
    api_app.dependency_overrides[get_sender] = lambda: mail

    def run(kind: Kind) -> dict:
        response = anonymous.post(
            "/api/v1/automation/run",
            json={"kind": kind},
            headers={"Authorization": f"Bearer {KEY}"},
        )
        assert response.status_code == 200, response.text
        return response.json()["data"]

    return run


class Desk:
    def __init__(self, gym, sign_in, **settings):
        self.gym, self.owner = gym, sign_in(gym.email("owner"))
        self.url = gym.url
        self.configure(**settings)

    def configure(self, **changes):
        url = f"{self.url}/notification-settings"
        values = self.owner.get(url).json()["data"]
        values = {k: values[k] for k in service.DEFAULTS} | changes
        assert self.owner.put(url, json=values).status_code == 200

    def post(self, path, body):
        response = self.owner.post(f"{self.url}{path}", json=body)
        assert response.status_code in (200, 201), response.text
        return response.json()["data"]

    def member(self, name="Asha Rao", phone="+919000000001", email="asha@example.com", days=5):
        """An active member whose unpaid membership has `days` days left after today."""
        body = {
            "full_name": name,
            "phone": phone,
            "email": email,
            "home_branch_id": str(self.gym.north.id),
            "status": "active",
        }
        member = self.post("/members", body)["id"]
        plan = {
            "name": f"Pass {phone}",
            "duration_value": days + 1,
            "duration_unit": "days",
            "price": "100",
        }
        plan_id = self.post("/membership-plans", plan)["id"]
        self.post(f"/members/{member}/subscriptions", {"plan_id": plan_id})
        return member

    def listed(self) -> list[dict]:
        return self.owner.get(f"{self.url}/notifications").json()["data"]


@pytest.fixture
def desk(gym, sign_in, clock):
    return Desk(gym, sign_in, membership_expiry=True)


def test_nothing_is_sent_until_a_gym_switches_it_on(gym, sign_in, scheduler, mail):
    Desk(gym, sign_in).member()

    for kind in Kind:
        assert scheduler(kind)["queued"] == 0
    assert mail.sent == []


def test_an_expiry_reminder_goes_once_per_point(desk, scheduler, mail, clock):
    desk.member()

    assert scheduler(Kind.MEMBERSHIP_EXPIRY)["sent"] == 1
    assert scheduler(Kind.MEMBERSHIP_EXPIRY) | {"kind": 0} == {
        "kind": 0,
        "queued": 0,
        "sent": 0,
        "failed": 0,
        "cancelled": 0,
    }
    to, subject, body = mail.sent[0]
    assert (to, subject) == ("asha@example.com", "Iron-House: your membership is ending")
    assert "Hello Asha Rao" in body
    assert [n["status"] for n in desk.listed()] == ["sent"]


def test_who_is_left_out(desk, scheduler, mail):
    desk.member("No Email", "+919000000002", email=None)
    far = desk.member("Far Off", "+919000000003", email="far@example.com", days=40)
    quiet = desk.member("Quiet One", "+919000000004", email="quiet@example.com")
    renewed = desk.member("Renewed", "+919000000005", email="renewed@example.com")
    url = f"{desk.url}/members/{quiet}/reminders"
    assert desk.owner.put(url, json={"enabled": False}).status_code == 200
    plan = desk.owner.get(f"{desk.url}/membership-plans").json()["data"][0]["id"]
    desk.post(f"/members/{renewed}/subscriptions", {"plan_id": plan})

    assert scheduler(Kind.MEMBERSHIP_EXPIRY)["queued"] == 0
    assert mail.sent == [] and far


def test_nobody_is_written_to_at_night(desk, scheduler, mail, clock):
    desk.member()
    clock["now"] = clock["now"].replace(hour=3)

    assert scheduler(Kind.MEMBERSHIP_EXPIRY)["queued"] == 0
    assert mail.sent == []


def test_a_failure_is_retried_later_and_then_given_up(desk, scheduler, mail, clock):
    desk.member()
    mail.fail = smtplib.SMTPServerDisconnected("asha@example.com")

    assert scheduler(Kind.MEMBERSHIP_EXPIRY)["failed"] == 1
    assert scheduler(Kind.MEMBERSHIP_EXPIRY)["failed"] == 0  # not before its retry time
    for minutes in (6, 16, 61, 241):
        clock["now"] += dt.timedelta(minutes=minutes)
        assert scheduler(Kind.MEMBERSHIP_EXPIRY)["failed"] == 1
    [row] = desk.listed()
    assert (row["status"], row["attempts"], row["error_code"]) == (
        "failed",
        5,
        "SMTPServerDisconnected",
    )

    mail.fail = None
    assert desk.owner.post(f"{desk.url}/notifications/{row['id']}/retry").status_code == 204
    assert scheduler(Kind.MEMBERSHIP_EXPIRY)["sent"] == 1
    assert desk.owner.post(f"{desk.url}/notifications/{row['id']}/retry").status_code == 409


def test_a_reminder_that_stopped_being_due_is_not_sent(desk, scheduler, mail, clock):
    member = desk.member()
    mail.fail = smtplib.SMTPServerDisconnected()
    scheduler(Kind.MEMBERSHIP_EXPIRY)
    desk.owner.put(f"{desk.url}/members/{member}/reminders", json={"enabled": False})
    mail.fail = None
    clock["now"] += dt.timedelta(minutes=6)

    assert scheduler(Kind.MEMBERSHIP_EXPIRY)["cancelled"] == 1
    assert mail.sent == []


def test_a_message_left_half_sent_is_reported_not_resent(desk, scheduler, mail, clock, db):
    desk.member()
    mail.fail = smtplib.SMTPServerDisconnected()
    scheduler(Kind.MEMBERSHIP_EXPIRY)
    row = db.scalars(select(Notification)).one()
    row.status, row.updated_at = "sending", clock["now"] - dt.timedelta(hours=1)
    db.commit()
    mail.fail = None

    scheduler(Kind.MEMBERSHIP_EXPIRY)

    assert mail.sent == []
    assert [(n["status"], n["error_code"]) for n in desk.listed()] == [("failed", "interrupted")]


def test_payment_reminders_wait_then_repeat(gym, sign_in, scheduler, mail, clock):
    desk = Desk(gym, sign_in, payment_due=True, payment_grace_days=0, payment_repeat_days=7)
    member = desk.member()

    assert scheduler(Kind.PAYMENT_DUE)["sent"] == 1
    assert "100.00 unpaid" in mail.sent[0][2]
    assert scheduler(Kind.PAYMENT_DUE)["sent"] == 0

    cash = desk.post("/lookups/payment_method", {"code": "cash", "label": "Cash"})["id"]
    desk.post(f"/members/{member}/payments", {"amount": "100", "method_id": cash})
    assert scheduler(Kind.PAYMENT_DUE)["queued"] == 0


def test_class_reminder_promotion_and_cancellation(gym, sign_in, scheduler, mail, db):
    desk = Desk(gym, sign_in, class_updates=True)
    first = desk.member()
    second = desk.member("Bo Lin", "+919000000006", email="bo@example.com")
    yoga = desk.post("/class-types", {"name": "Yoga", "duration_minutes": 60, "capacity": 1})
    session = desk.post(
        f"/branches/{gym.north.id}/class-sessions",
        {
            "class_type_id": yoga["id"],
            "trainer_id": str(gym.members["trainer"].id),
            "date": str(TODAY + dt.timedelta(days=1)),
            "starts": "10:00",
        },
    )["created"][0]["id"]
    roster = desk.post(f"/class-sessions/{session}/bookings", {"member_id": first})
    booking = roster["bookings"][0]["id"]
    desk.post(f"/class-sessions/{session}/bookings", {"member_id": second})

    assert scheduler(Kind.CLASS)["sent"] == 1
    assert "booked into Yoga at North" in mail.sent[0][2]

    desk.post(f"/bookings/{booking}/cancel", {"reason": "x"})
    mail.sent.clear()
    scheduler(Kind.CLASS)
    assert {to for to, _, _ in mail.sent} == {"bo@example.com"}
    assert len(mail.sent) == 2  # the freed place, and the reminder

    desk.post(f"/class-sessions/{session}/cancel", {"reason": "Trainer is ill"})
    mail.sent.clear()
    assert scheduler(Kind.CLASS)["sent"] == 1
    assert "has been cancelled" in mail.sent[0][2]


def test_each_gym_reaches_only_its_own_members(desk, other_gym, sign_in, scheduler, mail, db):
    desk.member()
    other = Desk(other_gym, sign_in, membership_expiry=True)
    other.member("Other Person", "+919000000007", email="other@example.com")

    assert scheduler(Kind.MEMBERSHIP_EXPIRY)["sent"] == 2

    assert {(to, subject.split(":")[0]) for to, subject, _ in mail.sent} == {
        ("asha@example.com", "Iron-House"),
        ("other@example.com", "Other-Gym"),
    }
    assert [n["member_name"] for n in other.listed()] == ["Other Person"]
    theirs = other.listed()[0]["id"]
    assert desk.owner.post(f"{desk.url}/notifications/{theirs}/retry").status_code == 404

    db.get_one(Tenant, other_gym.tenant.id).status = "suspended"
    db.commit()
    mail.sent.clear()
    assert scheduler(Kind.MEMBERSHIP_EXPIRY)["queued"] == 0


def test_only_the_scheduler_key_runs_reminders(api_app, anonymous, sign_in, gym, monkeypatch):
    def run(**headers):
        return anonymous.post("/api/v1/automation/run", json={"kind": "class"}, headers=headers)

    assert run().status_code == 401
    assert run(Authorization="Bearer ").status_code == 401  # no key configured
    secret = type(get_settings().db_password)
    monkeypatch.setattr(get_settings(), "automation_key", secret("short"))
    assert run(Authorization="Bearer short").status_code == 401
    monkeypatch.setattr(get_settings(), "automation_key", secret(KEY))
    assert run(Authorization="Bearer " + "x" * 40).status_code == 401
    owner = sign_in(gym.email("owner"))
    assert owner.post("/api/v1/automation/run", json={"kind": "class"}).status_code == 401
    response = run(Authorization=f"Bearer {KEY}")
    assert response.json()["error"]["code"] == "email_not_configured"


def test_only_owners_and_admins_manage_reminders(desk, sign_in, gym):
    for who in ("receptionist", "trainer", "north_admin", "member"):
        client = sign_in(gym.email(who))
        assert client.get(f"{desk.url}/notification-settings").status_code == 403, who
        assert client.get(f"{desk.url}/notifications").status_code == 403, who
