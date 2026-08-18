#!/usr/bin/env bash
# Dharanetra database backup. Works for the SQLite dev default and the
# docker-compose Postgres. Usage: ./infrastructure/backup_db.sh [destination_dir]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SCRIPT_DIR}/../backend/.env"
if [ -f "$ENV_FILE" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

DATABASE_URL="${DATABASE_URL:-sqlite:///./dharanetra.db}"
DEST="${1:-${SCRIPT_DIR}/backups}"
STAMP="$(date +%Y%m%d_%H%M%S)"
mkdir -p "$DEST"

case "$DATABASE_URL" in
  postgres*)
    # postgresql+psycopg://user:pass@host:port/dbname
    URI="${DATABASE_URL#*://}"
    USER="${URI%%:*}"
    REST="${URI#*:}"
    PASS="${REST%%@*}"
    HOST_PORT_DB="${REST#*@}"
    HOST="${HOST_PORT_DB%%:*}"
    PORT_DB="${HOST_PORT_DB#*:}"
    PORT="${PORT_DB%%/*}"
    DB="${PORT_DB#*/}"
    DB="${DB%%\?*}"
    FILE="${DEST}/dharanetra_${STAMP}.dump"
    PGPASSWORD="$PASS" pg_dump -h "$HOST" -p "$PORT" -U "$USER" -Fc "$DB" -f "$FILE"
    echo "Postgres backup -> $FILE"
    ;;
  sqlite*)
    DB_PATH="${DATABASE_URL#sqlite:///}"
    DB_PATH="${DB_PATH#*:}" # handle sqlite:///:memory: style without collapsing
    if [ ! -f "$DB_PATH" ]; then
      echo "No database file at $DB_PATH (nothing to back up)." >&2
      exit 0
    fi
    FILE="${DEST}/dharanetra_${STAMP}.db"
    cp "$DB_PATH" "$FILE"
    echo "SQLite backup -> $FILE"
    ;;
  *)
    echo "Unsupported DATABASE_URL: $DATABASE_URL" >&2
    exit 1
    ;;
esac
