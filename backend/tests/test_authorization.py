"""Tenant isolation, branch boundaries and the role matrix."""

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.modules.access.models import RoleAssignment, TenantMembership

ROLES = ["owner", "admin", "north_admin", "receptionist", "trainer", "member"]

# Every route that needs no session. Anything else must demand one.
PUBLIC = {
    "/api/v1/meta",
    "/api/v1/auth/login",
    "/api/v1/auth/app-sign-in",  # the phone app's login; its other routes need its token
    "/api/v1/auth/password-reset/request",
    "/api/v1/auth/password-reset/confirm",
    "/api/v1/auth/invitations/accept",
    # Not for people: it takes the scheduler's key (see test_notifications).
    "/api/v1/automation/run",
    "/health/live",
    "/health/ready",
}


def operations(app):
    """(method, path template) for every route in the API."""
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            yield method.upper(), path


def fill(path: str, **ids) -> str:
    path = path.replace("{category}", "payment_method")
    for name in (
        "tenant_id",
        "branch_id",
        "user_id",
        "holiday_id",
        "value_id",
        "member_id",
        "document_id",
        "plan_id",
        "subscription_id",
        "invoice_id",
        "payment_id",
        "visit_id",
        "class_type_id",
        "session_id",
        "booking_id",
        "exercise_id",
        "workout_plan_id",
        "log_id",
        "measurement_id",
        "token_id",
        "conversation_id",
        "notification_id",
    ):
        path = path.replace(f"{{{name}}}", str(ids.get(name, uuid.uuid4())))
    return path


def a_body(gym) -> dict[tuple[str, str], dict]:
    """Valid bodies for the writes inside a gym, so a refusal is not just a validation error."""
    roles = [{"role": "receptionist"}]
    plan = {"name": "X", "duration_value": 1, "duration_unit": "days", "price": "1"}
    one = "/members/{member_id}/subscriptions/{subscription_id}"
    return {
        ("POST", "/branches"): {"name": "East", "code": "EAST"},
        ("POST", "/membership-plans"): plan,
        ("POST", "/branches/{branch_id}/check-ins"): {"member_id": str(uuid.uuid4())},
        ("POST", "/visits/{visit_id}/cancel"): {"reason": "x"},
        ("PUT", "/staff/{user_id}"): {},
        ("PUT", "/staff/{user_id}/shifts"): {"shifts": []},
        ("PUT", "/members/{member_id}/trainer"): {"trainer_id": str(uuid.uuid4())},
        ("POST", "/members/{member_id}/trainer/end"): {"reason": "x"},
        ("PUT", "/classes/settings"): {
            "booking_days_ahead": 1,
            "cancel_cutoff_minutes": 1,
            "max_upcoming": 1,
            "max_per_day": 1,
            "waitlist_size": 1,
        },
        ("POST", "/class-types"): {"name": "X", "duration_minutes": 30, "capacity": 1},
        ("PATCH", "/class-types/{class_type_id}"): {"name": "Y"},
        ("POST", "/branches/{branch_id}/class-sessions"): {
            "class_type_id": str(uuid.uuid4()),
            "trainer_id": str(uuid.uuid4()),
            "date": "2027-01-01",
            "starts": "10:00",
        },
        ("PATCH", "/class-sessions/{session_id}"): {"capacity": 1},
        ("POST", "/class-sessions/{session_id}/cancel"): {"reason": "x"},
        ("POST", "/class-sessions/{session_id}/bookings"): {"member_id": str(uuid.uuid4())},
        ("POST", "/bookings/{booking_id}/attendance"): {"status": "attended"},
        ("POST", "/exercises"): {"name": "X"},
        ("PATCH", "/exercises/{exercise_id}"): {"name": "Y"},
        ("POST", "/workout-plans"): {
            "name": "X",
            "days": [{"name": "A", "items": [{"exercise_id": str(uuid.uuid4())}]}],
        },
        ("PUT", "/workout-plans/{workout_plan_id}"): {
            "name": "X",
            "days": [{"name": "A", "items": [{"exercise_id": str(uuid.uuid4())}]}],
        },
        ("PATCH", "/workout-plans/{workout_plan_id}"): {"is_active": False},
        ("PUT", "/members/{member_id}/workouts/plan"): {"workout_plan_id": str(uuid.uuid4())},
        ("POST", "/members/{member_id}/workouts/plan/end"): {"reason": "x"},
        ("POST", "/members/{member_id}/workouts/logs"): {
            "assignment_id": str(uuid.uuid4()),
            "day_number": 1,
            "performed_on": "2026-01-01",
        },
        ("POST", "/members/{member_id}/workouts/logs/{log_id}/cancel"): {"reason": "x"},
        ("POST", "/members/{member_id}/measurements"): {
            "measured_on": "2026-01-01",
            "weight_kg": 70,
        },
        ("POST", "/members/{member_id}/measurements/{measurement_id}/cancel"): {"reason": "x"},
        ("POST", "/agent-tokens"): {"name": "X"},
        ("PUT", "/notification-settings"): {
            "membership_expiry": True,
            "expiry_days": [1],
            "payment_due": True,
            "payment_grace_days": 1,
            "payment_repeat_days": 1,
            "class_updates": True,
        },
        ("PUT", "/members/{member_id}/reminders"): {"enabled": False},
        ("POST", "/assistant/messages"): {"message": "x"},
        ("POST", "/assistant/conversations/{conversation_id}/decision"): {
            "action_id": "x",
            "approve": True,
        },
        ("PUT", "/billing/settings"): {
            "tax_label": "X",
            "tax_rate": "1",
            "prices_include_tax": True,
        },
        ("POST", "/members/{member_id}/invoices"): {
            "lines": [{"description": "X", "unit_price": "1"}]
        },
        ("POST", "/members/{member_id}/invoices/{invoice_id}/void"): {"reason": "x"},
        ("POST", "/members/{member_id}/invoices/{invoice_id}/credit"): {
            "amount": "1",
            "reason": "x",
        },
        ("POST", "/members/{member_id}/payments"): {
            "amount": "1",
            "method_id": str(uuid.uuid4()),
        },
        ("POST", "/members/{member_id}/payments/{payment_id}/refund"): {
            "amount": "1",
            "method_id": str(uuid.uuid4()),
            "reason": "x",
        },
        ("PATCH", "/membership-plans/{plan_id}"): {"name": "Y"},
        ("POST", "/members/{member_id}/subscriptions"): {"plan_id": str(uuid.uuid4())},
        ("POST", one + "/change"): {"plan_id": str(uuid.uuid4())},
        ("POST", one + "/freeze"): {"start_date": "2027-01-01", "end_date": "2027-01-02"},
        ("POST", one + "/extend"): {"days": 1, "reason": "x"},
        ("POST", one + "/cancel"): {"reason": "x"},
        ("POST", one + "/suspend"): {"reason": "x"},
        ("POST", "/members"): {
            "full_name": "X",
            "phone": "+919876500000",
            "home_branch_id": str(gym.north.id),
        },
        ("PATCH", "/members/{member_id}"): {"full_name": "X"},
        ("POST", "/members/{member_id}/status"): {"status": "inactive"},
        ("PATCH", "/branches/{branch_id}"): {"name": "Renamed"},
        ("PATCH", "/profile"): {"name": "Renamed"},
        ("PUT", "/opening-hours"): {"intervals": []},
        ("PUT", "/branches/{branch_id}/opening-hours"): {"intervals": []},
        ("POST", "/holidays"): {"date": "2027-01-01", "name": "New year"},
        ("PUT", "/policies"): {
            "checkout_required": True,
            "duplicate_checkin_window_minutes": 1,
            "allow_checkin_outside_hours": True,
            "membership_grace_days": 1,
            "expiry_reminder_days": 1,
        },
        ("PUT", "/branches/{branch_id}/policies"): {},
        ("POST", "/lookups/{category}"): {"code": "x", "label": "X"},
        ("PATCH", "/lookups/{category}/{value_id}"): {"label": "X"},
        ("POST", "/users"): {"email": "x@example.com", "full_name": "X", "roles": roles},
        ("PUT", "/users/{user_id}/roles"): {"roles": roles},
    }


def gym_operations(app):
    prefix = "/api/v1/tenants/{tenant_id}"
    for method, path in operations(app):
        if path.startswith(prefix):
            yield method, path, path.removeprefix(prefix)


def test_every_non_public_route_requires_a_session(api_app, anonymous):
    for method, path in operations(api_app):
        if path in PUBLIC:
            continue
        response = anonymous.request(method, fill(path), json={})
        assert response.status_code == 401, f"{method} {path} -> {response.status_code}"


def test_no_gym_route_is_reachable_from_another_gym(api_app, sign_in, db, gym, other_gym):
    intruder = sign_in(gym.email("owner"))
    bodies = a_body(other_gym)
    before = db.scalar(select(func.count()).select_from(TenantMembership))
    checked = 0

    for method, path, suffix in gym_operations(api_app):
        url = fill(
            path,
            tenant_id=other_gym.tenant.id,
            branch_id=other_gym.north.id,
            user_id=other_gym.members["trainer"].id,
        )
        response = intruder.request(method, url, json=bodies.get((method, suffix)))
        assert response.status_code == 404, f"{method} {path} -> {response.status_code}"
        checked += 1

    assert checked >= 10
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(TenantMembership)) == before
    assert db.get(TenantMembership, other_gym.members["trainer"].id).status == "active"


def test_ids_from_another_gym_do_not_work_under_your_own(sign_in, gym, other_gym):
    owner = sign_in(gym.email("owner"))
    foreign_user = f"{gym.url}/users/{other_gym.members['trainer'].id}"
    roles = {"roles": [{"role": "trainer"}]}

    assert owner.get(f"{gym.url}/branches/{other_gym.north.id}").status_code == 404
    assert owner.get(foreign_user).status_code == 404
    assert owner.put(f"{foreign_user}/roles", json=roles).status_code == 404
    assert owner.post(f"{foreign_user}/deactivate").status_code == 404

    foreign_branch = {"role": "trainer", "branch_id": str(other_gym.north.id)}
    response = owner.post(
        f"{gym.url}/users",
        json={"email": "y@example.com", "full_name": "Y", "roles": [foreign_branch]},
    )
    assert response.status_code == 404
    listed = owner.get(f"{gym.url}/users").json()
    assert listed["meta"]["total"] == 6
    assert all(u["email"].endswith("iron-house.example.com") for u in listed["data"])


def test_database_refuses_a_role_pointing_at_another_gyms_branch(db, gym, other_gym):
    record = RoleAssignment(
        tenant_id=gym.tenant.id,
        membership_id=gym.members["trainer"].id,
        branch_id=other_gym.north.id,
        role="trainer",
    )
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(record)
        db.flush()


@pytest.mark.parametrize("who", ROLES)
def test_role_matrix(sign_in, gym, who):
    client = sign_in(gym.email(who))
    manages_users = who in ("owner", "admin")
    invitation = {"email": "z@example.com", "full_name": "Z", "roles": [{"role": "member"}]}

    assert client.get(gym.url).status_code == 200
    assert client.get(f"{gym.url}/users").status_code == (200 if manages_users else 403)
    assert client.post(f"{gym.url}/users", json=invitation).status_code == (
        201 if manages_users else 403
    )
    assert client.post(f"{gym.url}/branches", json={"name": "E", "code": "E"}).status_code == (
        201 if who == "owner" else 403
    )


@pytest.mark.parametrize("who", ["north_admin", "receptionist", "trainer", "member"])
def test_branch_scoped_people_see_only_their_branch(sign_in, gym, who):
    client = sign_in(gym.email(who))

    codes = [b["code"] for b in client.get(f"{gym.url}/branches").json()["data"]]

    assert codes == ["NORTH"]
    assert client.get(f"{gym.url}/branches/{gym.north.id}").status_code == 200
    assert client.get(f"{gym.url}/branches/{gym.south.id}").status_code == 404


def test_gym_wide_people_see_every_branch(sign_in, gym):
    client = sign_in(gym.email("admin"))

    assert len(client.get(f"{gym.url}/branches").json()["data"]) == 2


@pytest.mark.parametrize("role", ["gym_owner", "gym_admin"])
def test_admin_cannot_grant_or_touch_owner_and_admin_roles(sign_in, gym, role):
    admin = sign_in(gym.email("admin"))
    roles = {"roles": [{"role": role}]}
    trainer = f"{gym.url}/users/{gym.members['trainer'].id}"
    myself = f"{gym.url}/users/{gym.members['admin'].id}"
    owner = f"{gym.url}/users/{gym.members['owner'].id}"

    invitation = {"email": "z@example.com", "full_name": "Z", **roles}
    assert admin.post(f"{gym.url}/users", json=invitation).status_code == 403
    assert admin.put(f"{trainer}/roles", json=roles).status_code == 403
    assert admin.put(f"{myself}/roles", json=roles).status_code == 403
    assert admin.post(f"{owner}/deactivate").status_code == 403


def test_owner_role_cannot_be_limited_to_a_branch(sign_in, gym):
    owner = sign_in(gym.email("owner"))
    roles = [{"role": "gym_owner", "branch_id": str(gym.north.id)}]

    response = owner.put(f"{gym.url}/users/{gym.members['admin'].id}/roles", json={"roles": roles})

    assert response.status_code == 422


def test_the_last_owner_cannot_be_removed(sign_in, gym):
    owner = sign_in(gym.email("owner"))
    myself = f"{gym.url}/users/{gym.members['owner'].id}"

    demote = owner.put(f"{myself}/roles", json={"roles": [{"role": "trainer"}]})
    deactivate = owner.post(f"{myself}/deactivate")

    assert demote.json()["error"]["code"] == "last_owner"
    assert deactivate.json()["error"]["code"] == "last_owner"


def test_role_changes_and_deactivation_apply_to_open_sessions(sign_in, gym):
    owner = sign_in(gym.email("owner"))
    admin = sign_in(gym.email("admin"))
    url = f"{gym.url}/users/{gym.members['admin'].id}"
    assert admin.get(f"{gym.url}/users").status_code == 200

    roles = {"roles": [{"role": "trainer", "branch_id": str(gym.south.id)}]}
    assert owner.put(f"{url}/roles", json=roles).status_code == 200
    assert admin.get(f"{gym.url}/users").status_code == 403
    assert [b["code"] for b in admin.get(f"{gym.url}/branches").json()["data"]] == ["SOUTH"]

    assert owner.post(f"{url}/deactivate").status_code == 200
    assert admin.get(gym.url).status_code == 404
    assert admin.get("/api/v1/auth/me").json()["data"]["gyms"] == []


def test_unknown_fields_are_rejected(sign_in, gym):
    owner = sign_in(gym.email("owner"))

    response = owner.post(
        f"{gym.url}/branches",
        json={"name": "E", "code": "E", "tenant_id": str(uuid.uuid4())},
    )

    assert response.status_code == 422
