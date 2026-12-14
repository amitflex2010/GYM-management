# 8. AI access through MCP, inside the API, with personal tokens

Status: accepted (Sprint 11)

## Context

AI agents need controlled access to gym data without a second copy of the business rules or of
authorization. Web sign-in uses cookies, which other programs should not hold.

## Decision

* The MCP server runs inside the API process and calls the services directly, using the official
  Python SDK. No separate service and no HTTP calls back into the API.
* Clients authenticate with a token that a staff member issues for themselves in one gym. It has
  no permissions of its own; they are read from the person's roles on every call.
* No tool takes a gym id, so one token cannot reach another gym.
* Only class booking and cancellation can change data, only with an opted-in token, and only
  after a preview and a confirmation code.

## Consequences

* Rules and access checks cannot drift between the web app and agents.
* A leaked token is as powerful as its owner within its limits until revoked or expired.
* The confirmation code proves the summary was produced, not that a person read it; the
  assistant (Sprint 12) must ask.
* OAuth, for clients that cannot send a fixed header, is not supported yet.
