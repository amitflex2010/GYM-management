"""Plans, subscriptions, date boundaries, state transitions and renewals (Sprint 5)."""

import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError

from app.modules.memberships.models import Freeze, Subscription
from app.modules.memberships.rules import days_remaining, entitlement, period_end, status_on

D = dt.date.fromisoformat
DAY = dt.timedelta(days=1)
TODAY = dt.datetime.now(dt.UTC).date()  # test gyms are on UTC


def ahead(days: int) -> str:
    return str(TODAY + dt.timedelta(days=days))


# --- date rules --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "value", "unit", "end"),
    [
        ("2027-03-05", 1, "months", "2027-04-04"),
        ("2027-01-01", 1, "months", "2027-01-31"),
        ("2027-01-31", 1, "months", "2027-02-28"),
        ("2027-01-29", 1, "months", "2027-02-28"),
        ("2028-01-31", 1, "months", "2028-02-29"),
        ("2028-02-29", 12, "months", "2029-02-28"),
        ("2027-12-15", 1, "months", "2028-01-14"),
        ("2027-03-05", 1, "days", "2027-03-05"),
        ("2027-02-27", 3, "days", "2027-03-01"),
    ],
)
def test_the_last_day_of_a_period(start, value, unit, end):
    assert period_end(D(start), value, unit) == D(end)


def sub(start="2027-03-01", end="2027-03-31", freezes=(), **values) -> Subscription:
    pauses = [Freeze(start_date=D(a), end_date=D(b)) for a, b in freezes]
    return Subscription(start_date=D(start), end_date=D(end), freezes=pauses, **values)


@pytest.mark.parametrize(
    ("today", "status", "remaining"),
    [
        ("2027-02-28", "scheduled", 28),
        ("2027-03-01", "active", 28),
        ("2027-03-10", "frozen", 19),
        ("2027-03-13", "active", 19),
        ("2027-03-31", "active", 1),
        ("2027-04-01", "expired", 0),
    ],
)
def test_status_and_days_left_at_the_boundaries(today, status, remaining):
    subscription = sub(freezes=[("2027-03-10", "2027-03-12")])

    assert status_on(subscription, D(today)) == status
    assert days_remaining(subscription, D(today)) == remaining


def test_entitlement_and_the_grace_period():
    ended = [sub()]

    def allowed(today, grace, status="active"):
        return entitlement(status, ended, D(today), grace)[0]

    assert allowed("2027-03-31", 0)
    assert not allowed("2027-04-01", 0)
    assert allowed("2027-04-03", 3)
    assert not allowed("2027-04-04", 3)
    assert not allowed("2027-03-15", 0, "suspended")
    assert not entitlement("active", [sub(suspended_on=D("2027-03-02"))], D("2027-03-15"), 9)[0]
    assert not entitlement("active", [sub(ended_as="cancelled")], D("2027-03-15"), 9)[0]


# --- helpers -----------------------------------------------------------------------------


@pytest.fixture
def owner(sign_in, gym):
    return sign_in(gym.email("owner"))


@pytest.fixture
def receptionist(sign_in, gym):
    return sign_in(gym.email("receptionist"))


def plan(client, gym, name="Monthly", **values) -> dict:
    body = {"name": name, "duration_value": 30, "duration_unit": "days", "price": "50.00"}
    response = client.post(f"{gym.url}/membership-plans", json=body | values)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def member(client, gym, phone="+919000000001", branch=None, **values) -> str:
    """Returns the member's subscriptions URL."""
    body = {
        "full_name": f"Member {phone[-3:]}",
        "phone": phone,
        "home_branch_id": str((branch or gym.north).id),
    }
    response = client.post(f"{gym.url}/members", json=body | values)
    assert response.status_code == 201, response.text
    return f"{gym.url}/members/{response.json()['data']['id']}/subscriptions"


def buy(client, url, plan_, **values) -> dict:
    response = client.post(url, json={"plan_id": plan_["id"], **values})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def act(client, url, subscription, action, **body):
    return client.post(f"{url}/{subscription['id']}/{action}", json=body or None)


def view(client, url) -> dict:
    return client.get(url).json()["data"]


def code(response) -> str:
    return response.json()["error"]["code"]


# --- plans -------------------------------------------------------------------------------


def test_only_owners_and_admins_define_plans(owner, receptionist, sign_in, gym):
    created = plan(owner, gym, benefits=["Sauna"])
    url = f"{gym.url}/membership-plans"
    body = {"name": "X", "duration_value": 1, "duration_unit": "months", "price": "1"}

    assert receptionist.post(url, json=body).status_code == 403
    assert sign_in(gym.email("north_admin")).post(url, json=body).status_code == 403
    assert [p["name"] for p in receptionist.get(url).json()["data"]] == ["Monthly"]
    assert code(owner.post(url, json=body | {"name": "MONTHLY"})) == "name_taken"

    owner.patch(f"{url}/{created['id']}", json={"is_active": False})
    assert receptionist.get(url).json()["data"] == []
    assert len(owner.get(url, params={"include_inactive": True}).json()["data"]) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"price": "-1"},
        {"price": "1.234"},
        {"duration_value": 0},
        {"duration_value": 61, "duration_unit": "months"},
        {"name": " "},
        {"benefits": [""]},
        {"freeze_days_allowed": -1},
    ],
)
def test_invalid_plans_are_refused(owner, gym, change):
    body = {"name": "X", "duration_value": 1, "duration_unit": "months", "price": "1"}

    assert owner.post(f"{gym.url}/membership-plans", json=body | change).status_code == 422


def test_editing_a_plan_leaves_sold_memberships_alone(owner, gym):
    monthly = plan(owner, gym, benefits=["Sauna"])
    url = member(owner, gym)
    buy(owner, url, monthly)

    changes = {"price": "99", "benefits": [], "duration_value": 1, "duration_unit": "months"}
    owner.patch(f"{gym.url}/membership-plans/{monthly['id']}", json=changes)

    sold = view(owner, url)["subscriptions"][0]
    assert (sold["price"], sold["benefits"], sold["end_date"]) == ("50.00", ["Sauna"], ahead(29))


# --- buying and renewing -----------------------------------------------------------------


def test_buying_starts_today_and_activates_the_member(receptionist, owner, gym):
    url = member(receptionist, gym, status="prospect")

    sold = buy(receptionist, url, plan(owner, gym))

    assert (sold["kind"], sold["status"], sold["days_remaining"]) == ("new", "active", 30)
    assert (sold["start_date"], sold["end_date"], sold["currency"]) == (ahead(0), ahead(29), "USD")
    assert view(receptionist, url)["entitled"]
    member_url = url.removesuffix("/subscriptions")
    assert receptionist.get(member_url).json()["data"]["status"] == "active"
    events = receptionist.get(f"{member_url}/history").json()["data"]
    assert {e["event"] for e in events} == {
        "registered",
        "membership_started",
        "status_changed",
        "invoice_issued",
    }


def test_renewal_queues_behind_the_current_membership_and_keeps_history(owner, gym):
    monthly = plan(owner, gym)
    url = member(owner, gym)
    buy(owner, url, monthly)

    renewal = buy(owner, url, monthly)

    assert (renewal["kind"], renewal["status"]) == ("renewal", "scheduled")
    assert (renewal["start_date"], renewal["end_date"]) == (ahead(30), ahead(59))
    assert len(view(owner, url)["subscriptions"]) == 2


def test_memberships_cannot_overlap(owner, db, gym):
    monthly = plan(owner, gym)
    url = member(owner, gym)
    first = buy(owner, url, monthly)

    response = owner.post(url, json={"plan_id": monthly["id"], "start_date": ahead(29)})
    assert code(response) == "overlapping_subscription"

    # The database refuses it even if the application were to miss it.
    existing = db.get(Subscription, first["id"])
    copy = {c.key: getattr(existing, c.key) for c in Subscription.__table__.columns}
    del copy["id"], copy["created_at"], copy["updated_at"]
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(Subscription(**copy))
        db.flush()
        db.connection().exec_driver_sql("SET CONSTRAINTS ALL IMMEDIATE")


def test_past_dates_and_prices_need_a_senior_role(owner, receptionist, gym):
    monthly = plan(owner, gym)
    url = member(receptionist, gym)

    for change in ({"start_date": ahead(-1)}, {"price": "10"}):
        response = receptionist.post(url, json={"plan_id": monthly["id"], **change})
        assert response.status_code == 403
    old = buy(owner, url, monthly, start_date=ahead(-40), price="10")
    assert (old["status"], old["price"], old["list_price"]) == ("expired", "10.00", "50.00")
    far = owner.post(url, json={"plan_id": monthly["id"], "start_date": ahead(400)})
    assert code(far) == "invalid_start_date"


def test_plan_availability_and_member_status_are_checked(owner, gym, other_gym, sign_in):
    south_only = plan(owner, gym, "South", branch_ids=[str(gym.south.id)])
    retired = plan(owner, gym, "Old")
    owner.patch(f"{gym.url}/membership-plans/{retired['id']}", json={"is_active": False})
    foreign = plan(sign_in(other_gym.email("owner")), other_gym)
    url = member(owner, gym)

    def refused(plan_):
        return code(owner.post(url, json={"plan_id": plan_["id"]}))

    assert refused(south_only) == "plan_not_at_branch"
    assert refused(retired) == "plan_inactive"
    assert refused(foreign) == "not_found"
    body = {"name": "Bad", "duration_value": 1, "duration_unit": "days", "price": "1"}
    bad = owner.post(
        f"{gym.url}/membership-plans", json=body | {"branch_ids": [str(other_gym.north.id)]}
    )
    assert bad.status_code == 404

    status = url.removesuffix("subscriptions") + "status"
    owner.post(status, json={"status": "suspended", "reason": "x"})
    assert refused(plan(owner, gym)) == "member_not_eligible"


# --- freezes, suspension, cancellation and plan changes -----------------------------------


def test_a_freeze_moves_the_end_and_any_queued_renewal(owner, receptionist, gym):
    monthly = plan(owner, gym, freeze_days_allowed=10)
    url = member(receptionist, gym)
    current = buy(receptionist, url, monthly)
    buy(receptionist, url, monthly)

    frozen = act(
        receptionist, url, current, "freeze", start_date=ahead(0), end_date=ahead(6)
    ).json()["data"]

    assert (frozen["status"], frozen["end_date"], frozen["sold_end_date"]) == (
        "frozen",
        ahead(36),
        ahead(29),
    )
    renewal = view(receptionist, url)["subscriptions"][0]
    assert (renewal["start_date"], renewal["end_date"]) == (ahead(37), ahead(66))
    assert not view(receptionist, url)["entitled"]

    # Ending it on its first day gives all the days back.
    thawed = act(receptionist, url, current, "unfreeze").json()["data"]
    assert (thawed["status"], thawed["end_date"]) == ("active", ahead(29))
    assert view(receptionist, url)["subscriptions"][0]["start_date"] == ahead(30)


def test_freeze_limits(owner, gym):
    url = member(owner, gym)
    current = buy(owner, url, plan(owner, gym, freeze_days_allowed=5))

    def freeze(first, last):
        return act(owner, url, current, "freeze", start_date=ahead(first), end_date=ahead(last))

    assert code(freeze(-1, 1)) == "invalid_freeze"
    assert code(freeze(3, 2)) == "invalid_freeze"
    assert code(freeze(28, 31)) == "invalid_freeze"
    assert code(freeze(1, 6)) == "freeze_limit"
    assert freeze(1, 5).status_code == 200
    assert code(freeze(8, 8)) == "freeze_exists"


def test_suspend_resume_and_cancel(owner, receptionist, gym):
    url = member(receptionist, gym)
    current = buy(receptionist, url, plan(owner, gym))

    for action, body in [("suspend", {"reason": "x"}), ("cancel", {"reason": "x"})]:
        assert act(receptionist, url, current, action, **body).status_code == 403
    assert act(owner, url, current, "suspend").status_code == 422  # a reason is required

    suspended = act(owner, url, current, "suspend", reason="Unpaid").json()["data"]
    assert (suspended["status"], suspended["end_date"]) == ("suspended", ahead(29))
    assert not view(owner, url)["entitled"]
    assert act(owner, url, current, "resume").json()["data"]["status"] == "active"
    assert code(act(owner, url, current, "resume")) == "invalid_transition"

    cancelled = act(owner, url, current, "cancel", reason="Moved away").json()["data"]
    assert (cancelled["status"], cancelled["days_remaining"]) == ("cancelled", 0)
    assert not view(owner, url)["entitled"]
    for action, body in [("cancel", {"reason": "x"}), ("suspend", {"reason": "x"})]:
        assert code(act(owner, url, current, action, **body)) == "invalid_transition"
    # The cancelled period no longer blocks a new one.
    assert buy(owner, url, plan(owner, gym, "Again"))["start_date"] == ahead(0)


def test_extension_reaches_expired_memberships(owner, receptionist, gym):
    url = member(owner, gym)
    lapsed = buy(owner, url, plan(owner, gym), start_date=ahead(-30))
    assert lapsed["status"] == "expired"

    assert act(receptionist, url, lapsed, "extend", days=5, reason="x").status_code == 403
    extended = act(owner, url, lapsed, "extend", days=5, reason="Gym closed").json()["data"]

    assert (extended["status"], extended["end_date"]) == ("active", ahead(4))


def test_an_old_membership_cannot_be_extended_over_a_newer_one(owner, gym):
    monthly = plan(owner, gym)
    url = member(owner, gym)
    old = buy(owner, url, monthly, start_date=ahead(-60))
    current = buy(owner, url, monthly, start_date=ahead(0))

    assert code(act(owner, url, old, "extend", days=5, reason="x")) == "superseded"
    assert view(owner, url)["subscriptions"][0]["start_date"] == current["start_date"]


def test_changing_plan_keeps_the_old_one_as_history(owner, receptionist, gym):
    basic = plan(owner, gym)
    premium = plan(owner, gym, "Premium", price="90")
    url = member(receptionist, gym)
    current = buy(receptionist, url, basic)
    queued = buy(receptionist, url, basic)

    blocked = act(receptionist, url, current, "change", plan_id=premium["id"])
    assert code(blocked) == "renewal_queued"
    act(owner, url, queued, "cancel", reason="Upgrading")
    assert code(act(receptionist, url, current, "change", plan_id=basic["id"])) == "same_plan"

    changed = act(receptionist, url, current, "change", plan_id=premium["id"])

    assert changed.status_code == 201, changed.text
    assert (changed.json()["data"]["kind"], changed.json()["data"]["price"]) == ("change", "90.00")
    statuses = {s["plan_name"]: s["status"] for s in view(owner, url)["subscriptions"][::-1]}
    assert statuses["Premium"] == "active"
    assert [s["status"] for s in view(owner, url)["subscriptions"]].count("changed") == 1


# --- renewals, grace and boundaries -------------------------------------------------------


def test_renewal_lists(owner, receptionist, gym):
    monthly = plan(owner, gym)

    def names(client, **params):
        response = client.get(f"{gym.url}/renewals", params=params)
        assert response.status_code == 200, response.text
        return [r["full_name"] for r in response.json()["data"]]

    ending = member(owner, gym, "+919000000101")
    buy(owner, ending, monthly, start_date=ahead(-25))  # 4 days left
    renewed = member(owner, gym, "+919000000102")
    buy(owner, renewed, monthly, start_date=ahead(-25))
    buy(owner, renewed, monthly)
    lapsed = member(owner, gym, "+919000000103")
    buy(owner, lapsed, monthly, start_date=ahead(-32))  # ended 3 days ago
    south = member(owner, gym, "+919000000104", branch=gym.south)
    buy(owner, south, monthly, start_date=ahead(-25))

    assert names(owner, days=7) == ["Member 101", "Member 104"]
    assert names(owner, days=3) == []
    assert names(owner, view="overdue") == ["Member 103"]
    assert names(owner, view="overdue", days=2) == []
    assert names(receptionist, days=7) == ["Member 101"]  # own branch only
    assert names(owner, days=7, branch_id=str(gym.south.id)) == ["Member 104"]


def test_grace_days_come_from_the_policy(owner, gym):
    url = member(owner, gym)
    buy(owner, url, plan(owner, gym), start_date=ahead(-31))  # ended 2 days ago
    assert not view(owner, url)["entitled"]

    owner.put(
        f"{gym.url}/policies",
        json={
            "checkout_required": False,
            "duplicate_checkin_window_minutes": 60,
            "allow_checkin_outside_hours": False,
            "membership_grace_days": 2,
            "expiry_reminder_days": 7,
        },
    )

    assert view(owner, url)["entitled"]


def test_a_member_with_a_membership_cannot_be_archived(owner, gym):
    url = member(owner, gym)
    current = buy(owner, url, plan(owner, gym))
    status = url.removesuffix("subscriptions") + "status"
    owner.post(status, json={"status": "inactive"})

    assert code(owner.post(status, json={"status": "archived"})) == "membership_open"
    act(owner, url, current, "cancel", reason="x")
    assert owner.post(status, json={"status": "archived"}).status_code == 200


def test_other_branches_gyms_and_roles_are_kept_out(owner, receptionist, sign_in, gym, other_gym):
    monthly = plan(owner, gym)
    south = member(owner, gym, branch=gym.south)
    current = buy(owner, south, monthly)

    assert receptionist.get(south).status_code == 404
    assert receptionist.post(south, json={"plan_id": monthly["id"]}).status_code == 404
    assert sign_in(gym.email("trainer")).get(south).status_code == 403
    assert sign_in(other_gym.email("owner")).get(south).status_code == 404
    # A subscription id only works under the member it belongs to.
    north = member(owner, gym, "+919000000002")
    assert act(owner, north, current, "cancel", reason="x").status_code == 404
