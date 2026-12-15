# GymFlow 1.0 release candidate

## What is in it

* **Platform and gyms:** a platform administrator creates and activates gyms; each gym is fully
  separated from the others. Owners invite staff and set their roles per branch.
* **Gym setup:** profile, branches, opening hours and holidays, policies, lookups, regional settings.
* **Members:** registration, status, photo, documents, history, optional reminder choices.
* **Memberships and billing:** plans, subscriptions (freeze, extend, change, cancel), invoices,
  payments, credit notes, refunds, dues and financial reports. Billing records are append-only.
* **Attendance:** check-in and out, eligibility rules, overrides with a reason, visit history.
* **Staff:** trainers, rota, assignment of members to trainers.
* **Classes:** types, scheduling, booking, waiting list, cancellation cut-off, attendance.
* **Workouts:** exercise library, plans with versions, assignments, logs, measurements.
* **AI:** assistant in the staff portal and MCP access for AI tools, both under real permissions.
* **Reminders:** expiry, dues and class emails scheduled by n8n.
* **Admin portal** for staff and a **member portal** for members (membership, classes, payments,
  visits, workouts, messages), usable on a phone.

## Known limitations

* No payment gateway: payments are recorded by staff; members cannot pay online.
* No access-control devices (turnstiles, card readers): check-in is by staff.
* No AI assistant for members. No push notifications or SMS: email only.
* No two-factor sign-in, single sign-on, hard delete or data export tool.
* No built-in rate limiting, metrics endpoint or dependency scan (see security-review.md).
* Single region, one database; no high availability. Recovery is from backup.
* The class timetable runs several queries per class; it is fast at normal sizes (about 40 ms for
  a week) but is the first place to look at very large timetables.
* Sign-in takes about 120 ms of CPU (Argon2, on purpose). Twenty people signing in at the same
  second take several seconds each on a single worker; ordinary use does not do that.

## Measured (development stack, one worker, a laptop; production runs two)

One person: screens answer in 20 to 40 ms. Twenty people using the busiest screens at once
(`scripts/loadcheck.py 20 10`, 1020 requests): no failures, slowest 5 percent under 1.1 s.

## Verified

Backend tests (including a whole-business scenario and a walk of every route per role), frontend
tests, type check and build: `scripts/check.sh`. Backup, restore and a migration rollback were run
on the production images. See [operations.md](operations.md) and
[security-review.md](security-review.md).

## Sign-off checklist

- [ ] `scripts/check.sh` passes on the release commit.
- [ ] `docker compose -f docker-compose.prod.yml ... up -d --build` starts clean on a test host;
      `/health/ready` is ready; the web app loads over https through the real proxy.
- [ ] A backup was taken and restored into a spare database this quarter.
- [ ] `pip-audit` and `npm audit` reviewed; nothing critical open (or accepted in writing).
- [ ] `.env.production` is filled in, not committed, readable only by operators.
- [ ] Reverse proxy passes `Host` unchanged, redirects http to https, has a sign-in rate limit.
- [ ] Alerts exist for readiness, 5xx rate, disk and backup age; someone is on the receiving end.
- [ ] Platform administrator created; first gym created and an owner has signed in.
- [ ] Known limitations above read and accepted by the product owner.
- [ ] Release tagged, previous images kept for rollback.

Signed off by: ______________________   Date: ______________
