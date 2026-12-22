# GymFlow

Multi-tenant gym management SaaS. The plan is in
[GymFlow_End_to_End_Sprint_Roadmap.md](GymFlow_End_to_End_Sprint_Roadmap.md).
Current state: **Sprint 16 (release candidate)**. Payments and check-ins are recorded by staff; there
is no payment gateway and no access devices. Members sign in to see their own information. Email
needs setting up first.

## Requirements

Docker with Docker Compose. Node.js 24+ only if you want to run frontend tooling outside Docker.

## Start

```sh
cp .env.example .env        # PowerShell: Copy-Item .env.example .env
# edit .env and set POSTGRES_PASSWORD
docker compose up --build -d --wait
```

Migrations run automatically (the `migrate` service) before the backend starts.

| What | URL |
|---|---|
| Web app | http://localhost:5173 |
| API docs (not in production) | http://localhost:8010/docs |
| Liveness | http://localhost:8010/health/live |
| Readiness (includes database) | http://localhost:8010/health/ready |
| PostgreSQL | localhost:5434 |

Ports are changed in `.env`. All are bound to 127.0.0.1 only.

`docker compose down` stops everything and keeps the data.
`docker compose down -v` also **deletes the database**.

`POSTGRES_PASSWORD` is applied only when the database is first created. Changing it later means
changing it in PostgreSQL too, or recreating the volume.

## First sign-in

Create a platform administrator (you are asked for a password of 12+ characters):

```sh
docker compose run --rm backend python -m app.cli create-platform-admin \
  --email you@example.com --name "Your Name"
```

Then sign in with that account at http://localhost:5173 and choose **Manage gyms**:

1. Create a gym. Your own account is suggested as its owner; change it to invite someone else.
2. No email is sent yet. Copy the owner's link from `docker compose logs backend`
   (the line starting `LOCAL ONLY`) and open it. A new account chooses a password there; an
   existing one leaves it empty.
3. Back under **Manage gyms**, choose **Activate**.

The owner can now sign in at http://localhost:5173 and use **Settings** for the gym profile,
branches, opening hours, holidays, check-in rules and lists, and **Members** to register and
manage members. A new gym already has one branch, named after it; add more if it has more locations. Create membership plans in **Settings**, then add them on a
member's page. Each sale raises an invoice; record payments on the same page. Set tax under
**Settings** before the first sale. **Attendance** checks members in and out. **Staff** invites colleagues, sets
their hours and shows trainers their members; assign a trainer on the member's page. **Classes** holds the timetable, bookings and
waitlists. **Workouts** holds the exercise library and plans. **AI access** issues tokens for
AI assistants ([docs/mcp.md](docs/mcp.md)). **Assistant** answers questions in the app once
`OPENAI_API_KEY` is set in `.env` ([docs/assistant.md](docs/assistant.md)). **Reminders** emails members about expiry, dues and
classes, scheduled by n8n ([docs/automation.md](docs/automation.md)). **Phone app** (`mobile/`) lets members
check in by tapping an NFC tag at the door ([docs/mobile-app.md](docs/mobile-app.md)).

## Finding your way around

After signing in, owners, admins and receptionists land on **Dashboard**: members, check-ins,
renewals and (for owners and admins) collections. **Today** is the front desk's view: opening
hours, classes and check-ins on one line, then who to speak to. Trainers start there. The sidebar
offers only what your role may do (the server checks every request again). Each screen has its own
address, so reload, back and bookmarks work.

## The member portal

A member signs in with their own email and password and sees only their own information: Home
(membership, days left, what they owe), Classes (book, join the waiting list, cancel), Payments
(invoices and payments; there is no online payment, it is taken at the front desk), Visits,
Workouts and Messages. Booking and cancelling follow the same rules as at the front desk (the gym's
limits, eligibility, capacity and waiting list).

Staff with permission to manage members open a member and choose **Invite to the portal**. The
member needs an email address; they get a link to choose a password (the same link flow as staff
invitations) and **Remove access** ends it. The portal never takes a member id from the address:
the member is found from the signed-in account, so there is no one else's record to ask for. The
AI assistant is not offered to members yet.

## Deploying and operating

[docs/operations.md](docs/operations.md) covers deployment (`docker-compose.prod.yml`), updates,
rollback, backup and restore, health checks and incidents.
[docs/security-review.md](docs/security-review.md), [docs/release-notes.md](docs/release-notes.md)
(known limitations and the sign-off checklist) and [docs/user-guide.md](docs/user-guide.md) finish
the set. `scripts/check.sh` runs every check; `scripts/loadcheck.py` is a small load test.

## Everyday commands

```sh
docker compose logs -f backend                       # JSON logs
docker compose run --rm backend pytest               # backend tests (uses <db>_test)
docker compose run --rm backend ruff check .
docker compose run --rm backend ruff format .
docker compose exec frontend npm test
docker compose exec frontend npm run typecheck
```

### Database migrations

```sh
docker compose run --rm backend alembic revision --autogenerate -m "add members"
docker compose run --rm migrate                      # apply
docker compose run --rm backend alembic downgrade -1
```

Review generated migrations before committing; autogenerate misses CHECK constraints.

### Changing dependencies

Backend: edit `backend/requirements*.txt`, then `docker compose up --build -d`.
Frontend: run `npm install <package>` in `frontend/`, then `docker compose up --build -d -V`
(`-V` replaces the container's old `node_modules`).

## Layout

```
backend/
  app/core/       config, logging, errors, responses, middleware
  app/db/         model conventions, session, model registry
  app/modules/    business modules: tenants, identity, access, configuration, members, memberships, billing, attendance, staff, classes, workouts, agents, assistant, notifications
  app/api/        health probes and /api/v1 routers
  migrations/     Alembic
  tests/
frontend/src/     React + TypeScript
docs/             architecture and decision records
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/architecture.md](docs/architecture.md).
