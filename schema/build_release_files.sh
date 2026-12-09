#!/usr/bin/env bash
# Builds the two SQL files attached to a release: authority.sql and sead_identity.sql.
# Usage: schema/build_release_files.sh [OUTPUT_DIR]   (default: dist)
#
# Does not connect to a database. Regenerates schema/generated/ and schema/authority_schema.sql.

set -euo pipefail

root_dir="$(dirname "$(dirname "$(realpath "$0")")")"
output_dir="$(realpath -m "${1:-$root_dir/dist}")"
cd "$root_dir"
mkdir -p "$output_dir"

schema/create_schema.sh --schema authority >&2

commit="$(git rev-parse HEAD 2>/dev/null || echo unknown)"
for name in authority sead_identity; do
    {
        printf -- '-- SEAD Authority Service, %s schema. Source commit: %s\n' "$name" "$commit"
        if [[ "$name" == "authority" ]]; then
            # Without this, psql reports success after a failed run.
            printf '\\set ON_ERROR_STOP on\n'
            cat schema/authority_schema.sql
        else
            schema/build_identity_sql.sh
        fi
    } >"$output_dir/$name.sql"
done

echo "Wrote $output_dir/authority.sql and $output_dir/sead_identity.sql" >&2
