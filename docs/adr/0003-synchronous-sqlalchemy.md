# 0003 Synchronous SQLAlchemy

**Status:** accepted in Sprint 1

**Decision:** synchronous SQLAlchemy sessions with psycopg 3. Endpoints that use the database
are plain `def`, which FastAPI runs in a thread pool.

**Why:** simpler code and tests, no lazy-loading pitfalls of async sessions, and ample for the
expected load.

**Consequences:** concurrency is bounded by the thread and connection pools. Never call blocking
database code from an `async def` endpoint. psycopg 3 also supports async if this changes.
