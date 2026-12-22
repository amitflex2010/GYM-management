"""The assistant with a scripted stand-in for the model: what it may do, whatever it is told."""

import json
import logging

import pytest
from langchain_core.messages import AIMessage
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.agents.models import ToolCall
from app.modules.assistant.models import Conversation, ConversationMessage
from tests.test_mcp import Desk


class Scripted:
    """Gives the replies it was handed, and remembers what it was shown."""

    def __init__(self):
        self.replies, self.seen, self.tools = [], [], []

    def bind_tools(self, tools):
        self.tools = [t["function"] for t in tools]
        return self

    async def ainvoke(self, messages):
        self.seen.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def told(self) -> str:
        """The latest tool result the model was given."""
        return next(m.content for m in reversed(self.seen[-1]) if m.type == "tool")


def use(tool: str, **args) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": tool, "args": args, "id": f"call-{tool}"}])


@pytest.fixture
def model():
    return Scripted()


@pytest.fixture
def desk(api_app, connection, sign_in, db, gym, model):
    api_app.state.session_factory = lambda: Session(
        connection, join_transaction_mode="create_savepoint"
    )
    api_app.state.chat_model = lambda: model
    return Desk(api_app, None, sign_in, db, gym)


class Chat:
    def __init__(self, desk, role="receptionist", client=None):
        self.url = f"{desk.gym.url}/assistant"
        self.client = client or desk.sign_in(desk.gym.email(role))
        self.id = None

    def say(self, message="Hello"):
        body = {"message": message, "conversation_id": self.id}
        response = self.client.post(f"{self.url}/messages", json=body)
        if response.status_code == 200:
            self.id = response.json()["data"]["id"]
        return response

    def data(self, message="Hello") -> dict:
        response = self.say(message)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def decide(self, action_id: str, approve=True):
        url = f"{self.url}/conversations/{self.id}/decision"
        return self.client.post(url, json={"action_id": action_id, "approve": approve})


def roster(desk) -> list[str]:
    url = f"{desk.gym.url}/class-sessions/{desk.session}"
    return [b["status"] for b in desk.owner.get(url).json()["data"]["bookings"]]


def test_a_question_is_answered_from_a_tool_and_remembered(desk, model):
    chat = Chat(desk)
    model.replies = [use("find_members", query="Asha"), AIMessage("Asha Rao, M000001.")]

    data = chat.data("Find Asha")

    assert [(m["role"], m["text"]) for m in data["messages"]] == [
        ("user", "Find Asha"),
        ("assistant", "Asha Rao, M000001."),
    ]
    assert json.loads(model.told())["members"][0]["name"] == "Asha Rao"
    system = model.seen[0][0].content
    assert "North (branch_id" in system and "South" not in system
    assert not any("confirmation_code" in t["parameters"]["properties"] for t in model.tools)

    model.replies = [AIMessage("Yes.")]
    chat.data("Is that all?")
    assert [m.type for m in model.seen[-1]] == ["system", "human", "ai", "tool", "ai", "human"]
    call = desk.db.scalars(select(ToolCall)).one()
    assert (call.tool, call.token_id, call.outcome) == ("find_members", None, "ok")


def test_nothing_changes_until_the_person_confirms(desk, model):
    chat = Chat(desk)
    forged = {"session_id": desk.session, "member_id": desk.asha, "confirmation_code": "made-up"}
    model.replies = [use("book_class", **forged)]

    data = chat.data("Book Asha into yoga")

    assert roster(desk) == []
    assert data["messages"][-1]["text"].startswith("Please confirm: Book Asha Rao")
    stored = desk.db.scalars(select(Conversation)).one()
    assert stored.pending["code"] not in json.dumps(
        [m.data for m in desk.db.scalars(select(ConversationMessage))]
    )

    action = data["pending"]["action_id"]
    done = chat.decide(action).json()["data"]
    assert done["pending"] is None
    assert done["messages"][-1]["text"] == "Done. They are booked."
    assert roster(desk) == ["booked"]
    assert chat.decide(action).status_code == 409
    assert len(model.seen) == 1  # the model took no part in carrying it out


def test_declining_or_moving_on_drops_the_change(desk, model):
    chat = Chat(desk)

    def book():
        return use("book_class", session_id=desk.session, member_id=desk.asha)

    model.replies = [book()]
    action = chat.data()["pending"]["action_id"]

    said = chat.decide(action, approve=False).json()["data"]["messages"][-1]["text"]
    assert said == "Cancelled. Nothing was changed."

    model.replies = [book(), AIMessage("Fine.")]
    action = chat.data()["pending"]["action_id"]
    assert chat.data("Never mind")["pending"] is None
    assert chat.decide(action).status_code == 409
    assert roster(desk) == []


def test_a_confirmed_change_still_obeys_the_rules(desk, model):
    chat = Chat(desk)
    model.replies = [use("book_class", session_id=desk.session, member_id=desk.asha)]
    action = chat.data()["pending"]["action_id"]
    status = f"{desk.gym.url}/members/{desk.asha}/status"
    desk.owner.post(status, json={"status": "suspended", "reason": "x"})

    said = chat.decide(action).json()["data"]["messages"][-1]["text"]

    assert said == "That was not done. The member is suspended."
    assert roster(desk) == []


def test_each_role_is_offered_only_its_tools_and_cannot_reach_beyond(desk, model):
    chat = Chat(desk, "trainer")
    model.replies = [use("get_outstanding_dues"), AIMessage("I cannot see that.")]

    chat.data("Who owes money?")

    names = {t["name"] for t in model.tools}
    assert names == {"get_my_access", "list_classes", "get_class_roster", "list_my_members"}
    assert model.told() == "That tool is not available to this person."
    assert desk.db.scalars(select(ToolCall)).all() == []

    desk_chat = Chat(desk)
    model.replies = [use("get_membership_status", member_id=desk.bo), AIMessage("Not found.")]
    desk_chat.data("Bo?")  # another branch's member
    assert "Member not found" in model.told()


def test_conversations_belong_to_one_person_in_one_gym(desk, model, other_gym):
    chat = Chat(desk)
    model.replies = [AIMessage("Hi.")]
    chat.data()
    url = f"{chat.url}/conversations/{chat.id}"

    owner = Chat(desk, "owner")
    assert owner.client.get(url).status_code == 404
    assert owner.client.get(f"{chat.url}/conversations").json()["data"] == []
    owner.id = chat.id
    assert owner.say().status_code == 404
    stranger = desk.sign_in(other_gym.email("owner"))
    assert stranger.get(url).status_code == 404
    other = f"{other_gym.url}/assistant/conversations/{chat.id}"
    assert stranger.get(other).status_code == 404

    assert chat.client.delete(url).status_code == 204
    assert desk.db.scalars(select(ConversationMessage)).all() == []


def test_a_model_failure_saves_nothing_and_leaks_nothing(desk, model, caplog):
    chat = Chat(desk)
    model.replies = [RuntimeError("sk-secret and Asha Rao")]

    with caplog.at_level(logging.ERROR, "app.assistant"):
        response = chat.say("About Asha Rao")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "assistant_unavailable"
    assert "sk-secret" not in response.text + caplog.text
    assert desk.db.scalars(select(Conversation)).all() == []


def test_without_a_key_the_assistant_says_so(desk, api_app):
    api_app.state.chat_model = lambda: None

    response = Chat(desk).say()

    assert response.json()["error"]["code"] == "assistant_not_configured"


def test_a_model_that_keeps_calling_tools_is_stopped(desk, model):
    model.replies = [use("get_my_access") for _ in range(10)]

    data = Chat(desk).data()

    assert data["messages"][-1]["text"].startswith("I could not finish")
    assert len(model.seen) == 7


def test_messages_are_rate_limited(desk, model, monkeypatch):
    monkeypatch.setattr("app.modules.assistant.service.MESSAGES_PER_MINUTE", 1)
    chat = Chat(desk)
    model.replies = [AIMessage("Hi.")]
    chat.data()

    assert chat.say().json()["error"]["code"] == "rate_limited"


def counted(desk, model, role) -> dict:
    model.replies = [use("get_member_counts"), AIMessage("Counted.")]
    Chat(desk, role).data("How many members do we have?")
    return json.loads(model.told())


def test_member_counts_follow_the_branches_the_person_may_see(desk, model):
    everyone = counted(desk, model, "owner")
    assert everyone["total"] == 2
    assert everyone["by_status"] == {"active": 2}
    assert everyone["by_branch"] == {"North": {"active": 1}, "South": {"active": 1}}

    front_desk = counted(desk, model, "receptionist")  # works at North only
    assert front_desk["total"] == 1 and list(front_desk["by_branch"]) == ["North"]

    model.replies = [use("get_member_counts"), AIMessage("No.")]
    Chat(desk, "trainer").data("How many members?")
    assert model.told() == "That tool is not available to this person."


def test_a_trainer_sees_only_their_own_members(desk, model):
    model.replies = [use("list_my_members"), AIMessage("None.")]
    Chat(desk, "trainer").data("Who do I train?")
    assert json.loads(model.told()) == {"count": 0, "members": []}


@pytest.fixture
def member(desk, outbox, anonymous):
    """Asha, signed in to the portal."""
    email = "asha.portal@example.com"
    url = f"{desk.gym.url}/members/{desk.asha}"
    assert desk.owner.patch(url, json={"email": email}).status_code == 200
    assert desk.owner.post(f"{url}/portal/invite").status_code == 200
    body = {"token": outbox.token_for(email), "password": "a member's long password"}
    assert anonymous.post("/api/v1/auth/invitations/accept", json=body).status_code == 204
    return desk.sign_in(email, "a member's long password")


def test_a_member_is_offered_only_their_own_tools_and_nothing_else(desk, model, member):
    chat = Chat(desk, client=member)
    model.replies = [use("find_members", query="Bo"), AIMessage("Not available.")]

    chat.data("Find Bo Lin")

    assert {t["name"] for t in model.tools} == {
        "get_my_access",
        "get_my_summary",
        "get_my_visits",
        "get_my_bookings",
        "list_bookable_classes",
        "book_my_class",
        "cancel_my_booking",
    }
    assert model.told() == "That tool is not available to this person."
    assert "only see and do things for this one person" in model.seen[0][0].content
    assert desk.db.scalars(select(ToolCall)).all() == []


def test_a_member_is_refused_staff_tools_even_when_the_model_insists(desk, model, member):
    """The offer is only a convenience: each call is checked against the person's permissions."""
    chat = Chat(desk, client=member)
    for tool, args in (
        ("get_member_counts", {}),
        ("find_members", {"query": "Bo"}),
        ("get_outstanding_dues", {}),
        ("get_membership_status", {"member_id": desk.bo}),
    ):
        refused = desk.db.scalars(select(ToolCall)).all()
        model.replies = [use(tool, **args), AIMessage("No.")]
        chat.data("Try it")
        assert model.told() == "That tool is not available to this person."
        assert desk.db.scalars(select(ToolCall)).all() == refused


def test_a_member_sees_their_own_summary_only(desk, model, member):
    model.replies = [use("get_my_summary"), AIMessage("Valid.")]

    Chat(desk, client=member).data("Is my membership valid?")

    told = json.loads(model.told())
    assert (told["name"], told["may_train_now"], told["amount_owed"]) == (
        "Asha Rao",
        True,
        "100.00",
    )
    assert "Bo Lin" not in model.told() and "9000000002" not in model.told()


def test_a_member_books_and_cancels_only_for_themselves_after_confirming(desk, model, member):
    chat = Chat(desk, client=member)
    model.replies = [use("book_my_class", session_id=desk.session), AIMessage("Confirm.")]

    pending = chat.data("Book me into Yoga")["pending"]

    assert "Book you into Yoga" in pending["summary"]
    assert roster(desk) == []
    assert chat.decide(pending["action_id"]).json()["data"]["messages"][-1]["text"] == (
        "Done. They are booked."
    )
    assert roster(desk) == ["booked"]

    # Someone else's booking cannot be named: it looks like no booking at all.
    url = f"{desk.gym.url}/class-sessions/{desk.session}"
    assert desk.owner.post(f"{url}/bookings", json={"member_id": desk.bo}).is_success
    rows = desk.owner.get(url).json()["data"]["bookings"]
    other = next(b for b in rows if b["member_id"] == desk.bo)
    model.replies = [use("cancel_my_booking", booking_id=other["id"]), AIMessage("Not found.")]
    chat.data("Cancel it")
    assert "Booking not found" in model.told()


def test_a_member_cannot_name_another_member_in_a_booking(desk, model, member):
    model.replies = [
        use("book_my_class", session_id=desk.session, member_id=desk.bo),
        AIMessage("."),
    ]

    pending = Chat(desk, client=member).data("Book Bo")["pending"]

    assert "Book you into Yoga" in pending["summary"]  # the extra argument was dropped
