#!/bin/sh
# Run a .sql file against the Amazon RDS database (uses the connection settings in .env).
# Usage (from the hackeduler/ folder):  ./scripts/run-sql.sh scripts/set-scan-no-except-icargo.sql
set -eu
cd "$(dirname "$0")/.."
[ $# -eq 1 ] && [ -f "$1" ] || { echo "Usage: $0 <file.sql>" >&2; exit 1; }
. ./scripts/_rds.sh
pg psql -v ON_ERROR_STOP=1 -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -f - < "$1"
