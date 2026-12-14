# 0002 Shared database, shared schema

**Status:** accepted (roadmap section 4)

**Decision:** all tenants share tables; rows carry `tenant_id`.

**Why:** simplest to operate and migrate at the expected early scale.

**Consequences:** isolation depends on the application resolving the tenant on the server,
composite foreign keys against cross-tenant references, and isolation tests on every module.
PostgreSQL Row-Level Security will be considered as a second layer after Sprint 2.
