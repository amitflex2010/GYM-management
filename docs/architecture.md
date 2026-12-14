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

The rules for moving between tenant statuses are defined in Sprint 2.
There are deliberately no tenant or branch APIs until authentication exists.

## Decisions

* [0001 Modular monolith](adr/0001-modular-monolith.md)
* [0002 Shared database, shared schema](adr/0002-shared-schema-multi-tenancy.md)
* [0003 Synchronous SQLAlchemy](adr/0003-synchronous-sqlalchemy.md)
