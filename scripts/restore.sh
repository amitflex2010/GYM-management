#!/bin/sh
# Replaces the database's contents with a backup made by backup.sh. Destructive: stop the API
# first (docker compose stop backend web) and keep a fresh backup of what is there now.
# Usage: scripts/restore.sh backups/gymflow-....sql.gz
set -eu
COMPOSE=${COMPOSE:-docker compose}
FILE=${1:?give the backup file}
gzip -t "$FILE"
gzip -dc "$FILE" | $COMPOSE exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -q'
echo "restored from $FILE"
