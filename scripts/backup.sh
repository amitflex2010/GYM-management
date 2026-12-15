#!/bin/sh
# Writes a compressed, consistent copy of the database to the folder given (default ./backups).
# Usage: scripts/backup.sh [folder]     Production: COMPOSE="docker compose -f docker-compose.prod.yml --env-file .env.production" scripts/backup.sh
set -eu
COMPOSE=${COMPOSE:-docker compose}
DIR=${1:-backups}
mkdir -p "$DIR"
FILE="$DIR/gymflow-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
# The credentials come from the container's own environment, so none are passed on this line.
$COMPOSE exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --clean --if-exists' | gzip > "$FILE"
# An empty or truncated dump is worse than none: refuse it.
gzip -t "$FILE"
[ "$(gzip -dc "$FILE" | wc -c)" -gt 1000 ] || { rm -f "$FILE"; echo "backup looks empty" >&2; exit 1; }
echo "$FILE"
