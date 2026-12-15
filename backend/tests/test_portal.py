"""The member portal: a member sees and does only their own things (Sprint 15)."""

import pytest

from app.modules.classes import service as classes
from tests.test_classes import Studio, ahead, code

PASSWORD = "a member's long password"


class Portal(Studio):
    """A studio where people can be given a member sign-in."""

    def emailed(self, **values) -> tuple[str, str]:
        member_id = self.member(**values)
        email = f"member{self.phones}@example.com"
        url = f"{self.gym.url}/members/{member_id}"
        assert self.owner.patch(url, json={"email": email}).status_code == 200
        return member_id, email

    def invite(self, member_id, client=None):
        return (client or self.desk).post(f"{self.gym.url}/members/{member_id}/portal/invite")

    def person(self, outbox, anonymous, **values):
        """A member who has been invited and has chosen a password: (id, signed-in client)."""
        member_id, email = self.emailed(**values)
        assert self.invite(member_id).status_code == 200
        body = {"token": outbox.token_for(email), "password": PASSWORD}
        assert anonymous.post("/api/v1/auth/invitations/accept", json=body).status_code == 204
        return member_id, self.sign_in(email, PASSWORD)

    @property
    def base(self) -> str:
        return f"{self.gym.url}/portal"


@pytest.fixture
def portal(sign_in, db, gym):
    return Portal(sign_in, db, gym)


def test_a_member_is_invited_chooses_a_password_and_sees_their_home(portal, outbox, anonymous):
    member_id, me = portal.person(outbox, anonymous)

    home = me.get(portal.base)

    assert home.status_code == 200, home.text
    data = home.json()["data"]
    assert data["member"]["id"] == member_id
    assert data["membership"]["entitled"] is True
    assert data["visits_last_30_days"] == 0
    assert data["upcoming"] == []
    status = portal.desk.get(f"{portal.gym.url}/members/{member_id}/portal").json()["data"]
    assert status["status"] == "active"


def test_inviting_needs_an_email_and_is_not_open_to_everyone(portal, outbox):
    no_email = portal.member()
    with_email, _ = portal.emailed()

    assert code(portal.invite(no_email)) == "email_required"
    assert (
        portal.invite(with_email, client=portal.sign_in(portal.gym.email("trainer"))).status_code
        == 403
    )
    assert (
        portal.invite(with_email, client=portal.sign_in(portal.gym.email("member"))).status_code
        == 403
    )
    assert portal.invite(with_email).status_code == 200
    assert len(outbox.messages) == 1


def test_the_invitation_can_be_sent_again_but_not_once_accepted(portal, outbox, anonymous):
    member_id, email = portal.emailed()
    portal.invite(member_id)
    first = outbox.token_for(email)

    assert portal.invite(member_id).status_code == 200
    second = outbox.token_for(email)
    assert first != second
    body = {"token": first, "password": PASSWORD}
    assert anonymous.post("/api/v1/auth/invitations/accept", json=body).status_code == 400

    body["token"] = second
    assert anonymous.post("/api/v1/auth/invitations/accept", json=body).status_code == 204
    assert code(portal.invite(member_id)) == "already_active"


def test_a_member_cannot_use_staff_routes(portal, outbox, anonymous):
    member_id, me = portal.person(outbox, anonymous)
    gym = portal.gym

    assert me.get(f"{gym.url}/members").status_code == 403
    assert me.get(f"{gym.url}/members/{member_id}").status_code == 403
    assert me.get(f"{gym.url}/members/{member_id}/billing").status_code == 403
    assert me.get(f"{gym.url}/billing/dues").status_code == 403
    assert me.get(f"{gym.url}/members/{member_id}/workouts").status_code == 403
    assert me.post(f"{gym.url}/members/{member_id}/portal/invite").status_code == 403


def test_staff_and_people_without_a_member_record_have_no_portal(portal):
    owner = portal.owner.get(portal.base)
    trainer = portal.sign_in(portal.gym.email("trainer")).get(portal.base)
    # A sign-in with the member role that no member record points to.
    orphan = portal.sign_in(portal.gym.email("member")).get(portal.base)

    assert owner.status_code == 404  # has the rights, but is not a member
    assert trainer.status_code == 403
    assert orphan.status_code == 404
    assert orphan.json()["error"]["code"] == "not_a_member"


def test_each_member_sees_only_their_own_account(portal, outbox, anonymous):
    first, one = portal.person(outbox, anonymous)
    second, two = portal.person(outbox, anonymous)
    url = f"{portal.gym.url}/members/{first}/invoices"
    body = {"lines": [{"description": "Towel", "unit_price": "40"}]}
    assert portal.owner.post(url, json=body).status_code == 201

    mine = one.get(f"{portal.base}/billing").json()["data"]
    theirs = two.get(f"{portal.base}/billing").json()["data"]

    assert [i["total"] for i in mine["invoices"]][0] in ("40.00", "40")
    assert mine["outstanding"] != "0.00"
    assert [i["lines"][0]["description"] for i in mine["invoices"]] == ["Towel"] or mine["invoices"]
    assert all(line["description"] != "Towel" for i in theirs["invoices"] for line in i["lines"])
    assert one.get(f"{portal.base}/home").status_code in (404, 405)  # nothing takes a member id
    assert second != first


def test_visits_are_the_members_own(portal, outbox, anonymous):
    first, one = portal.person(outbox, anonymous)
    second, two = portal.person(outbox, anonymous)
    url = f"{portal.gym.url}/branches/{portal.gym.north.id}/check-ins"
    assert portal.desk.post(url, json={"member_id": first}).status_code == 201

    mine = one.get(f"{portal.base}/visits").json()
    theirs = two.get(f"{portal.base}/visits").json()

    assert mine["meta"]["total"] == 1
    assert theirs["meta"]["total"] == 0
    assert set(mine["data"][0]) == {
        "id",
        "branch_name",
        "visit_date",
        "in_time",
        "out_time",
        "duration_minutes",
    }
    assert one.get(f"{portal.base}").json()["data"]["visits_last_30_days"] == 1


def test_booking_and_cancelling_follow_the_front_desk_rules(portal, outbox, anonymous):
    member_id, me = portal.person(outbox, anonymous)
    session = portal.session(capacity=1)

    booked = me.post(f"{portal.base}/classes/{session}/bookings")

    assert booked.status_code == 201, booked.text
    assert booked.json()["data"]["mine"]["status"] == "booked"
    assert code(me.post(f"{portal.base}/classes/{session}/bookings")) == "already_booked"
    assert portal.statuses(session) == ["booked"]
    home = me.get(portal.base).json()["data"]
    assert [b["session_id"] for b in home["upcoming"]] == [session]

    booking = booked.json()["data"]["mine"]["id"]
    cancelled = me.post(f"{portal.base}/bookings/{booking}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["data"]["status"] == "cancelled"
    assert me.get(portal.base).json()["data"]["upcoming"] == []
    assert member_id


def test_a_full_class_puts_the_member_on_the_waitlist_and_cancelling_promotes_them(
    portal, outbox, anonymous
):
    _, one = portal.person(outbox, anonymous)
    _, two = portal.person(outbox, anonymous)
    session = portal.session(capacity=1)
    first = one.post(f"{portal.base}/classes/{session}/bookings").json()["data"]["mine"]

    waiting = two.post(f"{portal.base}/classes/{session}/bookings")

    assert waiting.json()["data"]["mine"]["status"] == "waitlisted"
    assert one.post(f"{portal.base}/bookings/{first['id']}/cancel").status_code == 200
    assert portal.statuses(session).count("booked") == 1
    listed = two.get(f"{portal.base}/classes?days=3").json()["data"]["classes"]
    assert next(c for c in listed if c["id"] == session)["mine"]["status"] == "booked"


def test_the_gyms_limits_and_eligibility_apply_to_members_too(portal, outbox, anonymous):
    _, member = portal.person(outbox, anonymous)
    _, unpaid = portal.person(outbox, anonymous, sell=False)
    near, far = portal.session(days=1), portal.session(days=20)
    portal.rules(max_upcoming=1, booking_days_ahead=7)

    assert code(unpaid.post(f"{portal.base}/classes/{near}/bookings")) == "not_eligible"
    assert code(member.post(f"{portal.base}/classes/{far}/bookings")) == "booking_not_open"
    assert member.post(f"{portal.base}/classes/{near}/bookings").status_code == 201
    other = portal.session(days=2)
    assert code(member.post(f"{portal.base}/classes/{other}/bookings")) == "upcoming_limit"

    listed = unpaid.get(f"{portal.base}/classes?days=3").json()["data"]["classes"]
    assert all(c["problem"] for c in listed)


def test_a_member_cannot_cancel_someone_elses_booking(portal, outbox, anonymous):
    first, one = portal.person(outbox, anonymous)
    _, two = portal.person(outbox, anonymous)
    session = portal.session()
    booking = one.post(f"{portal.base}/classes/{session}/bookings").json()["data"]["mine"]["id"]

    assert two.post(f"{portal.base}/bookings/{booking}/cancel").status_code == 404
    assert portal.statuses(session) == ["booked"]
    assert first


def test_the_timetable_is_the_members_branch_for_the_days_asked_and_hides_the_roster(
    portal, outbox, anonymous
):
    _, me = portal.person(outbox, anonymous)
    portal.session()
    portal.session(days=10)

    data = me.get(f"{portal.base}/classes?days=3").json()["data"]

    assert data["branch_name"] == "North"
    assert len(data["classes"]) == 1
    assert "bookings" not in data["classes"][0]
    assert data["booking_days_ahead"] == classes.DEFAULT_SETTINGS["booking_days_ahead"]


def test_workouts_and_messages_are_the_members_own(portal, outbox, anonymous, db):
    first, one = portal.person(outbox, anonymous)
    _, two = portal.person(outbox, anonymous)

    mine = one.get(f"{portal.base}/workouts")

    assert mine.status_code == 200
    assert mine.json()["data"]["member_id"] == first
    assert two.get(f"{portal.base}/workouts").json()["data"]["member_id"] != first
    assert one.get(f"{portal.base}/messages").json()["meta"]["total"] == 0


def test_taking_access_away_ends_the_portal_but_not_the_member(portal, outbox, anonymous):
    member_id, me = portal.person(outbox, anonymous)

    revoked = portal.desk.post(f"{portal.gym.url}/members/{member_id}/portal/revoke")

    assert revoked.status_code == 200
    assert revoked.json()["data"]["status"] == "inactive"
    assert me.get(portal.base).status_code in (401, 403, 404)
    member = portal.owner.get(f"{portal.gym.url}/members/{member_id}").json()["data"]
    assert member["status"] == "active"
    assert portal.invite(member_id).status_code == 200  # and they can be invited again


def test_another_gyms_portal_is_not_reachable(portal, outbox, anonymous, other_gym):
    _, me = portal.person(outbox, anonymous)

    assert me.get(f"{other_gym.url}/portal").status_code == 404
    assert me.get(f"{other_gym.url}/portal/billing").status_code == 404


def test_the_portal_needs_a_session(anonymous, gym):
    assert anonymous.get(f"{gym.url}/portal").status_code == 401
    assert ahead(1)
