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
membership_plans 1 --- * subscriptions * --- 1 members
subscriptions 1 --- * subscription_freezes; 1 --- 0..1 live invoice
invoices 1 --- * invoice_lines, credit_notes; payments 1 --- * refunds
payments * --- * invoices (through allocations)
members 1 --- * visits * --- 1 branches
tenant_memberships 1 --- 0..1 staff_profiles; 1 --- * staff_shifts, trainer_assignments
members 1 --- * trainer_assignments
class_types 1 --- * class_sessions 1 --- * class_bookings * --- 1 members
workout_plans 1 --- * workout_plan_versions 1 --- * workout_assignments * --- 1 members
workout_assignments 1 --- * workout_logs; members 1 --- * body_measurements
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
| Define membership plans | all | all | no | no |
| Sell, renew, change plan, freeze | all | all | own branch | receptionist: own branch |
| Cancel, suspend, extend, change price, backdate | all | all | own branch | no |
| See invoices and dues, take payments, raise charges | all | all | own branch | receptionist: own branch |
| Void, credit, refund, discount, financial reports | all | all | own branch | no |
| Tax settings | all | all | no | no |
| Check in and out, see attendance | all | all | own branch | receptionist: own branch |
| Admit an ineligible member, cancel an earlier day's check-in | all | all | own branch | no |
| See colleagues and the rota | all | all | own branch | receptionist: own branch |
| Edit staff details and hours | all | not owners or admins | own branch's receptionists and trainers | no |
| Assign a trainer to a member | all | all | own branch | receptionist: own branch |
| See assigned members (limited) | - | - | - | trainer |
| Class types and booking rules | all | all | no | no |
| Schedule and cancel classes | all | all | own branch | no |
| Book, cancel a booking, mark attendance | all | all | own branch | receptionist: own branch |
| See own classes and mark attendance | - | - | - | trainer |
| Exercise library and workout plans | edit any | edit own (gym-wide: any) | no | trainer: edit own |
| A member's plan, workouts, measurements | all | own branch | no | trainer: assigned members |

Trainers and the member role have no access to member records; trainers have only the limited
view under Staff and trainers below.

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

## Membership plans and subscriptions

A **plan** is what the gym sells: name, length (days or months), price in the gym's currency,
benefits, the branches where it is valid (none listed means all) and how many days may be frozen.
A **subscription** is one sale to one member. ("Membership" in the code means a user's link to a
gym.) A subscription copies the plan's terms, so editing or retiring a plan never changes it.

* **Dates** are inclusive and in the gym's time zone. One month from 5 March ends 4 April; where
  the next month is too short it ends on that month's last day.
* **Status is derived, never stored:** scheduled, active, frozen, suspended, expired, cancelled or
  changed. Nothing has to run at midnight for it to be correct.
* **No overlaps.** A member has at most one running subscription on any day, enforced by the
  database. A renewal starts the day after the current one ends.
* **Freeze:** the member's pause. The end date and any queued renewal move out by the same days.
  One pending freeze at a time, within the plan's allowance.
* **Suspend:** access withheld with a reason; the end date does not move.
* **Extend:** adds days with a reason, for example after a closure.
* **Change plan (upgrade or downgrade):** the old period ends and the new one starts today. Credit
  for unused days is settled with billing (Sprint 6). A queued renewal must be cancelled first.
* **Cancel:** access stops today. Refunds are settled with billing.
* **Selling** makes a prospect or inactive member active. Suspended and archived members cannot
  buy. A member with a running or queued subscription cannot be archived.
* **May this member train?** `memberships.rules.entitlement` is the single answer: an active
  member with an active subscription, or one that ended within the branch's grace days. Check-in
  (Sprint 7) must use it and also check the subscription's branches.
* **Renewal lists** (ending soon; ended and not renewed) are computed on request. Sending
  reminders needs a daily job, which comes with notifications (Sprint 11).

## Billing

See [ADR 6](adr/0006-append-only-billing.md) for why records are only ever added.

* **Invoices** are raised automatically when a membership is sold, renewed or changed, and by
  hand for other charges. They snapshot the seller, tax and lines. Numbers (`INV-000001`) count up
  per gym; receipts (`RCP-`) and credit notes (`CN-`) likewise.
* **Tax** is one rate per gym, either included in prices or added on top. A change affects new
  invoices only.
* **Status:** due, partially paid, paid, credited or void, all calculated.
* **Payments** pay the invoice named, then the oldest dues. Anything left is the member's credit,
  applied to the next invoice automatically. A reference may be used once per payment method.
* **Corrections:** *void* an invoice raised by mistake (money paid on it returns to credit); a
  *credit note* reduces what is owed; a *refund* returns money, using unused credit first.
* **Memberships:** cancelling one that has not started voids its invoice. Cancelling or changing
  a running one does not; give a credit note if something should be written off.
* **Reports** cover a period of up to a year: collected, refunded, invoiced, credited, by method,
  plus what is outstanding now. Dues are listed by member.

## Attendance

See [ADR 7](adr/0007-check-in-and-devices.md) for the device boundary.

* **Allowed in:** an active member whose membership is active (or lapsed within the grace days),
  is valid at this branch, and while the branch is open. A branch with no opening hours entered
  is not restricted by time. Otherwise the check-in is refused with the reason.
* **Override:** an owner or admin may admit a refused member with a reason, which stays on the
  visit. Suspended and archived members cannot be admitted.
* **Repeats:** a second check-in at the same branch within the repeat window (default 60 minutes)
  returns the first visit, unless the member has checked out since. Concurrent requests are
  serialised by the gym lock.
* **Check-out** is optional and possible for 24 hours. A forgotten one stays empty.
* **Visitors:** the desk searches its own branches' members freely and finds others only by exact
  member number or phone number. A visit belongs to the branch where it happened.
* **Counts** are calculated from visits, by the branch's local date; cancelled ones are left out.

## Staff and trainers

* **Staff** are gym users with a role other than member. Roles and branches are managed as before;
  a staff profile adds job, engagement status, notes, skills and specializations. Notes, phone and
  dates are shown only to those who may edit the profile.
* **Working hours** are a weekly pattern per branch. Refused: two of one person's shifts
  overlapping (also across branches) and shifts where they have no role. Reported, not refused:
  outside opening hours, on leave, account not active, role since removed, inactive branch.
* **Trainers:** a member has at most one at a time; changing or removing keeps the history with
  who and why. A trainer can be assigned when their account and engagement are active and their
  role covers the member's home branch. If that stops being true, the member's page says so.
  Ending an engagement ends the assignments and removes the hours; it does not disable sign-in.
* **What a trainer sees:** only members assigned to them: name, number, phone, emergency contact,
  whether the membership allows training, and recent visits. No address, documents or billing.

## Classes

* A **class type** sets the name, length and usual places. A **session** is one class on one date
  at one branch, with a trainer and optional room. "Weekly until" creates a session per week, up
  to a year, and reports the dates skipped. To move a class, cancel it and schedule it again.
* **Refused:** a trainer or room taken at that time (also enforced by the database), a time when
  the branch is closed, a trainer who cannot train there, the past. **Flagged** later: trainer no
  longer available, branch now closed, outside the trainer's working hours.
* **Booking** (by staff) needs an active member whose membership covers the class date at that
  branch; grace days count only for today's classes. Refused too: an overlapping class, the daily
  or upcoming limit, or booking earlier than allowed. Rules and their defaults: 14 days ahead,
  2 classes a day, 10 upcoming bookings, 20 waitlist places, late within 120 minutes.
* **Waitlist:** first come, first served. A freed place goes automatically to the first waiting
  member who is still eligible, until the class starts.
* **Cancelling** a booking is possible until the start and marked late inside the cut-off; there
  is no penalty. Cancelling a class cancels its bookings. After the start, staff may still book a
  walk-in if there is a place.
* **Class attendance** (attended, no show) is kept on the booking, separate from gym visits. It
  opens 30 minutes before the start; after 7 days only owners and admins change it.

## Workouts

* The **exercise library** and **plans** are shared by the whole gym. Their author, or an owner or
  gym-wide admin, may change them. Media is a web link; files are not stored.
* A plan has 1 to 14 days of exercises with sets, reps, time, weight, rest and a note. Changed days
  make a new **version**; old versions are never edited.
* A member follows at most one plan, at a fixed version. Staff move them to a newer version or
  another plan; earlier assignments stay as history.
* **Recording** a workout: one day of the plan on one date while the member had it, with skipped
  exercises, effort (1-5) and feedback. **Measurements:** weight, body fat, waist, chest, hips,
  arm and thigh. Mistakes are removed with a reason, not deleted.
* These are health-related, so only the member's assigned trainer, and owners and admins at the
  member's branch, can see them. A new trainer sees the history; the old one loses access.
* Staff record on the member's behalf. Members see and record their own in the member portal
  (Sprint 15).

## AI access (MCP)

AI assistants reach the gym through an MCP endpoint in the API process, `/mcp`, which calls the
same services and permission checks as the web app. See [mcp.md](mcp.md) for the tools and
[ADR 0008](adr/0008-mcp-access.md) for why it works this way.

## Assistant

A LangGraph workflow in the API process asks an OpenAI model which MCP tools to call, runs them
in-process as the signed-in person, and stops for confirmation before any change. See
[assistant.md](assistant.md).

## Reminders

The notifications module records and sends member reminders; n8n only triggers its runs. See
[automation.md](automation.md).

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
* Invoices have not been checked against any country's tax invoice rules, and there is no
  printable or emailed copy.
* Staff need a user account. Working hours repeat weekly; there are no dated time off,
  one-off shifts or trainer session bookings.
* Members cannot book for themselves, and nobody is told about a waitlist place or a cancelled
  class (Sprint 11). No penalty for late cancellation or no-show, and no paid classes.
* A trainer's classes are compared by clock time, even across branches in different zones.
* Workout days are not tied to weekdays, so progress shows workouts per week, not against a
  target.
* One tax rate per gym. No pro-rata credit is worked out when a plan changes.
* Memberships sold before Sprint 6 have no invoice until someone creates one.
* Plan prices have two decimals. Changing the gym's currency re-labels plan prices without
  converting them; sold subscriptions keep their currency.
* A phone registered before the gym's country was set may not match its international form.
* A member visiting another branch is visible to its desk only through the check-in search.
* The check-out required rule is stored but nothing enforces it; there is no automatic
  check-out. Refused check-ins are not recorded.
* Uploaded files are not virus-scanned.
* These are to be reviewed before release (Sprint 16).

## Decisions

* [0001 Modular monolith](adr/0001-modular-monolith.md)
* [0002 Shared database, shared schema](adr/0002-shared-schema-multi-tenancy.md)
* [0003 Synchronous SQLAlchemy](adr/0003-synchronous-sqlalchemy.md)
* [0004 Server-side sessions](adr/0004-server-side-sessions.md)
* [0005 Roles and permissions in code](adr/0005-roles-and-permissions-in-code.md)
