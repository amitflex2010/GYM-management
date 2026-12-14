# 0004 Server-side sessions

**Status:** accepted in Sprint 2

**Decision:** an opaque random token in an HttpOnly, SameSite=Lax cookie (Secure in production);
only its hash is stored. Writes with a foreign `Origin` header are refused.

**Why:** sign-out, deactivation and password resets take effect immediately, and scripts cannot
read the token. Signed tokens (JWT) would need a revocation list to do the same.

**Consequences:** one session lookup per request. Non-browser clients (MCP server, Sprint 11)
will need their own authentication method.
