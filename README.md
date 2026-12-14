# GymFlow

Multi-tenant gym management SaaS. The plan is in
[GymFlow_End_to_End_Sprint_Roadmap.md](GymFlow_End_to_End_Sprint_Roadmap.md).
Current state: **Sprint 4 (member management)**. No memberships or billing yet.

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

Then use the API docs at http://localhost:8010/docs:

1. `POST /api/v1/auth/login` with that account.
2. `POST /api/v1/platform/tenants` to create a gym and invite its owner.
3. No email is sent yet. Copy the owner's link from `docker compose logs backend`
   (the line starting `LOCAL ONLY`) and open it to choose a password.
4. `POST /api/v1/platform/tenants/{id}/activate`.

The owner can now sign in at http://localhost:5173 and use **Settings** for the gym profile,
branches, opening hours, holidays, check-in rules and lists, and **Members** to register and
manage members (add a branch first).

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
  app/modules/    business modules: tenants, identity, access, configuration, members
  app/api/        health probes and /api/v1 routers
  migrations/     Alembic
  tests/
frontend/src/     React + TypeScript
docs/             architecture and decision records
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/architecture.md](docs/architecture.md).
