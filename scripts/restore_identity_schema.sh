#!/usr/bin/env bash
# Restores the sead_identity schema from a file made by backup_identity_schema.sh.
# The restore runs in one transaction: if it fails, the database is left unchanged.
#
# Run with --help for options. The password is read from ~/.pgpass or PGPASSWORD.

set -euo pipefail

readonly root_dir="$(dirname "$(dirname "$(realpath "$0")")")"

usage() {
    cat <<EOF
Usage: $0 --file FILE --database NAME [--host HOST] [--port PORT] [--user USER] [--replace]

--database is always required. Other connection options default to
SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_* in $root_dir/.env, then to the files in ~/vault.

--replace  Drop an existing sead_identity schema, with everything in it, before restoring.
           Without it the script stops if the schema exists.

The restore creates the pgcrypto extension if it is missing, so the restoring role needs
CREATE on the database. The roles that own or were granted access to the backed-up objects
must exist.
EOF
}

fail() {
    echo "ERROR: $*" >&2
    exit 1
}

if [[ -f "$root_dir/.env" ]]; then
    set -a
    source "$root_dir/.env"
    set +a
fi

host="${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_HOST:-}"
port="${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PORT:-5432}"
user="${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_USER:-}"
database=""
file=""
replace="no"

# Same fallbacks as schema/create_schema.sh.
if [[ -z "$host" && -f ~/vault/.default.sead.server ]]; then
    host="$(cat ~/vault/.default.sead.server)"
fi
if [[ -z "$user" && -f ~/vault/.default.sead.username ]]; then
    user="$(cat ~/vault/.default.sead.username)"
fi

while [[ $# -gt 0 ]]; do
    case "$1" in
        --help) usage; exit 0 ;;
        --replace) replace="yes"; shift ;;
        --host | --port | --user | --database | --file)
            [[ $# -ge 2 ]] || fail "$1 needs a value"
            declare "${1#--}=$2"
            shift 2
            ;;
        *) usage >&2; fail "Unknown option: $1" ;;
    esac
done

[[ -n "$file" && -n "$database" && -n "$host" && -n "$user" ]] || fail "--file, --database, --host and --user are required"
[[ -r "$file" ]] || fail "Cannot read $file"

# Refuse other dumps, such as a full database dump, which would restore more than sead_identity.
entries="$(pg_restore --list "$file" | grep -v '^;')"
if ! grep -q " SCHEMA - sead_identity " <<<"$entries" || grep -qv " sead_identity " <<<"$entries"; then
    fail "$file is not a backup of only the sead_identity schema"
fi

run_psql() {
    psql -X --host="$host" --port="$port" --username="$user" --dbname="$database" -v ON_ERROR_STOP=1 -q "$@"
}

exists="$(run_psql -tA -c "select count(*) from pg_namespace where nspname = 'sead_identity'")"
# The backup holds only the schema, so it cannot bring the extension that the identity scripts use.
prepare=(-c "create extension if not exists pgcrypto")
if [[ "$exists" != "0" ]]; then
    [[ "$replace" == "yes" ]] || fail "sead_identity already exists in $database. Use --replace to drop it first."
    prepare+=(-c "drop schema sead_identity cascade")
fi

# Convert to SQL first, so a damaged backup file stops the script before the database is touched.
umask 077
sql="$(mktemp)"
trap 'rm -f "$sql"' EXIT
pg_restore --file="$sql" "$file"

run_psql --single-transaction "${prepare[@]}" -f "$sql" >/dev/null

echo "Restored sead_identity in $database from $file"
