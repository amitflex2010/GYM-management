# Security and privacy review (Sprint 16)

What was reviewed, what was found, what was changed, and what is accepted. Scope: the code in
this repository at the Sprint 16 release candidate. Not a penetration test.

## Authentication and sessions

* Passwords are hashed with Argon2id. Sessions are random tokens held in an HttpOnly,
  SameSite=Lax cookie, `Secure` in production; only a hash of the token is stored. Sessions end
  after 120 idle minutes or 12 hours. Changing or resetting a password ends the other sessions.
* Five wrong passwords lock the account for 15 minutes; the failure counter is protected by a row
  lock so parallel guesses cannot skip it. Failures look the same whether or not the account exists.
* Invitation and reset links are single-use, expire (72 h / 60 min) and are stored hashed.
  Sending an invitation again replaces the old link; removing a member's portal access revokes it.

## Authorization and tenant boundaries

* Every gym route resolves the person's role in that gym first. A gym that is not yours answers
  404 as if it did not exist; a gym you belong to but may not act in answers 403.
* Composite foreign keys (`tenant_id` + id) make the database refuse a row that points into
  another gym, even if code were wrong.
* Tests walk **every** gym route: as the owner of another gym (all 404, nothing changed), as
  someone with no session (all 401), and as an account holding only the member role (only the
  gym's hours, holidays, branches and rules answer; the list is pinned in
  `test_release.py`, so a new route that opens to members fails the build until someone decides).
* The member portal never takes a member id from the address; the member is found from the
  signed-in account. Booking and cancelling use the same service functions as staff.
* AI access: assistant and MCP tools call the same permission checks as the screens, as the
  signed-in person or a token an owner issued, never wider. Tokens are stored hashed, can be
  revoked, and their calls are audited. Writes by an AI need a confirmation by a person.

## Changes made in this sprint

* Security headers on every API response: `nosniff`, frame denial, no referrer, a data-only
  content policy, and HSTS in production. The web container sets the same for pages.
* Production will not start unless the public address is https (a plain-http production would
  send session cookies unprotected).
* Database statement timeout (30 s) and a bounded connection pool, so a slow query or a burst of
  requests fails fast instead of piling up.
* A production image without test and lint tools, an unprivileged user, and a health check.

## Secrets

* Settings come from `GYMFLOW_*` variables; secrets are `SecretStr` and never printed. A missing
  database password stops startup. `.env` and `.env.production` are ignored by git; only the
  examples with empty values are committed. The database is not published outside the host.
* The scheduler's key is compared in constant time and the endpoint is closed when no key is set.

## Logging, audit and privacy

* Logs allow only a fixed set of fields (method, path without query, status, duration, request
  id, event, user and gym ids). Bodies, passwords, tokens, names, phone numbers and emails are not
  logged. Validation errors name the field and never echo the value.
* Member history records what changed, not the values. Billing is append-only (invoices are voided
  or credited, never edited). AI tool calls and security events are recorded.
* Personal data leaves the system in two places, both optional: email through the SMTP server you
  configure, and assistant questions plus the data its tools read, sent to OpenAI.

## Accepted, and for later

| Item | Decision |
|---|---|
| Members may read gym hours, holidays, branch details, lookup lists and policies | Accepted: it is what the gym shows its members; no personal data. |
| No rate limit beyond account lockout | Put a limit at the reverse proxy (for example 10 sign-ins a minute per address). Not built in. |
| No automatic scan of dependencies | Run `pip-audit` and `npm audit` as part of each release; none was run in this sprint. |
| No metrics endpoint or tracing | Alert from logs and health checks for now. |
| Backups are not encrypted by the script | Encrypt them where they are stored. |
| Two-factor sign-in, single sign-on | Not built. |
| Data deletion and export on request | Members can be archived; there is no hard delete or export tool. Handle requests with an operator. |
