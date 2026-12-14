# ADR 0009: AI assistant

Status: accepted (Sprint 12)

## Context

Staff should be able to ask about their gym and make bookings in plain words, without the model
becoming a way around permissions or changing records on its own.

## Decision

* A small LangGraph workflow runs inside the API process with an OpenAI chat model.
* Its only abilities are the MCP server's tools, called in-process as the signed-in person. The
  caller is set by the server, never taken from a request or from the model.
* A change ends the workflow. The confirmation code stays on the server; the person's click runs
  the change without the model.
* Conversations are stored per person and gym. The feature is off without an API key.

## Consequences

* One permission, rule and audit path for web, MCP and assistant.
* Gym data reaches OpenAI when the assistant is used; deployers must accept that and tell members.
* Answers can be wrong. The safety rules do not depend on the model; helpfulness does, and is
  measured by the evaluation set.
* A request holds a server thread while the model answers. Move to background jobs if usage grows.
