#!/usr/bin/env bash
# Backs up the sead_identity schema (structure, data, owners and grants) to one file.
# Only reads from the database. Restore the file with restore_identity_schema.sh.
#
# Run with --help for options. The password is read from ~/.pgpass or PGPASSWORD.

set -euo pipefail

readonly root_dir="$(dirname "$(dirname "$(realpath "$0")")")"

usage() {
    cat <<EOF
Usage: $0 [--database NAME] [--host HOST] [--port PORT] [--user USER] [--output FILE]

Connection options default to SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_* in $root_dir/.env,
then to the files in ~/vault (host and user).
The default output file is backups/sead_identity_<database>_<timestamp>.dump.
An existing file is never overwritten.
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
database="${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_DBNAME:-}"
output=""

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
        --host | --port | --user | --database | --output)
            [[ $# -ge 2 ]] || fail "$1 needs a value"
            declare "${1#--}=$2"
            shift 2
            ;;
        *) usage >&2; fail "Unknown option: $1" ;;
    esac
done

[[ -n "$host" && -n "$user" && -n "$database" ]] || fail "--host, --user and --database are required"

output="${output:-$root_dir/backups/sead_identity_${database}_$(date +%Y%m%d_%H%M%S).dump}"
[[ ! -e "$output" ]] || fail "$output already exists"

# The backup holds submitter data, so only the current user may read it.
umask 077
mkdir -p "$(dirname "$output")"

partial="$(mktemp "$output.XXXXXX")"
trap 'rm -f "$partial"' EXIT

pg_dump --host="$host" --port="$port" --username="$user" --dbname="$database" \
    --format=custom --schema=sead_identity --file="$partial"

mv "$partial" "$output"
echo "Backed up sead_identity from $database to $output"
