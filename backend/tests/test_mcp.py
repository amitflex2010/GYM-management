"""The MCP tools, called over the protocol as a client would, without any AI model (Sprint 11)."""

import datetime as dt
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.agents.models import AccessToken, ToolCall

TODAY = dt.datetime.now(dt.UTC).date()  # test gyms are on UTC
HEADERS = {"Accept": "application/json, text/event-stream", "Host": "localhost:8000"}


class Agent:
    def __init__(self, client: TestClient, token: str):
        self.client, self.token = client, token

    def rpc(self, method: str, params: dict | None = None, **headers):
        return self.client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
            headers=HEADERS | {"Authorization": f"Bearer {self.token}"} | headers,
        )

    def call(self, tool: str, **arguments) -> tuple[bool, dict | str]:
        """(failed, the result, or the error text)."""
        response = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        assert response.status_code == 200, response.text
        result = response.json()["result"]
        text = result["content"][0]["text"]
        return (True, text) if result.get("isError") else (False, json.loads(text))

    def ok(self, tool: str, **arguments) -> dict:
        failed, result = self.call(tool, **arguments)
        assert not failed, result
        return result

    def error(self, tool: str, **arguments) -> str:
        failed, result = self.call(tool, **arguments)
        assert failed, result
        return result.removeprefix(f"Error executing tool {tool}: ")


class Desk:
    """A gym with two members, a class tomorrow with one place, and MCP clients."""

    def __init__(self, api_app, client, sign_in, db, gym):
        self.gym, self.db, self.client, self.sign_in = gym, db, client, sign_in
        self.owner = sign_in(gym.email("owner"))
        url = gym.url
        plan = {"name": "Monthly", "duration_value": 30, "duration_unit": "days", "price": "100"}
        self.plan = self.owner.post(f"{url}/membership-plans", json=plan).json()["data"]["id"]
        self.asha = self.member("Asha Rao", "+919000000001", gym.north)
        self.bo = self.member("Bo Lin", "+919000000002", gym.south)
        yoga = {"name": "Yoga", "duration_minutes": 60, "capacity": 1}
        type_id = self.owner.post(f"{url}/class-types", json=yoga).json()["data"]["id"]
        body = {
            "class_type_id": type_id,
            "trainer_id": str(gym.members["trainer"].id),
            "date": str(TODAY + dt.timedelta(days=1)),
            "starts": "10:00",
        }
        response = self.owner.post(f"{url}/branches/{gym.north.id}/class-sessions", json=body)
        self.session = response.json()["data"]["created"][0]["id"]

    def member(self, name, phone, branch) -> str:
        url = self.gym.url
        body = {
            "full_name": name,
            "phone": phone,
            "home_branch_id": str(branch.id),
            "status": "active",
        }
        member_id = self.owner.post(f"{url}/members", json=body).json()["data"]["id"]
        sale = {"plan_id": self.plan}
        assert self.owner.post(f"{url}/members/{member_id}/subscriptions", json=sale).is_success
        return member_id

    def allow_ai(self, role: str, enabled=True):
        """An owner turns AI access on (it is off for everyone but owners until then)."""
        url = f"{self.gym.url}/staff/{self.gym.members[role].id}/ai-access"
        return self.owner.put(url, json={"enabled": enabled})

    def token(self, role="receptionist", client=None, **values) -> dict:
        if role != "owner":
            assert self.allow_ai(role).status_code == 200
        client = client or self.sign_in(self.gym.email(role))
        response = client.post(f"{self.gym.url}/agent-tokens", json={"name": role} | values)
        assert response.status_code == 201, response.text
        return response.json()["data"]

    def agent(self, role="receptionist", **values) -> Agent:
        return Agent(self.client, self.token(role, **values)["token"])


@pytest.fixture
def desk(api_app, connection, sign_in, db, gym):
    api_app.state.session_factory = lambda: Session(
        connection, join_transaction_mode="create_savepoint"
    )
    with TestClient(api_app) as client:  # runs the MCP session manager
        yield Desk(api_app, client, sign_in, db, gym)


def test_a_token_is_required_and_only_its_hash_is_kept(desk):
    created = desk.token()
    stored = desk.db.scalars(select(AccessToken)).one()
    assert created["token"] not in (stored.token_hash, stored.name)

    assert Agent(desk.client, "").rpc("tools/list").status_code == 401
    assert Agent(desk.client, "gfm_nonsense").rpc("tools/list").status_code == 401
    agent = Agent(desk.client, created["token"])
    assert agent.rpc("tools/list").status_code == 200
    assert agent.rpc("tools/list", Host="evil.example.com").status_code == 421
    assert agent.rpc("tools/list", Origin="https://evil.example.com").status_code == 403


def test_the_catalogue_marks_what_changes_data(desk):
    tools = desk.agent().rpc("tools/list").json()["result"]["tools"]

    changing = {t["name"] for t in tools if not t["annotations"]["readOnlyHint"]}
    assert changing == {"book_class", "cancel_booking", "book_my_class", "cancel_my_booking"}
    assert len(tools) == 18
    assert not any("tenant_id" in t["inputSchema"]["properties"] for t in tools)


def test_read_tools_answer_within_the_persons_branches(desk, gym):
    agent = desk.agent()

    assert agent.ok("get_my_access")["changes_allowed"] is False
    assert [b["name"] for b in agent.ok("get_my_access")["branches"]] == ["North"]
    found = agent.ok("find_members", query="Asha")["members"]
    assert (found[0]["name"], found[0]["phone_ends"]) == ("Asha Rao", "0001")
    assert "phone" not in found[0]
    assert agent.ok("find_members", query="Bo Lin")["members"] == []
    assert agent.error("get_membership_status", member_id=desk.bo).startswith("not_found")
    status = agent.ok("get_membership_status", member_id=desk.asha)
    assert status["memberships"][0]["status"] == "active"
    listed = agent.ok("list_classes", branch_id=str(gym.north.id))["classes"]
    assert [c["class"] for c in listed] == ["Yoga"]
    assert agent.error("list_classes", branch_id=str(gym.south.id)).startswith("not_found")
    assert agent.ok("get_member_visits", member_id=desk.asha)["total_visits"] == 0
    assert agent.ok("get_attendance_summary")["visits"] == 0
    assert agent.ok("get_outstanding_dues")["members_owing"] == 1


def test_a_trainer_reaches_their_classes_and_nothing_about_members(desk, gym):
    agent = desk.agent("trainer")

    assert agent.ok("get_class_roster", session_id=desk.session)["bookings"] == []
    assert len(agent.ok("list_classes", branch_id=str(gym.north.id))["classes"]) == 1
    for tool, args in (
        ("find_members", {"query": "Asha"}),
        ("get_membership_status", {"member_id": desk.asha}),
        ("get_outstanding_dues", {}),
        ("get_attendance_summary", {}),
    ):
        assert agent.error(tool, **args).startswith("forbidden"), tool


def test_a_change_needs_a_token_that_allows_it_and_a_confirmation(desk):
    booking = {"session_id": desk.session, "member_id": desk.asha}
    assert desk.agent().error("book_class", **booking).startswith("read_only_token")
    agent = desk.agent(allow_writes=True)

    preview = agent.ok("book_class", **booking)
    assert preview["status"] == "confirmation_required"
    assert "Asha Rao" in preview["summary"] and "into Yoga" in preview["summary"]
    assert agent.ok("get_class_roster", session_id=desk.session)["bookings"] == []

    code = preview["confirmation_code"]
    other = {"session_id": desk.session, "member_id": desk.bo, "confirmation_code": code}
    assert agent.error("book_class", **other).startswith("invalid_confirmation")
    done = agent.ok("book_class", **booking, confirmation_code=code)
    assert (done["status"], done["result"]) == ("done", "booked")
    assert agent.error("book_class", **booking, confirmation_code=code).startswith(
        "invalid_confirmation"
    )

    waiting = agent.ok("book_class", session_id=desk.session, member_id=desk.bo)
    assert "onto the waitlist" in waiting["summary"]
    cancel = agent.ok("cancel_booking", booking_id=done["booking_id"])
    roster = agent.ok("get_class_roster", session_id=desk.session)["bookings"]
    assert [b["status"] for b in roster] == ["booked"]
    agent.ok(
        "cancel_booking",
        booking_id=done["booking_id"],
        confirmation_code=cancel["confirmation_code"],
    )
    roster = agent.ok("get_class_roster", session_id=desk.session)["bookings"]
    assert [b["status"] for b in roster] == ["cancelled"]


def test_booking_rules_apply_to_agents_too(desk):
    agent = desk.agent(allow_writes=True)
    status = f"{desk.gym.url}/members/{desk.asha}/status"
    desk.owner.post(status, json={"status": "suspended", "reason": "x"})

    message = agent.error("book_class", session_id=desk.session, member_id=desk.asha)

    assert message == "not_eligible: The member is suspended."


def test_another_gym_is_out_of_reach(desk, other_gym):
    owner = desk.sign_in(other_gym.email("owner"))
    response = owner.post(f"{other_gym.url}/agent-tokens", json={"name": "x", "allow_writes": True})
    agent = Agent(desk.client, response.json()["data"]["token"])

    assert agent.ok("find_members", query="Asha")["members"] == []
    for tool, args in (
        ("get_membership_status", {"member_id": desk.asha}),
        ("get_class_roster", {"session_id": desk.session}),
        ("book_class", {"session_id": desk.session, "member_id": desk.asha}),
        ("list_classes", {"branch_id": str(desk.gym.north.id)}),
    ):
        assert agent.error(tool, **args).startswith("not_found"), tool
    url = f"{desk.gym.url}/agent-tokens"
    assert owner.get(url).status_code == 404


def test_tokens_stop_working_when_revoked_expired_or_the_person_changes(desk, gym):
    def status(secret):
        return Agent(desk.client, secret).rpc("tools/list").status_code

    client = desk.sign_in(gym.email("receptionist"))
    first, second, third = (desk.token(client=client) for _ in range(3))
    client.post(f"{gym.url}/agent-tokens/{first['id']}/revoke")
    row = desk.db.get(AccessToken, uuid.UUID(second["id"]))
    row.expires_at = dt.datetime.now(dt.UTC)
    desk.db.commit()

    assert [status(t["token"]) for t in (first, second, third)] == [401, 401, 200]

    change = {"current_password": "correct-horse-battery", "new_password": "another-long-secret"}
    from tests.factories import PASSWORD

    change["current_password"] = PASSWORD
    assert client.post("/api/v1/auth/change-password", json=change).is_success
    assert status(third["token"]) == 401


def test_a_removed_role_takes_effect_at_once(desk, gym):
    agent = desk.agent()
    user = str(gym.members["receptionist"].id)
    roles = {"roles": [{"role": "member"}]}
    assert desk.owner.put(f"{gym.url}/users/{user}/roles", json=roles).is_success

    assert agent.rpc("tools/list").status_code == 401


def test_calls_are_audited_without_personal_data_and_rate_limited(desk, gym, monkeypatch):
    agent = desk.agent()
    agent.ok("find_members", query="Asha")
    agent.error("get_membership_status", member_id=desk.bo)

    rows = desk.db.scalars(select(ToolCall).order_by(ToolCall.occurred_at)).all()
    assert [(r.tool, r.outcome, r.error_code) for r in rows] == [
        ("find_members", "ok", None),
        ("get_membership_status", "denied", "not_found"),
    ]
    assert "Asha" not in json.dumps([r.arguments for r in rows])
    seen = desk.owner.get(f"{gym.url}/agent-tool-calls").json()
    assert seen["meta"]["total"] == 2

    monkeypatch.setattr("app.modules.agents.service.CALLS_PER_MINUTE", 2)
    assert agent.error("get_my_access").startswith("rate_limited")


def test_an_unexpected_failure_reveals_nothing(desk, monkeypatch):
    def broken(*args):
        raise RuntimeError("secret detail about Asha Rao")

    monkeypatch.setattr("app.modules.attendance.service.find_members", broken)

    message = desk.agent().error("find_members", query="Asha")

    assert "secret" not in message and message.endswith("An unexpected error occurred.")


def test_staff_manage_only_their_own_tokens(desk, gym):
    mine = desk.token("trainer")
    desk.allow_ai("receptionist")
    desk_client = desk.sign_in(gym.email("receptionist"))
    url = f"{gym.url}/agent-tokens"

    assert desk_client.get(url).json()["data"] == []
    assert desk_client.post(f"{url}/{mine['id']}/revoke").status_code == 404
    assert [t["name"] for t in desk.owner.get(url).json()["data"]] == ["trainer"]
    assert "token" not in desk.owner.get(url).json()["data"][0]
    for _ in range(5):
        desk.token(client=desk_client, days=1)
    assert desk_client.post(url, json={"name": "sixth"}).status_code == 409
    assert desk_client.post(url, json={"name": "long", "days": 91}).status_code == 422


def test_ai_access_is_off_until_an_owner_turns_it_on(desk):
    tokens = f"{desk.gym.url}/agent-tokens"
    desk_client = desk.sign_in(desk.gym.email("receptionist"))
    for call in (desk_client.get(tokens), desk_client.post(tokens, json={"name": "x"})):
        assert call.status_code == 403 and call.json()["error"]["code"] == "ai_access_off"
    assert desk.owner.post(tokens, json={"name": "mine"}).status_code == 201  # owners always

    assert desk.allow_ai("receptionist").json()["data"]["ai_access"] is True
    assert desk_client.post(tokens, json={"name": "x"}).status_code == 201


def test_turning_it_off_ends_the_persons_tokens_at_once(desk):
    agent = desk.agent("receptionist")
    assert agent.ok("get_my_access")["gym"]

    assert desk.allow_ai("receptionist", False).json()["data"]["ai_access"] is False

    assert agent.rpc("tools/list").status_code == 401
    listed = desk.owner.get(f"{desk.gym.url}/agent-tokens").json()["data"]
    assert [t["state"] for t in listed] == ["revoked"]
    assert (
        desk.sign_in(desk.gym.email("receptionist")).get(f"{desk.gym.url}/agent-tokens").status_code
        == 403
    )


def test_only_an_owner_decides_and_only_for_staff(desk):
    admin = desk.sign_in(desk.gym.email("admin"))
    url = f"{desk.gym.url}/staff/{desk.gym.members['receptionist'].id}/ai-access"
    assert admin.put(url, json={"enabled": True}).status_code == 403
    receptionist = desk.sign_in(desk.gym.email("receptionist"))
    assert receptionist.put(url, json={"enabled": True}).status_code == 403
    assert desk.allow_ai("member").status_code == 404  # a member is not staff


def test_me_says_whether_ai_access_is_available(desk):
    def flag(role):
        me = desk.sign_in(desk.gym.email(role)).get("/api/v1/auth/me").json()["data"]
        return me["gyms"][0]["ai_access"]

    assert (flag("owner"), flag("admin"), flag("receptionist"), flag("member")) == (
        True,
        False,
        False,
        False,
    )
    desk.allow_ai("receptionist")
    assert flag("receptionist") is True
