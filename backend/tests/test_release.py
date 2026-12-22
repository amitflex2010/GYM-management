"""Release checks (Sprint 16): one whole business scenario, and the properties a deployment
depends on. The scenario runs without an AI key, without SMTP and without the scheduler: the
core workflows must not need them."""

import datetime as dt

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.middleware import RequestContextMiddleware
from app.db.session import get_engine

PASSWORD = "an owner's long password"
TODAY = dt.datetime.now(dt.UTC).date()


def accept(anonymous, outbox, email):
    body = {"token": outbox.token_for(email), "password": PASSWORD}
    assert anonymous.post("/api/v1/auth/invitations/accept", json=body).status_code == 204


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()["data"] if response.content else None


def test_a_gym_runs_from_creation_to_the_member_seeing_it_all(
    platform_admin, anonymous, sign_in, outbox
):
    assert not get_settings().openai_api_key.get_secret_value()  # no assistant in this run

    # A gym is created, activated, and its owner signs in.
    created = ok(
        platform_admin.post(
            "/api/v1/platform/tenants",
            json={
                "name": "Scenario Gym",
                "slug": "scenario",
                "owner": {"email": "boss@scenario.example.com", "full_name": "Boss"},
            },
        ),
        201,
    )
    ok(platform_admin.post(f"/api/v1/platform/tenants/{created['id']}/activate", json={}))
    accept(anonymous, outbox, "boss@scenario.example.com")
    owner = sign_in("boss@scenario.example.com", PASSWORD)
    gym = f"/api/v1/tenants/{created['id']}"

    # Branches, and staff with their own permissions.
    branch = ok(owner.get(f"{gym}/branches"))[0]["id"]
    ok(
        owner.post(
            f"{gym}/users",
            json={
                "email": "coach@scenario.example.com",
                "full_name": "Coach",
                "roles": [{"role": "trainer", "branch_id": branch}],
            },
        ),
        201,
    )
    ok(
        owner.post(
            f"{gym}/users",
            json={
                "email": "desk@scenario.example.com",
                "full_name": "Desk",
                "roles": [{"role": "receptionist", "branch_id": branch}],
            },
        ),
        201,
    )
    for who in ("coach", "desk"):
        accept(anonymous, outbox, f"{who}@scenario.example.com")
    coach = sign_in("coach@scenario.example.com", PASSWORD)
    desk = sign_in("desk@scenario.example.com", PASSWORD)
    users = ok(owner.get(f"{gym}/users"))
    coach_id = next(u["id"] for u in users if u["email"].startswith("coach@"))

    # A plan, a member, and the sale.
    plan = ok(
        owner.post(
            f"{gym}/membership-plans",
            json={
                "name": "Monthly",
                "duration_value": 30,
                "duration_unit": "days",
                "price": "1000",
            },
        ),
        201,
    )
    member = ok(
        desk.post(
            f"{gym}/members",
            json={
                "full_name": "Asha Rao",
                "phone": "+919876500123",
                "email": "asha@scenario.example.com",
                "home_branch_id": branch,
                "status": "active",
            },
        ),
        201,
    )["id"]
    ok(desk.post(f"{gym}/members/{member}/subscriptions", json={"plan_id": plan["id"]}), 201)

    # Payment is recorded against the invoice the sale raised.
    methods = ok(owner.get(f"{gym}/lookups", params={"category": "payment_method"}))
    method = next(m for m in methods if m["code"] == "cash")
    account = ok(desk.get(f"{gym}/members/{member}/billing"))
    assert account["outstanding"] == "1000.00"
    ok(
        desk.post(
            f"{gym}/members/{member}/payments", json={"amount": "1000", "method_id": method["id"]}
        ),
        201,
    )
    assert ok(desk.get(f"{gym}/members/{member}/billing"))["outstanding"] == "0.00"

    # Check-in, trainer, workout plan.
    ok(desk.post(f"{gym}/branches/{branch}/check-ins", json={"member_id": member}), 201)
    ok(owner.put(f"{gym}/members/{member}/trainer", json={"trainer_id": coach_id}))
    exercise = ok(coach.post(f"{gym}/exercises", json={"name": "Squat"}), 201)["id"]
    workout = ok(
        coach.post(
            f"{gym}/workout-plans",
            json={
                "name": "Starter",
                "days": [
                    {
                        "name": "Full body",
                        "items": [{"exercise_id": exercise, "sets": 3, "reps": "8"}],
                    }
                ],
            },
        ),
        201,
    )["id"]
    ok(coach.put(f"{gym}/members/{member}/workouts/plan", json={"workout_plan_id": workout}))

    # A class, and a booking.
    yoga = ok(
        owner.post(
            f"{gym}/class-types", json={"name": "Yoga", "duration_minutes": 60, "capacity": 5}
        ),
        201,
    )["id"]
    scheduled = ok(
        owner.post(
            f"{gym}/branches/{branch}/class-sessions",
            json={
                "class_type_id": yoga,
                "trainer_id": coach_id,
                "date": str(TODAY + dt.timedelta(days=1)),
                "starts": "10:00",
            },
        ),
        201,
    )
    session = scheduled["created"][0]["id"]
    ok(desk.post(f"{gym}/class-sessions/{session}/bookings", json={"member_id": member}), 201)

    # The member is invited and sees the same facts the staff entered.
    ok(desk.post(f"{gym}/members/{member}/portal/invite"))
    accept(anonymous, outbox, "asha@scenario.example.com")
    me = sign_in("asha@scenario.example.com", PASSWORD)
    home = ok(me.get(f"{gym}/portal"))
    assert home["member"]["full_name"] == "Asha Rao"
    assert home["membership"]["entitled"] is True
    assert home["outstanding"] == "0.00"
    assert home["visits_last_30_days"] == 1
    assert [b["session_id"] for b in home["upcoming"]] == [session]
    assert ok(me.get(f"{gym}/portal/workouts"))["current"]["plan_name"] == "Starter"
    assert ok(me.get(f"{gym}/portal/billing"))["payments"][0]["amount"] == "1000.00"
    assert me.get(f"{gym}/portal/visits").json()["meta"]["total"] == 1

    # The assistant is off, and says so without touching anything else.
    reply = owner.post(f"{gym}/assistant/messages", json={"message": "How many members?"})
    assert reply.status_code in (409, 503)
    assert ok(owner.get(f"{gym}/members"))  # the rest of the product is unaffected


# --- what a deployment relies on ---------------------------------------------------------


def _headers(hsts):
    app = Starlette(routes=[Route("/api/v1/x", lambda r: PlainTextResponse("x"))])
    app.add_middleware(RequestContextMiddleware, hsts=hsts)
    return TestClient(app).get("/api/v1/x").headers


def test_every_response_carries_the_security_headers():
    headers = _headers(hsts=False)

    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"
    assert "strict-transport-security" not in headers


def test_production_asks_browsers_to_insist_on_https():
    assert "max-age" in _headers(hsts=True)["strict-transport-security"]


def test_production_will_not_start_over_plain_http():
    secret = {"db_password": "x"}

    with pytest.raises(ValidationError):
        Settings(environment="production", frontend_url="http://gym.example.com", **secret)

    Settings(environment="production", frontend_url="https://gym.example.com", **secret)
    Settings(environment="local", frontend_url="http://localhost:5173", **secret)


def test_a_runaway_query_is_stopped(database):
    with get_engine().connect() as connection:
        assert connection.execute(text("SHOW statement_timeout")).scalar() == "30s"
        connection.execute(text("SET statement_timeout = 200"))
        with pytest.raises(Exception, match="statement timeout"):
            connection.execute(text("SELECT pg_sleep(2)"))


def test_a_plain_member_account_can_reach_almost_nothing(api_app, sign_in, gym):
    """Walks every gym route as someone holding only the member role. What answers is listed, so
    a new route that opens to members has to be added here on purpose."""
    from tests.test_authorization import a_body, fill, gym_operations

    member = sign_in(gym.email("member"))
    bodies = a_body(gym)
    opened = []
    for method, path, suffix in gym_operations(api_app):
        url = fill(path, tenant_id=gym.tenant.id, branch_id=gym.north.id)
        response = member.request(method, url, json=bodies.get((method, suffix)))
        if response.status_code < 400 or response.status_code >= 500:
            opened.append((method, suffix, response.status_code))

    # The gym's public face (hours, holidays, branches, rules a member lives under) and nothing
    # that holds anyone else's information.
    reads = [
        "",
        "/branches",
        "/branches/{branch_id}",
        "/branches/{branch_id}/hours",
        "/branches/{branch_id}/opening-hours",
        "/branches/{branch_id}/policies",
        "/holidays",
        "/lookups",
        "/my/shifts",  # their own, so empty
        "/opening-hours",
        "/policies",
        "/regional",
        "/assistant",  # the assistant, limited to their own information: see test_assistant.py
        "/assistant/conversations",
    ]
    expected = [("GET", path, 200) for path in reads]
    expected.append(("POST", "/assistant/messages", 503))  # no model is configured in tests
    assert sorted(opened) == sorted(expected)
