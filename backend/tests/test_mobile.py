"""The members' phone app: gate tags, phone sign-in, and the tap that checks a member in."""

import datetime as dt

import pytest
from sqlalchemy import select

from app.modules.attendance.models import Visit
from app.modules.mobile import service
from app.modules.mobile.models import AppToken
from app.modules.tenants import service as tenants
from tests.security_fixtures import PASSWORD as STAFF_PASSWORD
from tests.test_portal import PASSWORD, Portal


@pytest.fixture
def portal(sign_in, db, gym):
    return Portal(sign_in, db, gym)


@pytest.fixture(autouse=True)
def _fresh_limits():
    service._taps.clear()


def make_tag(portal, branch=None, client=None, name="Front door"):
    url = f"{portal.gym.url}/branches/{(branch or portal.gym.north).id}/gate-tags"
    return (client or portal.owner).post(url, json={"name": name})


def code_of(portal, **values) -> str:
    response = make_tag(portal, **values)
    assert response.status_code == 201, response.text
    link = response.json()["data"]["link"]
    assert link.startswith("gymflow://tap?c=gft_")
    return link.split("c=")[1]


def phone(anonymous, email, password=PASSWORD, device="Pixel"):
    response = anonymous.post(
        "/api/v1/auth/app-sign-in",
        json={"email": email, "password": password, "device_name": device},
    )
    return response


class Phone:
    def __init__(self, anonymous, token):
        self.client, self.headers = anonymous, {"Authorization": f"Bearer {token}"}

    def tap(self, code, **more):
        body = {"code": code, **more}
        return self.client.post("/api/v1/app/check-in", json=body, headers=self.headers)

    def get(self, path):
        return self.client.get(f"/api/v1{path}", headers=self.headers)


@pytest.fixture
def member(portal, outbox, anonymous):
    """A member with a membership, signed in on a phone: (the phone, the member's id, the email)."""
    member_id, _ = portal.person(outbox, anonymous)
    email = f"member{portal.phones}@example.com"
    signed = phone(anonymous, email)
    assert signed.status_code == 200, signed.text
    return Phone(anonymous, signed.json()["data"]["token"]), member_id, email


def visits(db):
    return db.scalars(select(Visit)).all()


def test_a_tap_checks_the_member_in_once_and_a_repeat_changes_nothing(portal, member, db):
    tap, member_id, _ = member
    code = code_of(portal)

    first = tap.tap(code)

    assert first.status_code == 200, first.text
    done = first.json()["data"]
    assert (done["result"], done["first_name"], done["branch"]) == (
        "checked_in",
        "Person",
        portal.gym.north.name,
    )
    assert len(done["time"]) == 5 and done["reason"] is None
    [visit] = visits(db)
    assert (str(visit.member_id), visit.source) == (member_id, "nfc")
    assert tap.tap(code).json()["data"]["result"] == "already_checked_in"
    assert len(visits(db)) == 1


def test_signing_in_follows_the_web_rules_and_sets_no_cookie(portal, member, anonymous):
    _, _, email = member
    wrong = phone(anonymous, email, "not the password")
    assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "invalid_credentials"
    good = phone(anonymous, email)
    assert good.status_code == 200 and "set-cookie" not in good.headers
    me = Phone(anonymous, good.json()["data"]["token"]).get("/app/me")
    assert me.status_code == 200 and me.json()["data"]["gyms"][0]["gym"] == portal.gym.tenant.name


def test_a_phone_token_reaches_nothing_but_the_phone_routes(portal, member, anonymous):
    tap, _, _ = member
    assert tap.get(f"/tenants/{portal.gym.tenant.id}/portal").status_code == 401
    assert anonymous.get("/api/v1/app/me").status_code == 401
    assert (
        anonymous.get("/api/v1/app/me", headers={"Authorization": "Bearer gma_nope"}).status_code
        == 401
    )


def test_a_web_session_is_not_a_phone_token(portal, outbox, anonymous):
    _, web = portal.person(outbox, anonymous)
    assert web.get("/api/v1/app/me").status_code == 401


def test_unknown_retired_and_foreign_tags_look_the_same(portal, member):
    tap, _, _ = member
    code = code_of(portal)
    tag_id = portal.owner.get(f"{portal.gym.url}/branches/{portal.gym.north.id}/gate-tags").json()[
        "data"
    ][0]["id"]

    retire = portal.owner.post(
        f"{portal.gym.url}/branches/{portal.gym.north.id}/gate-tags/{tag_id}/retire"
    )
    assert retire.status_code == 200 and retire.json()["data"]["retired_at"]

    for bad in (code, "gft_" + "x" * 30, "not-a-tag-at-all"):
        response = tap.tap(bad)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "unknown_tag"


def test_a_member_whose_membership_has_ended_is_turned_away_with_the_reason(
    portal, outbox, anonymous, db
):
    member_id, _ = portal.person(outbox, anonymous, sell=False)
    short = {"name": "Two days", "duration_value": 2, "duration_unit": "days", "price": "10"}
    plan = portal.owner.post(f"{portal.gym.url}/membership-plans", json=short).json()["data"]["id"]
    started = dt.date.today() - dt.timedelta(days=30)
    sale = {"plan_id": plan, "start_date": str(started)}
    url = f"{portal.gym.url}/members/{member_id}/subscriptions"
    assert portal.owner.post(url, json=sale).status_code == 201
    email = f"member{portal.phones}@example.com"
    tap = Phone(anonymous, phone(anonymous, email).json()["data"]["token"])

    response = tap.tap(code_of(portal))

    assert response.status_code == 200
    refused = response.json()["data"]
    assert refused["result"] == "refused" and refused["reason"] and refused["code"]
    assert visits(db) == []


def test_a_branch_that_is_not_active_turns_the_member_away(portal, member, db):
    tap, _, _ = member
    code = code_of(portal, branch=portal.gym.south)
    tenants.update_branch(db, portal.gym.tenant.id, portal.gym.south.id, {"status": "inactive"})
    db.commit()

    done = tap.tap(code).json()["data"]

    assert done["result"] == "refused" and done["code"] == "branch_inactive"
    assert visits(db) == []


def test_someone_without_a_member_record_cannot_tap(portal, anonymous):
    owner = phone(anonymous, portal.gym.email("owner"), STAFF_PASSWORD)
    assert owner.status_code == 200, owner.text
    tap = Phone(anonymous, owner.json()["data"]["token"])
    assert tap.tap(code_of(portal)).status_code in (403, 404)


def test_signing_out_or_changing_the_password_ends_the_phone(portal, outbox, anonymous):
    _, web = portal.person(outbox, anonymous)
    email = f"member{portal.phones}@example.com"
    one = Phone(anonymous, phone(anonymous, email).json()["data"]["token"])
    two = Phone(anonymous, phone(anonymous, email, device="Tablet").json()["data"]["token"])
    code = code_of(portal)
    assert one.tap(code).status_code == 200

    assert anonymous.post("/api/v1/app/sign-out", headers=one.headers).status_code == 204
    assert one.tap(code).status_code == 401

    changed = web.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "A different long password 42"},
    )
    assert changed.status_code == 204
    assert two.tap(code).status_code == 401


def test_the_oldest_phone_makes_room_after_five(portal, outbox, anonymous, db):
    portal.person(outbox, anonymous)
    email = f"member{portal.phones}@example.com"
    first = phone(anonymous, email, device="one").json()["data"]["token"]
    for n in range(service.MAX_PHONES):
        assert phone(anonymous, email, device=f"d{n}").status_code == 200
    assert Phone(anonymous, first).get("/app/me").status_code == 401
    open_ones = db.scalars(select(AppToken).where(AppToken.revoked_at.is_(None))).all()
    assert len(open_ones) == service.MAX_PHONES


def test_taps_are_rate_limited_per_phone(portal, member, monkeypatch):
    tap, _, _ = member
    monkeypatch.setattr(service, "TAPS_PER_MINUTE_PER_PHONE", 2)
    code = code_of(portal)
    assert [tap.tap(code).status_code for _ in range(3)] == [200, 200, 409]


def test_only_those_who_configure_a_branch_manage_its_tags(portal, member):
    tap, _, _ = member
    assert make_tag(portal, client=portal.desk).status_code == 403  # front desk
    assert make_tag(portal, client=portal.sign_in(portal.gym.email("trainer"))).status_code == 403
    assert make_tag(portal, client=portal.sign_in(portal.gym.email("member"))).status_code == 403
    admin = portal.sign_in(portal.gym.email("admin"))
    assert make_tag(portal, client=admin).status_code == 201
    for n in range(service.MAX_TAGS_PER_BRANCH - 1):
        assert make_tag(portal, client=admin, name=f"Gate {n}").status_code == 201
    assert make_tag(portal, client=admin, name="one too many").status_code == 409
    listed = admin.get(f"{portal.gym.url}/branches/{portal.gym.north.id}/gate-tags").json()["data"]
    assert len(listed) == service.MAX_TAGS_PER_BRANCH
    assert all("link" not in tag and "code" not in str(tag).lower() for tag in listed)


def test_a_scanned_qr_is_recorded_as_a_qr_visit(portal, member, db):
    tap, _, _ = member
    code = code_of(portal)

    assert tap.tap(code, via="qr").json()["data"]["result"] == "checked_in"

    [visit] = visits(db)
    assert visit.source == "qr"
    assert tap.tap(code, via="bluetooth").status_code == 422
