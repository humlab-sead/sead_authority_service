#!/bin/bash
# Install script for SEAD Authority Service database schema
#
# This script:
# 1. Generates entity-specific SQL files from templates
# 2. Creates a deployment SQL file combining all schemas
# 3. Optionally deploys the schema to a PostgreSQL database
#
# Usage: ./create_schema.sh [OPTIONS]
# Run with --help for detailed usage information

set -euo pipefail

readonly RED='\033[0;31m'
readonly GREEN='\033[0;32m'
readonly YELLOW='\033[1;33m'
readonly NC='\033[0m'

if [[ -f .env ]]; then
    echo "Loading environment variables from .env file"
    set -a
    source .env
    set +a
fi

# Connection options from the command line. They apply to every selected schema.
g_user=""
g_host=""
g_port=""
g_db=""

g_generate_deploy_sql="YES"
g_bundle_only="NO"
g_single_sql="YES"
g_deploy="NO"
g_schema_folder="schema/generated"
g_deploy_semantic="NO"
g_schema="both"

g_vault_host=""
g_vault_user=""
if [[ -f ~/vault/.default.sead.server ]]; then
    g_vault_host=$(cat ~/vault/.default.sead.server)
    g_vault_host=${g_vault_host:-$(dnsdomainname -A)}
fi

if [[ -f ~/vault/.default.sead.username ]]; then
    g_vault_user=$(cat ~/vault/.default.sead.username)
fi

readonly g_deploy_sql_filename="schema/authority_schema.sql"
readonly g_script_dir="$(dirname "$(realpath "$0")")"
readonly g_root_dir="$(realpath "${g_script_dir}/..")"

log_info() {
    echo -e "${GREEN}$(date +"%H:%M:%S") | INFO     | ${NC} $*"
}

log_warn() {
    echo -e "${YELLOW}$(date +"%H:%M:%S") | WARN    | ${NC} $*" >&2
}

log_error() {
    echo -e "${RED}$(date +"%H:%M:%S") | ERROR   | ${NC} $*" >&2
}

function print_usage {
    if [[ -n "${1:-}" ]]; then
        log_error "$1"
    fi
    cat <<EOF
Usage: $0 [OPTIONS]

This script generates and optionally deploys the complete database schema 
for the SEAD Authority Service.

Each schema has its own default target: authority is installed into the SEAD database
and sead_identity into the identity database (see Environment Variables). A connection
option overrides the default for every selected schema.

Options:
  --database, -d DB_NAME   Target database name
  --port, -p PORT          Database port (default: 5432)
  --user, -U USERNAME      Database user
  --host, -h HOSTNAME      Database host
  --schema-folder FOLDER   Directory to store generated SQL files (default: ${g_schema_folder})
  --schema SCHEMA          Schemas to install: authority, sead_identity, or both (default: both)
  --single-sql             Output single combined SQL file instead of multiple files with \i commands (default)
  --no-single-sql          Output multiple SQL files with \i commands
  --deploy, -D             Deploy the selected schema(s) to the target database
  --no-generate            Skip authority schema generation and deploy existing files
  --bundle-only            Rebuild the deployment SQL file from existing generated
                           files without re-running the generator or deleting them
  --deploy-semantic        Deploy semantic search schemas (requires --deploy)
                           Needs sead_utility.table_name_to_entity_name, which the utility project of
                           SEAD Change Control defines.
  --help                   Show this help message and exit

Environment Variables:
  SEAD_AUTHORITY_OPTIONS_DATABASE_{DBNAME,HOST,PORT,USER}
                           SEAD database, for authority
  SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_{DBNAME,HOST,PORT,USER}
                           Identity database, for sead_identity
  Without a host or user, the files in ~/vault are used.

Examples:
  # Generate schema files only (default)
  $0

  # Generate and deploy to local database
  $0 --deploy --database sead_staging --host localhost --user postgres

  # Deploy only the SIMS identity migrations
  $0 --schema sead_identity --deploy --database sead_staging --host localhost --user postgres

  # Deploy only the authority schema
  $0 --schema authority --deploy --database sead_staging --host localhost --user postgres

  # Deploy previously generated schema
  $0 --no-generate --deploy --database sead_production

  # Rebuild only the deployment SQL file, keeping schema/generated as-is
  $0 --bundle-only

EOF
    [[ -n "${1:-}" ]] && exit 1 || exit 0
}

# Change to project root directory
pushd "${g_root_dir}" > /dev/null || exit 1

# Parse command line arguments
while [[ $# -gt 0 ]]; do
    case "$1" in
        --database|-d)
            g_db="$2"
            shift 2
            ;;
        --port|-p)
            g_port="$2"
            shift 2
            ;;
        --user|-U)
            g_user="$2"
            shift 2
            ;;
        --host|-h)
            g_host="$2"
            shift 2
            ;;
        --schema-folder)
            g_schema_folder="$2"
            shift 2
            ;;
        --schema)
            if [[ $# -lt 2 ]]; then
                print_usage "The --schema option requires a value"
            fi
            case "$2" in
                authority|sead_identity|both)
                    g_schema="$2"
                    ;;
                *)
                    print_usage "Invalid schema '$2'. Choose authority, sead_identity, or both"
                    ;;
            esac
            shift 2
            ;;
        --no-generate)
            g_generate_deploy_sql="NO"
            shift
            ;;
        --bundle-only)
            g_bundle_only="YES"
            g_generate_deploy_sql="NO"
            shift
            ;;
        --single-sql)
            g_single_sql="YES"
            shift
            ;;
        --no-single-sql)
            g_single_sql="NO"
            shift
            ;;
        --deploy-semantic)
            g_deploy_semantic="YES"
            shift
            ;;
        --deploy|-D)
            g_deploy="YES"
            shift
            ;;
        --help)
            print_usage
            ;;
        *)
            print_usage "Unknown option: $1"
            ;;
    esac
done

# Target of each schema: the command-line option, else that database's variable, else the vault file.
readonly g_authority_host="${g_host:-${SEAD_AUTHORITY_OPTIONS_DATABASE_HOST:-$g_vault_host}}"
readonly g_authority_port="${g_port:-${SEAD_AUTHORITY_OPTIONS_DATABASE_PORT:-5432}}"
readonly g_authority_user="${g_user:-${SEAD_AUTHORITY_OPTIONS_DATABASE_USER:-$g_vault_user}}"
readonly g_authority_db="${g_db:-${SEAD_AUTHORITY_OPTIONS_DATABASE_DBNAME:-}}"
readonly g_identity_host="${g_host:-${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_HOST:-$g_vault_host}}"
readonly g_identity_port="${g_port:-${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PORT:-5432}}"
readonly g_identity_user="${g_user:-${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_USER:-$g_vault_user}}"
readonly g_identity_db="${g_db:-${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_DBNAME:-}}"

# Every selected schema needs a complete target before any of them is deployed.
if [[ "$g_deploy" == "YES" ]]; then
    if [[ "$g_schema" != "sead_identity" ]] && [[ -z "$g_authority_db" || -z "$g_authority_user" || -z "$g_authority_host" ]]; then
        print_usage "Deploying authority needs --database, --user and --host, or SEAD_AUTHORITY_OPTIONS_DATABASE_*"
    fi
    if [[ "$g_schema" != "authority" ]] && [[ -z "$g_identity_db" || -z "$g_identity_user" || -z "$g_identity_host" ]]; then
        print_usage "Deploying sead_identity needs --database, --user and --host, or SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*"
    fi
fi
if [[ "$g_bundle_only" == "YES" ]] && [[ "$g_schema" == "sead_identity" ]]; then
    print_usage "--bundle-only has no effect with --schema sead_identity: that schema has no generated files"
fi
log_info "g_schema=$g_schema"
if [[ "$g_deploy" == "YES" ]]; then
    [[ "$g_schema" == "sead_identity" ]] ||
        log_info "authority target: ${g_authority_user}@${g_authority_host}:${g_authority_port}/${g_authority_db}"
    [[ "$g_schema" == "authority" ]] ||
        log_info "sead_identity target: ${g_identity_user}@${g_identity_host}:${g_identity_port}/${g_identity_db}"
fi
cleanup() {
    log_info "Cleaning up generated schema files"
    rm -rf schema/generated
    rm -f "${g_deploy_sql_filename}"
}

generate_entity_schema() {
    log_info "Generating entity schema files from templates"
    mkdir -p "${g_schema_folder}"
    if [[ "$g_deploy_semantic" == "YES" ]]; then
        embeddings_flag="--no-skip-embeddings"
        log_info "Including semantic search schemas in generation"
    else
        embeddings_flag="--skip-embeddings"
        log_info "Skipping semantic search schemas in generation"
    fi
    # Generate entity-specific SQL files using Python script
    if ! PYTHONPATH=. uv run python src/scripts/generate_entity_schema.py --all-entities --force \
        --config config/entities.yml \
        --template-dir schema/templates \
        ${embeddings_flag} \
        --output-dir "${g_schema_folder}"; then
        log_error "Schema generation failed"
        return 1
    fi

    log_info "Schema generation completed (stored in ${g_schema_folder}/)"
}

function generate_deploy_sql() {
    # Create combined deployment SQL file
    log_info "Creating deployment SQL file: ${g_deploy_sql_filename}"

    shopt -s nullglob
    local entity_files=( "${g_schema_folder}"/*.sql )
    shopt -u nullglob
    if [[ ${#entity_files[@]} -eq 0 ]]; then
        log_error "No generated SQL files found in ${g_schema_folder}/"
        log_error "Run the generator first, or drop --bundle-only"
        return 1
    fi

    # Truncate first: the concatenation below appends, and --bundle-only skips cleanup.
    : > "${g_deploy_sql_filename}"

    echo "-- SEAD Authority Service Database Schema"          >> "${g_deploy_sql_filename}"
    echo ""                                                   >> "${g_deploy_sql_filename}"
    echo "-- Generated automatically by create_schema.sh"     >> "${g_deploy_sql_filename}"
    echo ""                                                   >> "${g_deploy_sql_filename}"
    echo "\set quiet on"                                      >> "${g_deploy_sql_filename}"
    echo "\set echo none"                                     >> "${g_deploy_sql_filename}"
    echo "\set verbosity terse"                               >> "${g_deploy_sql_filename}"
    echo ""                                                   >> "${g_deploy_sql_filename}"
    echo "set client_min_messages = warning;"                 >> "${g_deploy_sql_filename}"
    echo ""                                                   >> "${g_deploy_sql_filename}"
    echo "begin;"                                             >> "${g_deploy_sql_filename}"
    echo ""                                                   >> "${g_deploy_sql_filename}"
    echo "-- Core authority schema objects"                   >> "${g_deploy_sql_filename}"
    echo ""                                                   >> "${g_deploy_sql_filename}"

    if [[ "$g_single_sql" == "NO" ]]; then
        echo "\i schema/sql/authority.sql"                    >> "${g_deploy_sql_filename}"
        echo "\i schema/sql/utility.sql"                      >> "${g_deploy_sql_filename}"
    else
        cat schema/sql/authority.sql                          >> "${g_deploy_sql_filename}"
        cat schema/sql/utility.sql                            >> "${g_deploy_sql_filename}"
    fi

    local file_count=0
    for sql_file in "${entity_files[@]}"; do
        [[ "$sql_file" =~ semantic- ]] && continue

        if [[ "$g_single_sql" == "YES" ]]; then
            cat "$sql_file"                                   >> "${g_deploy_sql_filename}"
            echo ""                                           >> "${g_deploy_sql_filename}"
            echo ""                                           >> "${g_deploy_sql_filename}"
        else
            echo "\\i $sql_file"                              >> "${g_deploy_sql_filename}"
        fi
        ((file_count++))
    done

    if [[ "$g_deploy_semantic" == "YES" ]]; then
        # Add semantic entity schemas last
        log_info "Including semantic search schemas"
        for sql_file in "${g_schema_folder}"/semantic-*.sql; do
            [[ -f "$sql_file" ]] || continue
            if [[ "$g_single_sql" == "YES" ]]; then
                cat "$sql_file"                               >> "${g_deploy_sql_filename}"
                echo ""                                       >> "${g_deploy_sql_filename}"
            else
                echo "\\i $sql_file"                          >> "${g_deploy_sql_filename}"
            fi
            ((file_count++))
        done
    else
        log_info "Skipping semantic search schemas (use --deploy-semantic to include)"
    fi

    # Grants must be last: authority.sql drops and recreates the schema, and
    # GRANT ... ON ALL ... IN SCHEMA only covers objects that exist when it runs.
    if [[ "$g_single_sql" == "NO" ]]; then
        echo "\i schema/sql/grants.sql"                       >> "${g_deploy_sql_filename}"
    else
        cat schema/sql/grants.sql                             >> "${g_deploy_sql_filename}"
        echo ""                                               >> "${g_deploy_sql_filename}"
    fi

    echo "commit;"                                            >> "${g_deploy_sql_filename}"

    log_info "Deployment SQL file created with $file_count schema files"
    
    return 0
}

# Deploy the authority schema to the database.
deploy_schema() {
    if [[ ! -f "${g_deploy_sql_filename}" ]]; then
        log_error "Deployment SQL file not found: ${g_deploy_sql_filename}"
        log_error "Run with --generate or without --no-generate to create it first"
        return 1
    fi

    log_info "Deploying schema to database: ${g_authority_user}@${g_authority_host}:${g_authority_port}/${g_authority_db}"
    log_warn "This will modify the database schema. Press Ctrl+C to cancel..."
    sleep 2

    if psql -h "$g_authority_host" -p "$g_authority_port" -U "$g_authority_user" -d "$g_authority_db" \
            -v ON_ERROR_STOP=1 -q -t -A -f "${g_deploy_sql_filename}"; then
        log_info "Authority schema deployment completed successfully!"
        return 0
    else
        log_error "Authority schema deployment failed!"
        return 1
    fi
}

deploy_identity_schema() {
    local bundle
    bundle="$(mktemp)"

    # The same file that releases publish: it applies only the scripts not yet recorded.
    log_info "Installing or upgrading sead_identity"
    if schema/build_identity_sql.sh >"$bundle" \
        && psql -X -h "$g_identity_host" -p "$g_identity_port" -U "$g_identity_user" -d "$g_identity_db" -v ON_ERROR_STOP=1 -q -t -A -f "$bundle"; then
        rm -f "$bundle"
        log_info "Identity schema deployment completed successfully"
        return 0
    fi
    rm -f "$bundle"
    log_error "Identity schema deployment failed; no changes were made"
    return 1
}

main() {
    local exit_code=0

    if [[ "$g_schema" != "sead_identity" ]]; then
        if [[ "$g_bundle_only" == "YES" ]]; then
            # Rebuild the bundle from the files already on disk; never touch them.
            if ! generate_deploy_sql; then
                log_error "Failed to create deployment SQL file"
                exit_code=1
            fi
        elif [[ "$g_generate_deploy_sql" == "YES" ]]; then
            cleanup
            if ! generate_entity_schema; then
                log_error "Schema generation failed"
                exit_code=1
            fi
            if [[ $exit_code -eq 0 ]]; then
                if ! generate_deploy_sql; then
                    log_error "Failed to create deployment SQL file"
                    exit_code=1
                fi
            fi
        fi
    fi

    if [[ "$g_deploy" == "YES" ]] && [[ $exit_code -eq 0 ]]; then
        if [[ "$g_schema" != "sead_identity" ]] && ! deploy_schema; then
            exit_code=1
        fi
        if [[ "$g_schema" != "authority" ]] && [[ $exit_code -eq 0 ]] && ! deploy_identity_schema; then
            exit_code=1
        fi
    elif [[ "$g_deploy" == "NO" ]] && [[ $exit_code -eq 0 ]]; then
        if [[ "$g_schema" == "sead_identity" ]]; then
            log_info "No schema files are generated for sead_identity"
        elif [[ "$g_bundle_only" == "YES" ]]; then
            log_info "Deployment SQL file rebuilt from existing files in ${g_schema_folder}/"
        elif [[ "$g_generate_deploy_sql" == "YES" ]]; then
            log_info "Authority schema files generated successfully"
        else
            log_info "Schema generation skipped"
        fi
        log_info "To deploy the selected schema(s), re-run with the --deploy option"
        log_info "Example: $0 --schema $g_schema --deploy --database sead_staging --host localhost --user postgres"
    fi

    popd > /dev/null || true

    return $exit_code
}

main
exit $?

# Note: Embeddings are updated client-side via Python scripts
# See: src/scripts/update_embeddings.py (if implemented)
# Legacy command (deprecated):
# \i schema/sql/update_embeddings.sql
# ${HOME}/bin/sql -v ON_ERROR_STOP=1 -q -t -A -c "call authority.update_all_embeddings(true);"
