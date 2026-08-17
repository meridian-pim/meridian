#!/usr/bin/env bash
# Meridian PostgreSQL backup
#
# Custom-format dump (pg_restore). Install as a systemd timer or cron, e.g.:
#   15 3 * * *  /path/to/meridian/scripts/backup.sh
#
# Environment:
#   DATABASE_URL      SQLAlchemy or libpq URL (postgresql+asyncpg:// is accepted)
#                     Password is exported to PGPASSWORD for the dump child only;
#                     it is never placed on pg_dump's argv. Prefer peer auth or
#                     ~/.pgpass (mode 0600) on multi-user hosts.
#   PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE
#                     alternative to DATABASE_URL (libpq defaults)
#   BACKUP_DIR        default /var/backups/meridian (created mode 0700)
#   BACKUP_KEEP_DAYS  default 14
#
# Do not print DATABASE_URL / PGPASSWORD. Restore:
#   pg_restore --dbname=postgresql://USER@HOST/DB meridian-YYYYMMDDTHHMMSS.dump
#
set -euo pipefail
set +x
umask 077

usage() {
  cat <<'EOF'
Usage: backup.sh [--help]

Write a PostgreSQL custom-format dump to
  ${BACKUP_DIR:-/var/backups/meridian}/meridian-YYYYMMDDTHHMMSS.dump
and delete dumps older than ${BACKUP_KEEP_DAYS:-14} days.

Requires DATABASE_URL or libpq variables (PGHOST/PGUSER/PGDATABASE).
Dump files are mode 0600; BACKUP_DIR is mode 0700.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi

BACKUP_DIR="${BACKUP_DIR:-/var/backups/meridian}"
BACKUP_KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"

if [[ ! "$BACKUP_KEEP_DAYS" =~ ^[0-9]+$ ]]; then
  echo "BACKUP_KEEP_DAYS must be a non-negative integer" >&2
  exit 1
fi

if ! command -v pg_dump >/dev/null 2>&1; then
  echo "pg_dump not found in PATH" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

ts="$(date +%Y%m%dT%H%M%S)"
outfile="${BACKUP_DIR}/meridian-${ts}.dump"

export_libpq_from_database_url() {
  if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 is required to use DATABASE_URL; set PGHOST/PGUSER/PGDATABASE instead" >&2
    exit 1
  fi
  # Read the URL from the environment so it never appears on a process argv.
  eval "$(python3 - <<'PY'
import os
import shlex
from urllib.parse import parse_qs, unquote, urlparse

raw = os.environ.get("DATABASE_URL", "")
for needle in (
    "postgresql+asyncpg://",
    "postgresql+psycopg2://",
    "postgresql+psycopg://",
    "postgres+asyncpg://",
):
    if raw.startswith(needle):
        raw = "postgresql://" + raw[len(needle) :]
        break
if raw.startswith("postgres://"):
    raw = "postgresql://" + raw[len("postgres://") :]

parsed = urlparse(raw)
if parsed.scheme not in ("postgresql", "postgres"):
    raise SystemExit("DATABASE_URL must be a postgresql URL")

qs = parse_qs(parsed.query)
host = unquote(parsed.hostname) if parsed.hostname else qs.get("host", [""])[0]
port = str(parsed.port) if parsed.port else qs.get("port", ["5432"])[0]
user = unquote(parsed.username) if parsed.username else qs.get("user", [""])[0]
password = unquote(parsed.password) if parsed.password is not None else None
if password is None:
    password = qs.get("password", [None])[0]
database = unquote(parsed.path.lstrip("/").split("/", 1)[0]) if parsed.path else ""
if not database:
    database = qs.get("dbname", [""])[0]
if not database:
    raise SystemExit("DATABASE_URL is missing the database name")


def emit(name: str, value: str | None) -> None:
    if value:
        print(f"export {name}={shlex.quote(value)}")


emit("PGHOST", host)
emit("PGPORT", port)
emit("PGUSER", user)
emit("PGDATABASE", database)
if password:
    emit("PGPASSWORD", password)
PY
)"
}

if [[ -n "${DATABASE_URL:-}" ]]; then
  export_libpq_from_database_url
fi

if [[ -z "${PGDATABASE:-}" ]]; then
  echo "set DATABASE_URL or PGDATABASE (and PGHOST/PGUSER as needed)" >&2
  exit 1
fi

pg_dump -Fc -f "$outfile"
chmod 600 "$outfile"
unset PGPASSWORD || true

find "$BACKUP_DIR" -maxdepth 1 -type f -name 'meridian-*.dump' \
  -mtime "+${BACKUP_KEEP_DAYS}" -delete

echo "Wrote ${outfile}"
