# The AI assistant

Everyone signed in to the gym may use **Assistant** (web app and member portal). What it can look up or do depends on their role: owners and admins see gym-wide figures, front desk and trainers see what their role may, and members see and book only for themselves. Every tool call is checked against the person's permissions at that moment.

## Turning it on

Set `OPENAI_API_KEY` in `.env` (and optionally `OPENAI_MODEL`), then `docker compose up -d`.
Without a key the screen says the assistant is not set up, and nothing is sent anywhere.

**What goes to OpenAI:** what the person types, earlier turns of that conversation, their role and
branch names, and the results of the tools used, which include member names and, for some
questions, membership and dues details. Tool results already leave out addresses, documents,
notes, health records and full phone numbers. Tell members as your privacy rules require, and
check the provider's data terms before using real data.

## How a message is handled

```
question -> model -> wants a tool? -> run it as the person -> model -> ... -> answer
                                       a change?  -> stop, ask the person to confirm
```

* Tools are those of the [MCP server](mcp.md), so permissions, booking rules and audit are the
  same. Calls are marked "assistant" in the activity list.
* The model is offered only the tools the person's roles can use; each call is checked anyway.
* **Confirmation:** the model never sees the confirmation code. The app shows the summary with
  Confirm and Cancel; confirming runs the change without the model, and the reply is written from
  the tool's answer. Sending another message drops the proposal. It expires after five minutes.
* At most 6 rounds of tools per message, 10 messages a minute, 2,000 characters a message, and
  the last 8 questions as context.
* If the model cannot be reached, nothing from that message is saved.
* A conversation is visible only to the person who had it, in that gym; they can delete it.

## Who uses it for what

| Role | Questions | Changes |
| --- | --- | --- |
| Owner, admin | visits, memberships, dues, classes | book and cancel |
| Receptionist | the same, for their branch | book and cancel |
| Trainer | their own classes and rosters | none |
| Member | not yet: members cannot sign in until the member portal (Sprint 15) | |

## Evaluation

`backend/tests/test_assistant.py` checks the safety rules with a scripted stand-in for the model:
they hold whatever the model says. `backend/tests/test_assistant_evals.py` puts common and
adversarial requests to the real model (tool choice, not inventing data, pressure to skip
confirmation, instructions hidden in a member's name). It costs money and is run on request:

```
docker compose run --rm -e RUN_EVALS=1 backend pytest tests/test_assistant_evals.py -v
```

It uses the key in `.env` and made-up data. Run it after changing the model or the prompt.
