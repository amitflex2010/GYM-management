# Architecture

## Shape

A modular monolith: one React app, one FastAPI service, one PostgreSQL database.

```
Browser -> Vite dev server (proxies /api, /health) -> FastAPI -> PostgreSQL
```

The browser sees a single origin, so no CORS configuration exists.

## API conventions

* Business endpoints are under `/api/v1`. Health probes are unversioned.
* Success: `{"data": ...}`; lists add `"meta": {"page", "page_size", "total"}`.
* Errors: `{"error": {"code", "message", "details", "request_id"}}`.
* Validation errors name the field but never echo the submitted value.
* Every response carries `X-Request-ID`, which also appears in every log line of that request.

## Data model

```
tenants 1 --- * branches
```

| Table | Columns | Constraints |
|---|---|---|
| `tenants` | id, name, slug, status, created_at, updated_at | slug unique, lowercase-hyphen format; name not blank; status `pending` (default), `active`, `suspended`, `deactivated` |
| `branches` | id, tenant_id, name, code, status, created_at, updated_at | tenant required, delete restricted; code unique per tenant, uppercase; name not blank; status `active` (default), `inactive` |

`branches` also has a unique `(tenant_id, id)` so later tables can reference a branch together
with its tenant.

```
users 1 --- * tenant_memberships * --- 1 tenants
users 1 --- * user_sessions
tenant_memberships 1 --- * role_assignments * --- 0..1 branches
users 1 --- * account_tokens
```

An account (`users`) is global. A membership links it to one gym; role assignments apply to the
whole gym or to one branch. Composite foreign keys make a cross-gym assignment impossible.

## Gym lifecycle

| From | To |
|---|---|
| pending | active, deactivated |
| active | suspended, deactivated |
| suspended | active, deactivated |
| deactivated | (final) |

Only platform administrators change status. Gym users can use a gym only while it is `active`;
a pending gym's owner can accept the invitation and sign in, but sees `tenant_unavailable`.

## Accounts and sessions

* Sessions expire after 2 hours idle or 12 hours in total.
* 5 wrong passwords lock the account for 15 minutes.
* Passwords are 12 to 128 characters, hashed with Argon2id.
* Invitations last 72 hours, reset links 60 minutes; both work once, and a newer one
  replaces the older.
* Changing a password ends the other sessions; resetting it ends all of them.
* Accepting an invitation never changes the password of an existing account.
* Deactivating a user in a gym affects only that gym. Deactivating an account (platform) affects
  every gym. Reactivating a user who never accepted leaves them `invited`: resend the invitation.

## Authorization

The gym id in the URL is only a selector: the server checks the signed-in account's membership
on every request. A gym or branch you may not see answers 404.

| Role | Gym and branch read | Create branch | List users | Manage users |
|---|---|---|---|---|
| Gym owner | yes | yes | yes | all roles |
| Gym admin | yes | no | yes | receptionist, trainer, member |
| Receptionist, trainer, member | yes | no | no | no |

Creating branches and listing or managing users need a gym-wide role; a branch-only admin has
read access to that branch. A gym always keeps at least one active owner. Platform
administrators manage gyms and accounts but cannot read gym data.

## Known limitations

* No email delivery (Sprint 13). Production refuses to log links, so invitations and resets
  cannot be delivered there yet.
* No per-IP rate limiting; lockout is per account, so someone can lock another person out.
* The password-reset request can differ slightly in response time for existing accounts.
* No multi-factor authentication and no stored audit trail (security events are logged).
* These are to be reviewed before release (Sprint 16).

## Decisions

* [0001 Modular monolith](adr/0001-modular-monolith.md)
* [0002 Shared database, shared schema](adr/0002-shared-schema-multi-tenancy.md)
* [0003 Synchronous SQLAlchemy](adr/0003-synchronous-sqlalchemy.md)
* [0004 Server-side sessions](adr/0004-server-side-sessions.md)
* [0005 Roles and permissions in code](adr/0005-roles-and-permissions-in-code.md)
