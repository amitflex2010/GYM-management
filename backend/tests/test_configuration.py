"""Gym profile, branches, hours, holidays, policies, reference data and logo (Sprint 3)."""

import pytest
from sqlalchemy import select

from app.modules.configuration.models import LookupValue

MONDAY = "2027-01-04"
TUESDAY = "2027-01-05"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100


def week(*intervals) -> dict:
    return {
        "intervals": [{"weekday": d, "opens": o, "closes": c} for d, o, c in intervals],
    }


def holiday(date=MONDAY, name="Holiday", branch=None, **times) -> dict:
    return {"date": date, "name": name, "branch_id": str(branch.id) if branch else None, **times}


@pytest.fixture
def owner(sign_in, gym):
    return sign_in(gym.email("owner"))


def hours(client, gym, branch, date=MONDAY) -> dict:
    response = client.get(f"{gym.url}/branches/{branch.id}/hours", params={"date": date})
    assert response.status_code == 200, response.text
    return response.json()["data"]


# --- gym profile -------------------------------------------------------------------------


def test_owner_updates_the_profile_and_only_sent_fields_change(owner, gym):
    url = f"{gym.url}/profile"
    first = {"timezone": "Asia/Kolkata", "currency": "INR", "country_code": "IN", "city": "Pune"}
    assert owner.patch(url, json=first).status_code == 200

    response = owner.patch(url, json={"name": "Iron House Fitness", "city": None})

    data = response.json()["data"]
    assert data["name"] == "Iron House Fitness"
    assert (data["timezone"], data["currency"], data["city"]) == ("Asia/Kolkata", "INR", None)
    assert data["slug"] == "iron-house"
    assert owner.get(gym.url).json()["data"]["currency"] == "INR"


@pytest.mark.parametrize(
    "change",
    [
        {"timezone": "Mars/Olympus"},
        {"currency": "ZZZ"},
        {"country_code": "XX"},
        {"locale": "english"},
        {"website": "javascript:alert(1)"},
        {"name": None},
        {"currency": None},
        {"slug": "new-slug"},
        {"status": "active"},
    ],
)
def test_invalid_profile_changes_are_rejected(owner, gym, change):
    assert owner.patch(f"{gym.url}/profile", json=change).status_code == 422


def test_admin_reads_the_profile_but_only_the_owner_changes_it(sign_in, gym):
    admin = sign_in(gym.email("admin"))
    receptionist = sign_in(gym.email("receptionist"))

    assert admin.get(f"{gym.url}/profile").status_code == 200
    assert admin.patch(f"{gym.url}/profile", json={"name": "X"}).status_code == 403
    assert receptionist.get(f"{gym.url}/profile").status_code == 403


def test_logo_accepts_images_by_content_only(owner, sign_in, gym):
    url = f"{gym.url}/logo"
    svg = owner.put(url, content=b"<svg onload=alert(1)>", headers={"Content-Type": "image/png"})
    assert svg.json()["error"]["code"] == "unsupported_image"
    large = owner.put(url, content=PNG + b"0" * (512 * 1024))
    assert large.json()["error"]["code"] == "image_too_large"
    assert owner.get(url).status_code == 404

    assert owner.put(url, content=PNG, headers={"Content-Type": "text/html"}).status_code == 204
    served = sign_in(gym.email("member")).get(url)

    assert served.content == PNG
    assert served.headers["content-type"] == "image/png"
    assert served.headers["x-content-type-options"] == "nosniff"
    assert owner.delete(url).status_code == 204
    assert owner.get(url).status_code == 404


# --- branches ----------------------------------------------------------------------------


def test_branch_lifecycle(owner, gym):
    created = owner.post(
        f"{gym.url}/branches",
        json={"name": "East", "code": "EAST", "city": "Pune", "timezone": "Asia/Kolkata"},
    ).json()["data"]
    url = f"{gym.url}/branches/{created['id']}"
    assert (created["status"], created["city"], created["has_own_hours"]) == (
        "active",
        "Pune",
        False,
    )

    changed = owner.patch(url, json={"name": "East Side", "timezone": None}).json()["data"]
    assert (changed["name"], changed["timezone"], changed["code"]) == ("East Side", None, "EAST")
    assert owner.patch(url, json={"code": "NEW"}).status_code == 422
    assert owner.patch(url, json={"status": "inactive"}).status_code == 422
    assert owner.post(f"{url}/deactivate").json()["data"]["status"] == "inactive"
    assert owner.post(f"{url}/activate").json()["data"]["status"] == "active"


def test_new_roles_cannot_be_given_in_an_inactive_branch(owner, gym):
    assert owner.post(f"{gym.url}/branches/{gym.north.id}/deactivate").status_code == 200
    in_north = {"role": "trainer", "branch_id": str(gym.north.id)}

    invite = owner.post(
        f"{gym.url}/users",
        json={"email": "n@example.com", "full_name": "N", "roles": [in_north]},
    )
    moved = owner.put(
        f"{gym.url}/users/{gym.members['admin'].id}/roles", json={"roles": [in_north]}
    )
    # Someone already there keeps the role when their roles are saved again.
    kept = owner.put(
        f"{gym.url}/users/{gym.members['trainer'].id}/roles",
        json={"roles": [in_north, {"role": "member"}]},
    )

    assert invite.json()["error"]["code"] == "branch_inactive"
    assert moved.json()["error"]["code"] == "branch_inactive"
    assert kept.status_code == 200


def test_branch_admin_configures_only_their_own_branch(sign_in, gym):
    client = sign_in(gym.email("north_admin"))
    north = f"{gym.url}/branches/{gym.north.id}"
    south = f"{gym.url}/branches/{gym.south.id}"

    assert client.patch(north, json={"contact_phone": "+91 20 1234"}).status_code == 200
    assert client.put(f"{north}/opening-hours", json=week()).status_code == 200
    assert client.post(f"{gym.url}/holidays", json=holiday(branch=gym.north)).status_code == 201

    assert client.patch(south, json={"name": "X"}).status_code == 404
    assert client.put(f"{south}/opening-hours", json=week()).status_code == 404
    assert client.post(f"{gym.url}/holidays", json=holiday(branch=gym.south)).status_code == 404
    assert client.post(f"{gym.url}/holidays", json=holiday()).status_code == 403
    assert client.put(f"{gym.url}/opening-hours", json=week()).status_code == 403
    assert client.post(f"{north}/deactivate").status_code == 403


@pytest.mark.parametrize("who", ["receptionist", "trainer", "member"])
def test_front_line_roles_can_read_but_not_change(sign_in, gym, who):
    client = sign_in(gym.email(who))
    north = f"{gym.url}/branches/{gym.north.id}"

    for url in (f"{gym.url}/opening-hours", f"{gym.url}/policies", f"{gym.url}/lookups", north):
        assert client.get(url).status_code == 200, url

    assert client.patch(north, json={"name": "X"}).status_code == 403
    assert client.put(f"{north}/opening-hours", json=week()).status_code == 403
    assert client.put(f"{north}/policies", json={}).status_code == 403
    assert client.post(f"{gym.url}/holidays", json=holiday()).status_code == 403
    assert client.post(f"{gym.url}/holidays", json=holiday(branch=gym.north)).status_code == 403
    value = {"code": "x", "label": "X"}
    assert client.post(f"{gym.url}/lookups/payment_method", json=value).status_code == 403


@pytest.mark.parametrize("who", ["owner", "receptionist", "trainer"])
def test_every_role_reads_the_regional_settings_and_nothing_more(sign_in, gym, who):
    response = sign_in(gym.email(who)).get(f"{gym.url}/regional")

    assert response.status_code == 200
    assert set(response.json()["data"]) == {"timezone", "currency", "locale"}


def test_regional_settings_of_another_gym_are_hidden(owner, other_gym):
    assert owner.get(f"{other_gym.url}/regional").status_code == 404


# --- opening hours and holidays ----------------------------------------------------------


def test_branches_follow_the_gym_schedule_until_they_set_their_own(owner, gym):
    north = f"{gym.url}/branches/{gym.north.id}/opening-hours"
    assert hours(owner, gym, gym.north)["source"] == "not_configured"

    split_day = week((0, "06:00", "11:00"), (0, "16:00", "24:00"))
    assert owner.put(f"{gym.url}/opening-hours", json=split_day).status_code == 200

    inherited = hours(owner, gym, gym.north)
    assert inherited["source"] == "gym_schedule"
    assert inherited["intervals"] == [
        {"opens": "06:00", "closes": "11:00"},
        {"opens": "16:00", "closes": "24:00"},
    ]
    assert hours(owner, gym, gym.north, TUESDAY)["is_closed"]

    assert owner.put(north, json=week((0, "08:00", "20:00"))).status_code == 200
    assert hours(owner, gym, gym.north)["source"] == "branch_schedule"
    assert hours(owner, gym, gym.south)["source"] == "gym_schedule"

    assert owner.delete(north).status_code == 204
    assert owner.get(north).json()["data"]["follows_gym"] is True
    assert hours(owner, gym, gym.north)["source"] == "gym_schedule"


def test_a_branch_with_an_empty_schedule_is_closed_not_inherited(owner, gym):
    owner.put(f"{gym.url}/opening-hours", json=week((0, "06:00", "22:00")))
    owner.put(f"{gym.url}/branches/{gym.north.id}/opening-hours", json=week())

    result = hours(owner, gym, gym.north)

    assert (result["source"], result["is_closed"]) == ("branch_schedule", True)


@pytest.mark.parametrize(
    "intervals",
    [
        [(0, "10:00", "09:00")],
        [(0, "10:00", "10:00")],
        [(0, "22:00", "02:00")],
        [(0, "25:00", "26:00")],
        [(0, "09:60", "10:00")],
        [(0, "9:00", "10:00")],
        [(7, "09:00", "10:00")],
        [(0, "06:00", "12:00"), (0, "11:00", "13:00")],
    ],
)
def test_invalid_schedules_change_nothing(owner, gym, intervals):
    url = f"{gym.url}/opening-hours"
    owner.put(url, json=week((0, "06:00", "22:00")))

    response = owner.put(url, json=week(*intervals))

    assert response.status_code in (400, 422)
    assert len(owner.get(url).json()["data"]["intervals"]) == 1


def test_touching_intervals_are_allowed(owner, gym):
    body = week((0, "06:00", "12:00"), (0, "12:00", "13:00"))

    assert owner.put(f"{gym.url}/opening-hours", json=body).status_code == 200


def test_holidays_override_the_schedule_and_branch_beats_gym(owner, gym):
    owner.put(f"{gym.url}/opening-hours", json=week((0, "06:00", "22:00")))
    url = f"{gym.url}/holidays"
    assert owner.post(url, json=holiday(name="Gym closed")).status_code == 201
    special = holiday(name="North half day", branch=gym.north, opens="08:00", closes="12:00")
    branch_one = owner.post(url, json=special).json()["data"]

    north, south = hours(owner, gym, gym.north), hours(owner, gym, gym.south)
    assert (north["source"], north["holiday_name"]) == ("branch_holiday", "North half day")
    assert north["intervals"] == [{"opens": "08:00", "closes": "12:00"}]
    assert (south["source"], south["is_closed"]) == ("gym_holiday", True)

    listed = owner.get(url, params={"branch_id": str(gym.south.id)}).json()["data"]
    assert [h["name"] for h in listed] == ["Gym closed"]
    assert owner.delete(f"{url}/{branch_one['id']}").status_code == 204
    assert hours(owner, gym, gym.north)["source"] == "gym_holiday"


@pytest.mark.parametrize("scope", ["gym", "branch"])
def test_one_holiday_per_date_and_scope(owner, gym, scope):
    body = holiday(branch=gym.north if scope == "branch" else None)
    url = f"{gym.url}/holidays"
    assert owner.post(url, json=body).status_code == 201

    assert owner.post(url, json=body).json()["error"]["code"] == "holiday_exists"


def test_holiday_needs_both_times_or_neither(owner, gym):
    response = owner.post(f"{gym.url}/holidays", json=holiday(opens="08:00"))

    assert response.status_code == 422


# --- operating policies ------------------------------------------------------------------

GYM_POLICY = {
    "checkout_required": True,
    "duplicate_checkin_window_minutes": 30,
    "allow_checkin_outside_hours": False,
    "membership_grace_days": 3,
    "expiry_reminder_days": 10,
}


def test_policies_resolve_from_branch_then_gym_then_default(owner, gym):
    url = f"{gym.url}/policies"
    north = f"{gym.url}/branches/{gym.north.id}/policies"
    defaults = owner.get(url).json()["data"]
    assert (defaults["checkout_required"], defaults["duplicate_checkin_window_minutes"]) == (
        False,
        60,
    )

    assert owner.put(url, json=GYM_POLICY).json()["data"] == GYM_POLICY
    override = owner.put(north, json={"checkout_required": False}).json()["data"]

    assert override["effective"] == GYM_POLICY | {"checkout_required": False}
    assert override["overrides"]["duplicate_checkin_window_minutes"] is None
    south = owner.get(f"{gym.url}/branches/{gym.south.id}/policies").json()["data"]
    assert south["effective"] == GYM_POLICY

    cleared = owner.put(north, json={}).json()["data"]
    assert cleared["effective"] == GYM_POLICY


def test_policy_limits_and_gym_only_rules(owner, gym):
    north = f"{gym.url}/branches/{gym.north.id}/policies"

    assert owner.put(north, json={"membership_grace_days": 5}).status_code == 422
    too_long = GYM_POLICY | {"membership_grace_days": 91}
    assert owner.put(f"{gym.url}/policies", json=too_long).status_code == 422


# --- reference data ----------------------------------------------------------------------


def test_new_gyms_start_with_reference_data(platform_admin, db):
    body = {"name": "N", "slug": "n", "owner": {"email": "o@example.com", "full_name": "O"}}
    tenant_id = platform_admin.post("/api/v1/platform/tenants", json=body).json()["data"]["id"]

    rows = db.scalars(select(LookupValue).where(LookupValue.tenant_id == tenant_id)).all()

    assert {"payment_method", "class_category", "document_type"} <= {r.category for r in rows}
    assert "cash" in {r.code for r in rows}


def test_reference_values_are_added_renamed_and_retired_never_deleted(owner, gym):
    url = f"{gym.url}/lookups/payment_method"
    created = owner.post(url, json={"code": "cheque", "label": "Cheque"}).json()["data"]
    again = owner.post(url, json={"code": "cheque", "label": "Again"})
    assert again.json()["error"]["code"] == "code_taken"
    assert owner.post(url, json={"code": "Not Valid", "label": "X"}).status_code == 422

    second = owner.post(url, json={"code": "another", "label": "Another"}).json()["data"]
    assert (created["sort_order"], second["sort_order"]) == (0, 1)
    assert owner.patch(f"{url}/{second['id']}", json={"is_active": False}).status_code == 200

    one = f"{url}/{created['id']}"
    assert owner.patch(one, json={"code": "other"}).status_code == 422
    assert owner.patch(one, json={"label": "Bank cheque", "is_active": False}).status_code == 200
    assert owner.delete(one).status_code == 405

    listing = f"{gym.url}/lookups"
    assert owner.get(listing, params={"category": "payment_method"}).json()["data"] == []
    everything = owner.get(listing, params={"include_inactive": True}).json()["data"]
    assert [v["label"] for v in everything] == ["Bank cheque", "Another"]
    # The category in the path must match the value.
    wrong = f"{gym.url}/lookups/class_category/{created['id']}"
    assert owner.patch(wrong, json={"label": "X"}).status_code == 404


# --- isolation ---------------------------------------------------------------------------


def test_configuration_of_another_gym_cannot_be_reached(owner, sign_in, gym, other_gym):
    theirs = sign_in(other_gym.email("owner"))
    day = theirs.post(f"{other_gym.url}/holidays", json=holiday()).json()["data"]
    value = theirs.post(
        f"{other_gym.url}/lookups/payment_method", json={"code": "x", "label": "X"}
    ).json()["data"]
    theirs.put(f"{other_gym.url}/logo", content=PNG)

    assert owner.delete(f"{gym.url}/holidays/{day['id']}").status_code == 404
    lookup = f"{gym.url}/lookups/payment_method/{value['id']}"
    assert owner.patch(lookup, json={"label": "Y"}).status_code == 404
    assert owner.get(f"{gym.url}/logo").status_code == 404
    assert owner.get(f"{gym.url}/holidays").json()["data"] == []
    foreign = holiday(branch=other_gym.north)
    assert owner.post(f"{gym.url}/holidays", json=foreign).status_code == 404
    query = {"branch_id": str(other_gym.north.id)}
    assert owner.get(f"{gym.url}/holidays", params=query).status_code == 404
    assert len(theirs.get(f"{other_gym.url}/holidays").json()["data"]) == 1
