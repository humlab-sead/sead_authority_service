#!/usr/bin/env bash
# Rebuilds a SEAD database and puts the authority schema back.
#
# Steps (humlab-sead/sead-deployment#3):
#   1. Create the sead_authority role if it is missing
#   2. Rebuild the database, with the command given after --
#   3. Run authority.sql (not with --skip-authority)
#   4. Check that sead_authority has access
#
# With --skip-authority, the rebuild command must create the authority schema itself, as SEAD
# Change Control does with the change request 20261209_DDL_ADD_AUTHORITY_SCHEMA.
#
# Identities are stored in the identity database, which is never rebuilt, so this script neither
# backs up nor restores them. It stops if the database to rebuild has a sead_identity schema.
#
# Run with --help for options. The password is read from ~/.pgpass or PGPASSWORD.

set -euo pipefail

readonly root_dir="$(dirname "$(dirname "$(realpath "$0")")")"
readonly releases="https://github.com/humlab-sead/sead_authority_service/releases/download"

usage() {
    cat <<EOF
Usage: $0 --database NAME [options] -- REBUILD_COMMAND [ARGS...]

Example:
  $0 --database sead_staging --port <port> --user <admin-user> --rebuild-dir ../sead_change_control -- \\
    ./bin/deploy-staging --create-database --source-type empty --target-db-name sead_staging \\
    --deploy-to-tag <tag> --on-conflict drop --port <port>

--database NAME      Database to rebuild (required). The rebuild command must use the same one.
--host, --port, --user
                     Administrator connection. Defaults: SEAD_AUTHORITY_OPTIONS_DATABASE_* in
                     $root_dir/.env, then the files in ~/vault.
--rebuild-dir DIR    Directory to run the rebuild command in (default: current directory).
--release TAG        Release to take authority.sql from (default: schema-staging).
--sql-dir DIR        Use authority.sql from DIR instead of downloading it.
--skip-authority     Do not download or run authority.sql. Use it when the rebuild command installs
                     the authority schema, so that a different copy does not replace it. The check
                     in step 4 still requires the schema to exist.
--discard-identity-schema
                     Rebuild even though the database has a sead_identity schema, which is then
                     destroyed. Only when there is nothing in it to keep.
--yes                Do not ask for confirmation.
EOF
}

log() { echo "$(date +%H:%M:%S) | $*"; }

fail() {
    echo "ERROR: $*" >&2
    exit 1
}

if [[ -f "$root_dir/.env" ]]; then
    set -a
    source "$root_dir/.env"
    set +a
fi

host="${SEAD_AUTHORITY_OPTIONS_DATABASE_HOST:-}"
port="${SEAD_AUTHORITY_OPTIONS_DATABASE_PORT:-5432}"
user="${SEAD_AUTHORITY_OPTIONS_DATABASE_USER:-}"
[[ -n "$host" || ! -f ~/vault/.default.sead.server ]] || host="$(cat ~/vault/.default.sead.server)"
[[ -n "$user" || ! -f ~/vault/.default.sead.username ]] || user="$(cat ~/vault/.default.sead.username)"
database=""
rebuild_dir="."
release="schema-staging"
sql_dir=""
discard_identity="no"
skip_authority="no"
confirm="yes"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --help) usage; exit 0 ;;
        --yes) confirm="no"; shift ;;
        --discard-identity-schema) discard_identity="yes"; shift ;;
        --skip-authority) skip_authority="yes"; shift ;;
        --database | --host | --port | --user | --release | --rebuild-dir | --sql-dir)
            [[ $# -ge 2 ]] || fail "$1 needs a value"
            option="${1#--}"
            declare "${option//-/_}=$2"
            shift 2
            ;;
        --) shift; break ;;
        *) usage >&2; fail "Unknown option: $1" ;;
    esac
done
rebuild=("$@")

[[ -n "$database" && -n "$host" && -n "$user" ]] || fail "--database, --host and --user are required"
[[ ${#rebuild[@]} -gt 0 ]] || fail "Give the rebuild command after --"
[[ -d "$rebuild_dir" ]] || fail "No such directory: $rebuild_dir"

query() {
    local target="$1" sql="$2"
    psql -X -w --host="$host" --port="$port" --username="$user" --dbname="$target" -v ON_ERROR_STOP=1 -qtA -c "$sql"
}

# A database that does not exist yet has no schema. A failed query stops the script.
has_identity_schema() {
    local found
    found="$(query postgres "select count(*) from pg_database where datname = '$database'")" || exit 1
    [[ "$found" != "0" ]] || return 1
    found="$(query "$database" "select count(*) from pg_namespace where nspname = 'sead_identity'")" || exit 1
    [[ "$found" != "0" ]]
}

work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT

# Fetch the SQL file before anything is changed, so a download problem cannot stop a half-done rebuild.
if [[ "$skip_authority" == "no" ]]; then
    if [[ -z "$sql_dir" ]]; then
        sql_dir="$work_dir"
        curl -fsSL -o "$sql_dir/authority.sql" "$releases/$release/authority.sql" ||
            fail "Cannot download authority.sql from release $release"
    fi
    [[ -s "$sql_dir/authority.sql" ]] || fail "Missing $sql_dir/authority.sql"
    log "authority.sql: $(head -n 1 "$sql_dir/authority.sql")"
fi

if [[ "$discard_identity" == "no" ]] && has_identity_schema; then
    fail "$database has a sead_identity schema, which the rebuild would destroy.
The identity database must never be rebuilt. If there is nothing in this schema to keep, run again
with --discard-identity-schema. Nothing was changed."
fi

if [[ "$confirm" == "yes" ]]; then
    echo "This runs the following command, which is expected to replace the database '$database' on $host:$port:"
    echo "  (in $rebuild_dir) ${rebuild[*]}"
    read -r -p "Type the database name to continue: " answer || answer=""
    [[ "$answer" == "$database" ]] || fail "Not confirmed. Nothing was changed."
fi

log "1/4 Checking the sead_authority role"
if [[ "$(query postgres "select count(*) from pg_roles where rolname = 'sead_authority'")" == "0" ]]; then
    query postgres "create role sead_authority login; grant sead_read to sead_authority"
    log "    Created sead_authority. Set its password before the service uses it: \\password sead_authority"
fi

log "2/4 Rebuilding $database"
(cd "$rebuild_dir" && "${rebuild[@]}") || fail "The rebuild command failed"

if [[ "$skip_authority" == "yes" ]]; then
    log "3/4 Skipping authority.sql: the rebuild command installs the authority schema"
else
    log "3/4 Installing authority"
    psql -X --host="$host" --port="$port" --username="$user" --dbname="$database" -v ON_ERROR_STOP=1 -q \
        -f "$sql_dir/authority.sql" >/dev/null
fi

log "4/4 Checking access"
for schema in public authority; do
    [[ "$(query "$database" "select has_schema_privilege('sead_authority', '$schema', 'usage')")" == "t" ]] ||
        fail "sead_authority has no access to schema $schema"
done

log "Done."
