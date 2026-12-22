#!/bin/sh
# The whole regression gate: lint, formatting, backend tests, frontend tests, type check, build.
# Run it before every release. Needs the development stack's images (docker compose build).
set -eu
docker compose run --rm backend sh -c "ruff check . && ruff format --check . && pytest -q"
docker compose run --rm frontend sh -c "npx tsc --noEmit && npx vitest run && npm run build"
(cd mobile && npm run typecheck && npm test)
echo "all checks passed"
