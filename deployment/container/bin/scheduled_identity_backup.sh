#!/usr/bin/env bash
# Backs up sead_identity from the identity database named in the deployment .env, then deletes old backups.
# Run by sead-identity-backup.timer. Only reads from the database.
#
# Optional settings in .env:
#   SEAD_IDENTITY_BACKUP_HOST       Database host as seen from this host (not from a container).
#   SEAD_IDENTITY_BACKUP_USER       Role that can read sead_identity. Password from ~/.pgpass.
#   SEAD_IDENTITY_BACKUP_DIR        Default: ~/backups/sead_identity
#   SEAD_IDENTITY_BACKUP_KEEP_DAYS  Default: 30

set -euo pipefail

deploy_dir="$(dirname "$(dirname "$(realpath "$0")")")"

set -a
source "$deploy_dir/.env"
set +a

database="${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_DBNAME:?is not set in .env}"
port="${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PORT:-5432}"
host="${SEAD_IDENTITY_BACKUP_HOST:-${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_HOST:?is not set in .env}}"
# These names only resolve inside a container; this script runs on the host.
if [[ "$host" == "host.docker.internal" || "$host" == "host.containers.internal" ]]; then
    host="localhost"
fi

user="${SEAD_IDENTITY_BACKUP_USER:-${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_USER:?is not set in .env}}"
if [[ "$user" == "${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_USER:-}" && -n "${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PASSWORD:-}" ]]; then
    export PGPASSWORD="$SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PASSWORD"
fi

backup_dir="${SEAD_IDENTITY_BACKUP_DIR:-$HOME/backups/sead_identity}"
keep_days="${SEAD_IDENTITY_BACKUP_KEEP_DAYS:-30}"

umask 077
mkdir -p "$backup_dir"
# The deployment user's home is a git repository; keep backup data out of it.
echo '*' >"$backup_dir/.gitignore"

# A failed backup stops the script here, so old backups are only deleted after a new one exists.
"$deploy_dir/bin/backup_identity_schema.sh" --host "$host" --port "$port" --user "$user" --database "$database" \
    --output "$backup_dir/sead_identity_${database}_$(date +%Y%m%d_%H%M%S).dump"

find "$backup_dir" -maxdepth 1 -name 'sead_identity_*.dump' -mtime "+$keep_days" -print -delete
