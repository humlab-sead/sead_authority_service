#!/usr/bin/env bash
# Rebuilds a SEAD database and puts the Authority Service schemas back, keeping issued identities.
#
# Steps (humlab-sead/sead-deployment#3):
#   1. Back up sead_identity
#   2. Create the sead_authority role if it is missing
#   3. Rebuild the database, with the command given after --
#   4. Run authority.sql
#   5. Restore sead_identity from the backup
#   6. Run sead_identity.sql
#   7. Check that the identity rows and the access grants are in place
#
# Stop identity requests (for example by stopping the Authority Service) while this runs:
# identities issued after the backup are lost.
#
# Run with --help for options. The password is read from ~/.pgpass or PGPASSWORD.

set -euo pipefail

readonly root_dir="$(dirname "$(dirname "$(realpath "$0")")")"
readonly releases="https://github.com/humlab-sead/sead_authority_service/releases/download"

usage() {
    cat <<EOF
Usage: $0 --database NAME [options] -- REBUILD_COMMAND [ARGS...]

Example:
  $0 --database sead_staging --port 9033 --user humlab_admin --rebuild-dir ../sead_change_control -- \\
    ./bin/deploy-staging --create-database --source-type empty --target-db-name sead_staging \\
    --deploy-to-tag @2026.10 --on-conflict drop --port 9033

--database NAME      Database to rebuild (required). The rebuild command must use the same one.
--host, --port, --user
                     Administrator connection. Defaults: SEAD_AUTHORITY_OPTIONS_DATABASE_* in
                     $root_dir/.env, then the files in ~/vault.
--rebuild-dir DIR    Directory to run the rebuild command in (default: current directory).
--release TAG        Release to take the SQL files from (default: schema-staging).
--sql-dir DIR        Use authority.sql and sead_identity.sql from DIR instead of downloading them.
--backup-dir DIR     Where to write the backup (default: $root_dir/backups).
--backup-file FILE   Restore this backup instead of taking a new one. Use it to run again after a
                     failure, when the database no longer holds the identities.
--no-identity-data   There are no identities to keep: take no backup and restore nothing.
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
backup_dir="$root_dir/backups"
backup_file=""
identity_data="yes"
confirm="yes"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --help) usage; exit 0 ;;
        --yes) confirm="no"; shift ;;
        --no-identity-data) identity_data="no"; shift ;;
        --database | --host | --port | --user | --release | --rebuild-dir | --sql-dir | --backup-dir | --backup-file)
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
[[ -z "$backup_file" || -r "$backup_file" ]] || fail "Cannot read $backup_file"
[[ -z "$backup_file" || "$identity_data" == "yes" ]] || fail "--backup-file and --no-identity-data exclude each other"

connection=(--host "$host" --port "$port" --user "$user")

query() {
    local target="$1" sql="$2"
    psql -X -w --host="$host" --port="$port" --username="$user" --dbname="$target" -v ON_ERROR_STOP=1 -qtA -c "$sql"
}

run_sql_file() {
    psql -X --host="$host" --port="$port" --username="$user" --dbname="$database" -v ON_ERROR_STOP=1 -q -f "$1" >/dev/null
}

has_identity_schema() {
    [[ "$(query postgres "select count(*) from pg_database where datname = '$database'")" != "0" ]] &&
        [[ "$(query "$database" "select count(*) from pg_namespace where nspname = 'sead_identity'")" != "0" ]]
}

# One "table=rows" line per identity table. The record of applied scripts may grow in step 6.
identity_rows() {
    query "$database" "select relname || '=' || (xpath('/row/c/text()', query_to_xml(
            format('select count(*) c from sead_identity.%I', relname), false, true, '')))[1]::text
        from pg_class
        where relnamespace = 'sead_identity'::regnamespace and relkind = 'r' and relname <> 'schema_migrations'
        order by relname"
}

work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT

# Fetch the SQL files before anything is changed, so a download problem cannot stop a half-done rebuild.
if [[ -z "$sql_dir" ]]; then
    sql_dir="$work_dir"
    for name in authority.sql sead_identity.sql; do
        curl -fsSL -o "$sql_dir/$name" "$releases/$release/$name" || fail "Cannot download $name from release $release"
    done
fi
for name in authority.sql sead_identity.sql; do
    [[ -s "$sql_dir/$name" ]] || fail "Missing $sql_dir/$name"
    log "$name: $(head -n 1 "$sql_dir/$name")"
done

# Step 1 is checked before asking, and before the database is touched.
if [[ "$identity_data" == "yes" && -z "$backup_file" ]] && ! has_identity_schema; then
    fail "$database has no sead_identity schema. Give --backup-file to restore an earlier backup, or --no-identity-data if there is nothing to keep."
fi

if [[ "$confirm" == "yes" ]]; then
    echo "This runs the following command, which is expected to replace the database '$database' on $host:$port:"
    echo "  (in $rebuild_dir) ${rebuild[*]}"
    echo "Identity requests must be stopped until the script has finished."
    read -r -p "Type the database name to continue: " answer || answer=""
    [[ "$answer" == "$database" ]] || fail "Not confirmed. Nothing was changed."
fi

rows_before=""
if [[ "$identity_data" == "yes" && -z "$backup_file" ]]; then
    log "1/7 Backing up sead_identity"
    backup_file="$backup_dir/sead_identity_${database}_$(date +%Y%m%d_%H%M%S).dump"
    "$root_dir/scripts/backup_identity_schema.sh" "${connection[@]}" --database "$database" --output "$backup_file"
    rows_before="$(identity_rows)"
elif [[ -n "$backup_file" ]]; then
    log "1/7 Using the existing backup $backup_file"
else
    log "1/7 No identity data to back up"
fi

# From here on a failure may leave the database without its identities.
on_failure() {
    local status=$?
    [[ $status -eq 0 || -z "$backup_file" ]] || cat >&2 <<EOF

The identities are in $backup_file
After fixing the problem, run again with: --backup-file $backup_file
EOF
    rm -rf "$work_dir"
}
trap on_failure EXIT

log "2/7 Checking the sead_authority role"
if [[ "$(query postgres "select count(*) from pg_roles where rolname = 'sead_authority'")" == "0" ]]; then
    query postgres "create role sead_authority login; grant sead_read to sead_authority"
    log "    Created sead_authority. Set its password before the service uses it: \\password sead_authority"
fi

if [[ -n "$rows_before" && "$(identity_rows)" != "$rows_before" ]]; then
    fail "sead_identity changed after the backup. Stop identity requests and run again."
fi

log "3/7 Rebuilding $database"
(cd "$rebuild_dir" && "${rebuild[@]}") || fail "The rebuild command failed"

log "4/7 Installing authority"
run_sql_file "$sql_dir/authority.sql"

if [[ "$identity_data" == "yes" ]]; then
    log "5/7 Restoring sead_identity"
    "$root_dir/scripts/restore_identity_schema.sh" "${connection[@]}" --database "$database" --file "$backup_file"
    # Counted from the restored backup when an existing file was given.
    rows_before="${rows_before:-$(identity_rows)}"
else
    log "5/7 Nothing to restore"
fi

log "6/7 Installing or upgrading sead_identity"
run_sql_file "$sql_dir/sead_identity.sql"

log "7/7 Checking identity rows and access"
if [[ "$identity_data" == "yes" ]]; then
    rows_after="$(identity_rows)"
    missing="$(grep -vxF -f <(echo "$rows_after") <(echo "$rows_before") || true)"
    [[ -z "$missing" ]] || fail "Row counts differ from the backup: ${missing//$'\n'/ }"
    echo "$rows_after" | sed 's/^/    /'
fi
for schema in public authority sead_identity; do
    [[ "$(query "$database" "select has_schema_privilege('sead_authority', '$schema', 'usage')")" == "t" ]] ||
        fail "sead_authority has no access to schema $schema"
done

log "Done. Start the Authority Service again if you stopped it."
