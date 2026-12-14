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
branches 1 --- * members (home branch)
members 1 --- * member_events, member_documents; 1 --- 0..1 member_photos
```

`tenants 1 --- *` opening_hours, holidays, operating_policies and lookup_values; each row with a
`branch_id` references its branch together with the tenant.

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

| Permission | Owner | Admin | Branch admin | Receptionist, trainer, member |
|---|---|---|---|---|
| Read gym and branch settings | all | all | own branch and gym defaults | own branch(es) and gym defaults |
| Change gym profile and logo | yes | no | no | no |
| Create, activate, deactivate branches | yes | no | no | no |
| Branch details, hours, holidays, rules | all | all | own branch | no |
| Gym-wide hours, holidays, rules, lists | yes | yes | no | no |
| List and manage users | all roles | receptionist, trainer, member | no | no |
| Register and edit members, documents | all | all | own branch | receptionist: own branch |
| Suspend, archive, restore members; delete documents | all | all | own branch | no |

Trainers and the member role have no access to member records yet; trainers get access to
assigned members in Sprint 8.

The full profile (including tax id) is readable by owners and gym-wide admins only. A gym always
keeps at least one active owner. Platform administrators manage gyms and accounts but cannot
read gym data.

## Gym configuration

* **Profile:** contact details, address, tax id, time zone, currency, locale and first day of the
  week. The slug never changes. The logo is a PNG, JPEG or WebP of at most 512 KB, checked by
  content and stored in the database.
* **Branches:** may override the time zone. The code never changes. Deactivating a branch keeps
  its data and existing roles, but no new roles can be given there.
* **Opening hours:** any number of non-overlapping intervals per weekday (0 = Monday), `00:00`
  to `24:00`. Overnight opening is entered as two intervals. A branch follows the gym schedule
  until it saves its own; an empty own schedule means closed.
* **Which hours apply on a date:** branch holiday, then gym holiday, then branch schedule, then
  gym schedule. `configuration.service.hours_on` is the only implementation; check-in (Sprint 7)
  and classes (Sprint 9) must use it.
* **Rules:** branch value, else gym value, else system default. Defaults: check-out not required,
  repeat check-ins ignored for 60 minutes, no check-in outside hours, no grace days, reminder 7
  days before expiry. Grace and reminder are gym-wide only. The rules are stored now and enforced
  by the sprints that use them.
* **Lists (reference data):** payment methods, class categories, trainer specializations,
  exercise categories, document types. New gyms start with defaults. Entries are retired, never
  deleted, so records that use them stay readable.

## Members

A member is a gym's record of a customer. It is separate from login accounts; linking the two is
part of the member portal (Sprint 15).

* **Required:** name, phone and home branch. Member numbers (`M000001`) count up per gym and are
  never reused.
* **Duplicates:** a phone number or email address can belong to only one member of a gym,
  archived members included. The same name and date of birth warns and needs confirmation.
* **Phone numbers** are stored in international form when they can be recognised, using the gym's
  country as the default. Set the country in the gym profile before registering members.
* **Branch scope:** branch-limited staff see members whose home branch is theirs. A duplicate
  message never names a member outside that scope.

| From | To |
|---|---|
| prospect | active, inactive, archived |
| active | inactive, suspended |
| inactive | active, archived |
| suspended | active, inactive |
| archived | inactive |

Suspending needs a reason. Entering or leaving `suspended` or `archived` needs an owner or admin.

* **History:** registration, edits (field names, not values), status changes, photo and document
  changes, with who did it. It is append-only. Memberships and visits join it later.
* **Retention:** members are never deleted. Archiving hides them from lists and freezes the
  record. Erasing personal data on request is not built; decide the policy before release.
* **Files:** photo up to 1 MB (image), up to 20 documents of 5 MB (PDF or image), stored in the
  database. Documents are served as downloads, and only to staff who can manage the member.

## Conventions for status and lookup values

* A **status** drives behaviour, so it is a fixed enum in code with a CHECK constraint.
* A **lookup value** is a gym's own vocabulary, so it lives in `lookup_values`. Other tables
  reference it by id (with `tenant_id`), and only active values may be chosen for new records.

## Known limitations

* No email delivery (Sprint 13). Production refuses to log links, so invitations and resets
  cannot be delivered there yet.
* No per-IP rate limiting; lockout is per account, so someone can lock another person out.
* The password-reset request can differ slightly in response time for existing accounts.
* No multi-factor authentication. Member changes are stored in history; other security events
  are only logged.
* Family members cannot share a phone number.
* A phone registered before the gym's country was set may not match its international form.
* A member visiting another branch is invisible to that branch's staff; check-in (Sprint 7)
  needs a lookup for this.
* Uploaded files are not virus-scanned.
* These are to be reviewed before release (Sprint 16).

## Decisions

* [0001 Modular monolith](adr/0001-modular-monolith.md)
* [0002 Shared database, shared schema](adr/0002-shared-schema-multi-tenancy.md)
* [0003 Synchronous SQLAlchemy](adr/0003-synchronous-sqlalchemy.md)
* [0004 Server-side sessions](adr/0004-server-side-sessions.md)
* [0005 Roles and permissions in code](adr/0005-roles-and-permissions-in-code.md)
