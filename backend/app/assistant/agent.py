"""The LangGraph workflow: the model asks for tools, the tools run, until it has an answer.

Tools are those of the MCP server, called in-process as the signed-in person. A change stops the
graph: the model is never given the confirmation code, so only the person can carry it out.
"""

import json
import uuid
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from mcp.client.client import Client
from mcp.server.mcpserver import MCPServer

from app.assistant.prompt import CHANGES

MAX_ROUNDS = 6
CODE = "confirmation_code"


class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    rounds: int
    pending: dict | None


@dataclass(frozen=True)
class Turn:
    messages: list[AnyMessage]  # only those added by this turn
    pending: dict | None


def _text(result) -> str:
    return "".join(getattr(part, "text", "") for part in result.content)


async def _schemas(client: Client, names: list[str]) -> list[dict]:
    """The MCP tools in the model's format, without the confirmation code."""
    schemas = []
    for tool in (await client.list_tools()).tools:
        if tool.name not in names:
            continue
        parameters = dict(tool.input_schema)
        parameters["properties"] = {
            k: v for k, v in parameters.get("properties", {}).items() if k != CODE
        }
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": parameters,
                },
            }
        )
    return schemas


async def _run_tool(client: Client, call: dict, names: list[str], pending: dict | None):
    """(what the model is told, the change now waiting)."""
    name = call["name"]
    if name not in names:
        return "That tool is not available to this person.", pending
    if name in CHANGES and pending:
        return "Only one change can be proposed at a time.", pending
    arguments = {k: v for k, v in call["args"].items() if k != CODE}
    result = await client.call_tool(name, arguments)
    text = _text(result)
    if name not in CHANGES or result.is_error:
        return text, pending
    preview = json.loads(text)
    pending = {
        "id": uuid.uuid4().hex,
        "tool": name,
        "arguments": arguments,
        "code": preview[CODE],
        "summary": preview["summary"],
    }
    told = {"status": "waiting_for_the_person_to_confirm", "summary": preview["summary"]}
    return json.dumps(told), pending


async def run_turn(
    server: MCPServer,
    model: Any,
    names: list[str],
    system: str,
    history: list[AnyMessage],
) -> Turn:
    async with Client(server) as client:
        bound = model.bind_tools(await _schemas(client, names))

        async def think(state: State):
            reply = await bound.ainvoke([SystemMessage(system), *state["messages"]])
            return {"messages": [reply], "rounds": state["rounds"] + 1}

        async def act(state: State):
            pending = state["pending"]
            answers = []
            for call in state["messages"][-1].tool_calls:
                if state["rounds"] > MAX_ROUNDS:
                    told = "Too many steps. Stop and answer with what you have."
                else:
                    told, pending = await _run_tool(client, call, names, pending)
                answers.append(ToolMessage(told, tool_call_id=call["id"], name=call["name"]))
            return {"messages": answers, "pending": pending}

        def ask(state: State):
            summary = state["pending"]["summary"]
            return {"messages": [AIMessage(f"Please confirm: {summary}")]}

        def give_up(state: State):
            return {"messages": [AIMessage("I could not finish that. Try asking more simply.")]}

        def after_thinking(state: State):
            return "act" if state["messages"][-1].tool_calls else END

        def after_acting(state: State):
            if state["pending"]:
                return "ask"
            return "give_up" if state["rounds"] > MAX_ROUNDS else "think"

        graph = StateGraph(State)
        for name, node in (("think", think), ("act", act), ("ask", ask), ("give_up", give_up)):
            graph.add_node(name, node)
        graph.add_edge(START, "think")
        graph.add_conditional_edges("think", after_thinking, ["act", END])
        graph.add_conditional_edges("act", after_acting, ["ask", "give_up", "think"])
        graph.add_edge("ask", END)
        graph.add_edge("give_up", END)
        done = await graph.compile().ainvoke(
            {"messages": history, "rounds": 0, "pending": None},
            {"recursion_limit": 4 * MAX_ROUNDS},
        )
    return Turn(done["messages"][len(history) :], done["pending"])


async def carry_out(server: MCPServer, pending: dict) -> str:
    """Runs a confirmed change and says what happened, from the tool's answer alone."""
    async with Client(server) as client:
        result = await client.call_tool(
            pending["tool"], pending["arguments"] | {CODE: pending["code"]}
        )
    text = _text(result)
    if result.is_error:
        reason = text.split(": ", 2)[-1]
        return f"That was not done. {reason}"
    outcome = json.loads(text)
    if pending["tool"] in ("cancel_booking", "cancel_my_booking"):
        late = " It was recorded as late." if outcome.get("late") else ""
        return f"Done. The booking is cancelled.{late}"
    if outcome.get("result") == "waitlisted":
        return "Done. The class is full, so they are on the waitlist."
    return "Done. They are booked."
