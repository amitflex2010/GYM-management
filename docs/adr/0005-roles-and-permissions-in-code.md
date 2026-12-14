# 0005 Roles and permissions in code

**Status:** accepted in Sprint 2

**Decision:** the five gym roles and their permissions are fixed in
`app/modules/access/permissions.py`. The database stores only who holds which role, and where.

**Why:** changes are reviewed and tested like any other code; no gym has asked for custom roles.

**Consequences:** custom roles would need new tables and an administration UI.
