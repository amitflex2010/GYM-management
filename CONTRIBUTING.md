# Contributing

## Workflow

* Work through one sprint work package at a time (roadmap IDs such as `SP2.3`).
* One branch per sprint, named `sprint<N>` (`sprint2`, `sprint3`, ...). Merge into `main` through a
  pull request.
* Commit messages: imperative summary, with the work package id when there is one.
* A work package is done when it meets the roadmap's Definition of Done, including tests,
  tenant and authorization checks, and documentation.

Before opening a pull request:

```sh
docker compose run --rm backend sh -c "ruff check . && ruff format --check . && pytest"
docker compose exec frontend npm run typecheck
docker compose exec frontend npm test
```

## Backend conventions

* A module lives in `app/modules/<name>/`: `models.py`, `schemas.py`, `service.py`, `router.py`.
  Add only the files it needs.
* Routers handle HTTP; services hold business rules and own the transaction; models persist.
* Modules call each other through services, not by querying each other's tables.
* Register new models in `app/db/models.py` and new routers in `app/api/v1/__init__.py`.
* Dependencies are declared with `Annotated[Type, Depends(...)]`.
* Success responses use `DataResponse` or `PageResponse`. Raise `AppError` subclasses for
  expected failures; do not build error bodies by hand.
* Every schema change needs a migration.
* Every route depends on `CurrentAuth`, `require_platform_admin`, `require_gym_wide` or
  `require_in_any_branch`. A public route must be added to `PUBLIC` in `tests/test_authorization.py`.
* With `require_in_any_branch`, limit the query to `context.branch_scope(...)`.
* New permissions go in `app/modules/access/permissions.py`.
* Lock the owning row (gym or account) before its child rows.

## Tenant data

* Every tenant-owned table has a non-null `tenant_id`; branch-scoped tables also have `branch_id`
  with a composite foreign key `(tenant_id, branch_id) -> branches (tenant_id, id)`.
* The tenant comes from the authenticated user on the server, never from a client-supplied value.
* Each tenant-owned API needs a test that another tenant cannot read or change the data.

## Secrets and personal data

* Secrets come from environment variables. Only `.env.example`, with placeholders, is committed.
* A new setting goes in `app/core/config.py`; add it to `.env.example` and
  `docker-compose.yml` if it differs between environments. Secrets use `SecretStr` and
  have no default.
* The one exception to the rule below: outside production, account links are written to the
  log because there is no email delivery yet.
* Never log passwords, tokens, request bodies, query strings or member personal data.
* If a secret is ever committed, rotate it; removing it from a later commit is not enough.
