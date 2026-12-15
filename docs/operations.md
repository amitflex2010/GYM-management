# Operations

How to deploy, update, back up, restore and watch GymFlow. Everything here was run against a
throwaway copy before it was written down.

## What runs

| Container | Role | Listens |
|---|---|---|
| `web` | nginx: the built web app, and `/api`, `/health`, `/mcp` passed to the API | `127.0.0.1:GYMFLOW_WEB_PORT` (8080) |
| `backend` | FastAPI, two worker processes | nothing published |
| `db` | PostgreSQL 17, data in the `db-data` volume | nothing published |
| `migrate` | applies database migrations, then exits | - |

The scheduler (n8n) for reminders is optional and is not part of the production file. See
[automation.md](automation.md). Everything else works without it, and without the assistant key.

## First deployment

1. A Linux host with Docker, and a reverse proxy that terminates TLS (Caddy, nginx, a cloud load
   balancer) forwarding your domain to `127.0.0.1:8080`. Pass the original `Host` header through
   unchanged: the cross-site request check compares it with the browser's `Origin`.
2. `cp .env.production.example .env.production` and fill it in. `GYMFLOW_PUBLIC_URL` must be
   `https://...`; the API refuses to start in production otherwise. Use a long random
   `POSTGRES_PASSWORD`. Keep the file out of version control (it is ignored).
3. Start: `docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build`
4. Create the first platform administrator, who then creates gyms in the web app:
   `docker compose -f docker-compose.prod.yml --env-file .env.production run --rm -e GYMFLOW_ADMIN_PASSWORD backend python -m app.cli create-platform-admin --email you@example.com --name "Your Name"`
   (set `GYMFLOW_ADMIN_PASSWORD` in your shell first, so it is not in the command line).
5. Check `https://your-domain/health/ready` answers `{"status":"ready",...}`.

Shorthand used below: `PROD="docker compose -f docker-compose.prod.yml --env-file .env.production"`.

## Updating

1. Back up (below). 2. `git pull` the release. 3. `GYMFLOW_VERSION=<new tag> $PROD up -d --build`.
The `migrate` container runs first; the API only starts when it succeeds. Migrations are applied
while the old API is stopped to restart, so expect a short interruption (seconds).

Tag each release (`GYMFLOW_VERSION`). The previous images stay on the host, which is what makes a
rollback quick.

## Rolling back

Migrations 0001 to 0014 all have a downgrade, and 0013 to 0014 was tested both ways.

* **Code only (no new migration in the release):** set `GYMFLOW_VERSION` back to the previous tag
  and run `up -d`.
* **A release that added migrations:** stop the API (`$PROD stop backend web`), then step the
  database back with the *new* image, which knows how: `$PROD run --rm migrate alembic downgrade -1`
  (repeat once per migration the release added; `alembic current` shows where you are). Then
  start the previous version. Downgrades drop what the migration added, so anything entered into
  those new columns or tables is lost. If in doubt, restore the backup taken before the update.

## Backup and restore

`COMPOSE="$PROD" scripts/backup.sh /path/to/backups` writes a compressed, consistent dump
(`gymflow-<UTC time>.sql.gz`) and refuses to keep an empty or damaged one. Run it from cron, at
least daily, and copy the files off the host. A backup holds every gym's data and personal
details: store it encrypted, with access limited to the operators.

Restore (replaces the data): `$PROD stop backend web`, take a fresh backup of what is there, then
`COMPOSE="$PROD" scripts/restore.sh /path/to/gymflow-....sql.gz`, then `$PROD up -d`. Tested: a
backup was taken, all users were deleted, the restore brought them back.

Do a restore into a spare copy once a quarter. A backup that has never been restored is a hope.
What a restore loses: everything since the backup. Members' photos and documents are in the
database, so they are covered by the same backup.

## Health, logs and alerting

* `/health/live`: the process is up (never touches the database). `/health/ready`: the database
  answers; returns 503 `not_ready` otherwise. Point the load balancer and the uptime monitor at
  `/health/ready`. Containers have built-in health checks.
* Logs are JSON lines on stdout (`docker compose logs backend`). Every request logs one line with
  `request_id`, method, path (never the query string), status and duration; the id is also in the
  `X-Request-ID` response header, so a user's report can be found. Request bodies, passwords,
  tokens and personal data are never logged. Security events (sign-in, invitations, role changes,
  member portal access) log under `event`. Ship the logs somewhere that keeps them.
* There is no metrics endpoint yet. Alert on: `/health/ready` failing for 2 minutes; more than a
  few `"status_code": 5xx` lines in 5 minutes; `duration_ms` above 2000 repeatedly; `Unhandled
  error` in the logs; disk space on the database volume; the age of the newest backup.

## Limits and settings

| Setting | Default | Meaning |
|---|---|---|
| `GYMFLOW_DB_STATEMENT_TIMEOUT_SECONDS` | 30 | a query running longer is stopped |
| `GYMFLOW_DB_POOL_SIZE` / `_OVERFLOW` | 10 / 10 | connections per API process (x2 processes) |
| `GYMFLOW_DB_POOL_WAIT_SECONDS` | 10 | how long a request waits for a connection before failing |
| `GYMFLOW_SESSION_IDLE_MINUTES` / `_ABSOLUTE_HOURS` | 120 / 12 | when a sign-in ends |
| `GYMFLOW_LOGIN_MAX_FAILURES` / `_LOCKOUT_MINUTES` | 5 / 15 | account lock after bad passwords |

PostgreSQL's `max_connections` (100 by default) must exceed 2 x (pool + overflow) = 40 with room
to spare. Outgoing email waits at most 15 seconds, the assistant 45 seconds with one retry.

## When things go wrong

* **Nobody can load the site:** `$PROD ps`, then `$PROD logs web backend`. Web healthy but
  `/health/ready` 503 means the database: check `db` and its disk.
* **Everyone is signed out or sign-in loops:** the public URL is not https, or the proxy changes
  the `Host` header. The cookie is `Secure` in production.
* **"Cross-site request refused":** `GYMFLOW_PUBLIC_URL` does not match what people type.
* **Emails not arriving:** SMTP is not set (the link is then only in the API log); check the
  SMTP variables and `docker compose logs backend`. Invitations can be sent again from the app.
* **Assistant says it is not available:** no `OPENAI_API_KEY`, or OpenAI is down. Nothing else is
  affected.
* **Suspected data exposure:** treat as an incident. Stop the web container, preserve the logs,
  find the `request_id`s and `tenant_id`s involved, notify the affected gym owners, rotate
  `POSTGRES_PASSWORD`, `AUTOMATION_KEY` and any AI access tokens (owners can revoke those in the
  app), and ask everyone to change passwords. Write down the timeline while you remember it.

## Incident checklist

Acknowledge and name one person in charge. State what is affected in one sentence. Stabilise
(roll back, stop the component, restore) before diagnosing. Tell customers what they need to
know, plainly. After: write what happened, why, and what changes, without blaming a person.
