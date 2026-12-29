# SIMS Operations Guide

Operational reference for the SEAD Identity Management System (`src/identity/`).  
For design context see the system reference docs in `docs/SIMS/` (reflect Phases 1–2 implementation). For the module API see `src/identity/README.md`.

---

## Deployment

### Prerequisites

| Requirement                      | Detail                                                       |
|----------------------------------|--------------------------------------------------------------|
| PostgreSQL 16+                   | `pgcrypto` extension required (provides `gen_random_uuid()`) |
| `sead_authority_service` running | Module wires in at startup via `main.py`                     |
| Python deps                      | `psycopg`, `psycopg-pool` — already in `pyproject.toml`      |

The Authority Service uses two database settings:

| Setting | Schema | Contents |
|---|---|---|
| `options:identity_database` | `sead_identity` | Issued identities and bindings. They cannot be regenerated, so this database is never rebuilt. |
| `options:database` | `authority` | Views and functions built from SEAD data. They are recreated after every SEAD build. |

The database named by the first setting is called the identity database here, and the one named by the second the SEAD database. Every instance used for real work is meant to share one identity database. Local, test and not-yet-switched deployments may [keep both schemas in one database](#one-database-for-both-schemas).

Store credentials in `~/.pgpass` or `PGPASSFILE`, not in command arguments. The identity install, backup and restore tools take their connection defaults from `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*` and never fall back to the SEAD database settings. Command-line options override the defaults.

### Installing the identity database

1. Create an empty database for `sead_identity` alone.
2. Create the `sead_authority` role if it is missing. It needs no `sead_read` membership for this database. Use it as `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_USER`.
3. Run `sead_identity.sql` from the latest `main` release:

```bash
curl -fsSLO https://github.com/humlab-sead/sead_authority_service/releases/latest/download/sead_identity.sql
psql -X -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$IDENTITY_DB" -v ON_ERROR_STOP=1 -f sead_identity.sql
```

The installing role needs `CREATE` on the database, for the `pgcrypto` extension and the schema.

From a checkout, `schema/create_schema.sh --schema sead_identity --deploy` builds and runs the same file. Use that for local and test databases.

The file records each applied script in `sead_identity.schema_migrations`, runs only the missing ones in one transaction, and is safe to run again. The grants in `013_service_grants.sql` run every time. They do nothing when the `sead_authority` role does not exist, so run the file again after creating it. `013_service_grants.sql` gives the role `SELECT`, `INSERT` and `UPDATE` on the identity tables.

A database installed through `012` before that table existed is adopted: the existing scripts are recorded without being run. An older installation is refused; apply its missing scripts by hand first.

`011_resolve_batch_idempotency.sql` and `012_scope_entity_contracts.sql` are the latest table changes. Together with `010` they rename `sead_internal_id` to `aggregate_id`, add the `resolve_batches` table, and add the `scope_entity_contracts` table. `012_scope_entity_contracts.sql` must be applied before the Shape Shifter client starts registering provider-scope contracts. Provider scopes have no contract rows before that change, so no backfill is needed. Existing internal scopes (`sead://admin`, `sead://migration`, `sead://reconciliation`) stay valid without contracts.

### Upgrading the identity database

- Upgrade only with the `sead_identity.sql` of a `main` release, never with the one from `schema-staging`.
- Try the upgrade on a [copy](#copying-the-identity-database) first, and take a dump of the identity database before upgrading it.
- A new identity script must leave the previously released service working, because instances are not restarted at the same moment.
- A staging build that needs a new script cannot do real work until that script is released.

When writing a new identity script, give it a higher number than the existing ones. Do not change a script that has been released, because it is not run again.

### Backing up the identity database

```bash
scripts/backup_identity_schema.sh --database "$IDENTITY_DB" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER"
```

The backup holds the data, owners and grants of `sead_identity`, and is written to `backups/` unless `--output` is given. The container deployment can take one every day: see [Daily `sead_identity` backup](../../deployment/container/README.md#daily-sead_identity-backup).

Recommendations for those who run the backups. Do not assume that the server offers point-in-time recovery.

At least:

- a dump of the identity database once a day, kept for 30 days, and one a month for a year
- a dump before a generated change request is added to `sead_change_control`, before the identity backfill and before an identity upgrade; this reduces the work lost in a restore
- dumps stored on another machine than the database server
- a restore tried now and then, and a failed or missing dump noticed by someone

Preferably, point-in-time recovery as well: continuous WAL archiving to another machine, with `archive_timeout` of 5 minutes, and a weekly base backup, for example with pgBackRest, kept for 30 days. This limits the loss to about 5 minutes. Turning WAL archiving on needs a server restart. Recovery works on the whole server, so the identity database is restored by recovering to a separate instance and copying that database back.

### Copying the identity database

Experiments, tests and trial imports use a copy, never the identity database itself. An unused ID only leaves a gap, but a wrong binding stays until someone invalidates it.

```bash
scripts/backup_identity_schema.sh --database "$IDENTITY_DB" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER"
createdb -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$COPY_DB"
scripts/restore_identity_schema.sh --file backups/<file>.dump \
  --database "$COPY_DB" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER"
```

Then set the test instance's `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*` to the copy. **A change request generated against a copy must not be released**, because its IDs can collide with real ones.

The restore creates the `pgcrypto` extension if it is missing and runs in one transaction. The restoring role needs `CREATE` on the database, and the roles that own or were granted access to the backed-up objects must exist. The restore stops if `sead_identity` already exists, unless `--replace` is given, which drops the schema and everything in it first.

### Restoring an older backup

A correct database restore is not enough. It loses everything written after the backup: identities and their UUIDs, source identities, bindings, contract registrations and replay records. A source processed in that period would get a new identity if submitted again. The restore also sets the ID allocators back, so SIMS could issue an ID a second time. Follow all five steps in this order.

The `psql` commands below also need your connection options (`-h`, `-p`, `-U`). They read the SQL from standard input, because `psql` does not expand `-v` variables in `-c` commands.

**1. Stop every writer:** all service instances and any command that writes the identity database. If the old database is still readable, dump it and save its allocator values before replacing it:

```bash
scripts/backup_identity_schema.sh --database "$OLD_DB" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER"
psql -d "$OLD_DB" -c "select entity_type, next_internal_id from sead_identity.internal_id_allocators order by 1" >allocators_before_restore.txt
```

**2. Restore the backup,** into a new database or into the existing one with `--replace`. Prefer a new database, so that the old one stays readable for steps 3 and 4. With `--replace`, restore the dump from step 1 into a separate database if you need to query the old data. Then run the `sead_identity.sql` of a `main` release, as under [Installing](#installing-the-identity-database).

```bash
scripts/restore_identity_schema.sh --file backups/<file>.dump \
  --database "$IDENTITY_DB" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER"
psql -X -d "$IDENTITY_DB" -v ON_ERROR_STOP=1 -f sead_identity.sql
```

**3. Recover the missing records, or list the affected submissions** and generated change requests and decide what happens to each. A listed change request is not released before that decision. From a readable old database, list the submissions that are newer than the backup. Give the time the backup started, with a time zone; if unsure, give an earlier time.

```bash
psql -d "$OLD_DB" -v backup_time='<yyyy-mm-dd hh:mm:ss+zz>' <<'SQL'
select sc.scope_name, s.submission_name, s.created_at, bs.change_request_name
from sead_identity.submissions s
join sead_identity.source_scopes sc using (scope_uuid)
left join sead_identity.binding_sets bs using (submission_uuid)
where s.created_at > :'backup_time'
order by s.created_at;
SQL
```

This does not list a change request that was recorded after the backup for an older submission, so also check the change requests generated since the backup. If the old database cannot be read, use records outside the database, such as the generated change requests.

**4. Raise each allocator above every ID already issued.** For each entity type, take the highest ID found in:

- the restored database: `select entity_type, max(aggregate_id) from sead_identity.tracked_identities group by 1`
- the old allocator values from step 1, where the highest issued ID is `next_internal_id - 1`
- the matching table in every SEAD database
- the generated change requests

Then run, once per entity type:

```bash
psql -d "$IDENTITY_DB" -v ON_ERROR_STOP=1 -v entity_type=site -v highest=<highest ID> <<'SQL'
insert into sead_identity.internal_id_allocators (entity_type, next_internal_id, initialized_by)
values (:'entity_type', :highest + 1, 'restore')
on conflict (entity_type) do update
set next_internal_id = greatest(internal_id_allocators.next_internal_id, excluded.next_internal_id);
SQL
```

This only prevents an ID from being issued twice. It recovers nothing.

**5. Start the writers.** If you restored into a new database, point `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*` at it first.

### Installing `authority` in the SEAD database

`authority` is rebuilt from SEAD data, so it needs no backup. The `sead_authority` role needs membership in `sead_read`, so that it can read the SEAD tables. Use it as `SEAD_AUTHORITY_OPTIONS_DATABASE_USER`.

**With SEAD Change Control:** the change request `20261209_DDL_ADD_AUTHORITY_SCHEMA` in the `subsystem` project installs `authority`, and is scheduled in the `@2026.10` release. `bin/deploy-staging` then installs the schema as part of a deployment that includes it, and nothing is run afterwards. The change request holds a copy of `authority.sql`, so a change to the schema in this repository needs a new change request with a new copy. Do not run `authority.sql` from `schema-staging` over such a database: it may differ from the copy and the two would no longer match.

For other databases, such as local and test databases, and for deployments without that change request, install it as follows. Releases from `main`, and the `schema-staging` pre-release built from `staging`, carry `authority.sql`:

```
https://github.com/humlab-sead/sead_authority_service/releases/latest/download/authority.sql
https://github.com/humlab-sead/sead_authority_service/releases/download/schema-staging/authority.sql
```

Run it with `psql -f authority.sql`, or generate and deploy from a checkout:

```bash
schema/create_schema.sh --schema authority --deploy \
  --database "$DB_NAME" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER"
```

Both drop and recreate `authority` with `CASCADE`, create the required extensions, and build the configured reconciliation views and functions. Use them only when that replacement is appropriate for the target database.

### Rebuilding a SEAD database

`scripts/rebuild_sead_database.sh` creates the `sead_authority` role if it is missing, runs your rebuild command, installs `authority.sql` (from `schema-staging` unless `--release` or `--sql-dir` is given) and checks access. It does not back up, restore or change identity data.

```bash
scripts/rebuild_sead_database.sh --database "$DB_NAME" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER" \
  --rebuild-dir ../sead_change_control -- ./bin/deploy-staging <its options>
```

When the rebuild command installs `authority` itself, as SEAD Change Control does for a release that contains the change request above, add `--skip-authority`. The script then neither downloads nor runs `authority.sql`, and the access check still fails if the schema does not exist.

It asks for the database name before changing anything. It stops if the database has a `sead_identity` schema, which the rebuild would destroy. `--help` lists the options.

### One database for both schemas

Local, test and not-yet-switched deployments may set both database settings to the same database. `schema/create_schema.sh --schema both --database <db>` then installs both schemas into it.

Rebuilding such a database destroys its identities, so the rebuild script stops. If there is nothing to keep, run it with `--discard-identity-schema`. To keep them:

1. Stop the service, because identities issued after the backup are lost.
2. Back up with `scripts/backup_identity_schema.sh --database <db>`.
3. Rebuild with `scripts/rebuild_sead_database.sh ... --discard-identity-schema`.
4. Restore with `scripts/restore_identity_schema.sh --file <file> --database <db>`.
5. Run `sead_identity.sql`, then start the service.

### Verify After Deployment

In the SEAD database:

```sql
SELECT schema_name FROM information_schema.schemata WHERE schema_name = 'authority';
SELECT to_regprocedure('authority.fuzzy_site(text,integer)');
```

In the identity database:

```sql
-- Schema and required extension
SELECT schema_name FROM information_schema.schemata WHERE schema_name = 'sead_identity';
SELECT extname FROM pg_extension WHERE extname = 'pgcrypto';

-- All ten SIMS tables exist
SELECT table_name FROM information_schema.tables
WHERE table_schema = 'sead_identity'
ORDER BY table_name;

-- Current identity column and batch table exist
SELECT column_name FROM information_schema.columns
WHERE table_schema = 'sead_identity'
  AND table_name = 'tracked_identities';
SELECT to_regclass('sead_identity.resolve_batches');

-- Provider-scope contract table exists
SELECT to_regclass('sead_identity.scope_entity_contracts');

-- Well-known scopes seeded
SELECT scope_name FROM sead_identity.source_scopes ORDER BY scope_name;
-- Expected: sead://admin, sead://migration, sead://reconciliation
```

### Environment Variables

Set these in `.env` (root) or via environment before starting the service:

| Variable                                 | Example                     | Purpose          |
|------------------------------------------|-----------------------------|------------------|
| `SEAD_AUTHORITY_OPTIONS_DATABASE_HOST`   | `database_server.domain.xx` | SEAD DB host     |
| `SEAD_AUTHORITY_OPTIONS_DATABASE_DBNAME` | `database_name`             | SEAD DB name     |
| `SEAD_AUTHORITY_OPTIONS_DATABASE_USER`   | `database_user`             | SEAD DB user     |
| `SEAD_AUTHORITY_OPTIONS_DATABASE_PORT`   | `nnnn`                      | SEAD DB port     |
| `SEAD_AUTHORITY_OPTIONS_DATABASE_PASSWORD` | (secret)                  | SEAD DB password |
| `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_HOST`     | `database_server.domain.xx` | Identity DB host     |
| `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_DBNAME`   | `database_name`             | Identity DB name     |
| `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_USER`     | `database_user`             | Identity DB user     |
| `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PORT`     | `nnnn`                      | Identity DB port     |
| `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PASSWORD` | (secret)                    | Identity DB password |
| `CONFIG_FILE`                            | `./config/config.yml`       | Config file path |
| `API_TOKEN_SHA256_*`                     | (64 hexadecimal characters) | Hashes of the API callers' tokens. Every identity request needs a caller token and the grant for its operation; see [Caller Access](../OPERATIONS.md#caller-access). |
| `SIMS_CONTRACT_REGISTRATION_TOKEN`       | (secret)                    | Token that a caller sends in `X-SIMS-Caller-Token` when it registers provider-scope contracts. The matching caller entry lives under `identity.contract_registration.callers` in `config/config.yml`. An unset token keeps the caller disabled and registration closed. |

The identity module has its own connection pool, opened by `setup_config_store()` from `options:identity_database` and used through `get_identity_connection()`. The setting is required, and the service does not start without a reachable identity database. It may name the same database as `options:database`.

### Running Integration Tests

```bash
SIMS_INTEGRATION_DB=1 uv run pytest -o addopts='' -q tests/identity/test_service_integration.py
SIMS_INTEGRATION_DB=1 uv run pytest -o addopts='' -q tests/identity/test_scope_contracts_integration.py
```

Run these tests only against the helper-owned disposable database. See
[DEVELOPMENT.md](../DEVELOPMENT.md#disposable-database-for-integration-tests)
for its Podman setup, source dump, and connection settings. The test fixture
rejects targets other than `127.0.0.1:55432/sead_staging`.

---

## Backfill and Coverage Check

Two commands compare SEAD with SIMS. The backfill registers the existing SEAD rows in SIMS once, at the cutover. The coverage check reports differences at any time after that, and writes nothing.

```bash
uv run python -m src.scripts.backfill_identities              # trial run, rolled back
uv run python -m src.scripts.backfill_identities --execute    # write
uv run python -m src.scripts.check_identity_coverage
```

Both use `options:database` for SEAD and `options:identity_database` for SIMS, and first print the host, port, database and user of each. Check them before using `--execute`. Settings come from the file named by `CONFIG_FILE` and from the environment, including `.env` or the file named by `ENV_FILE`. Set `CONFIG_FILE=config/config.yml` if no environment file does.

The tables and columns that are compared are listed in `src/identity_backfill/entity_set.yml` (see [Updating the entity set and policy](#updating-the-entity-set-and-policy)). The running service does not use these commands and does not read SEAD for identity work.

### Database roles

The entity set tables below are its 71 tables. The record tables are `tbl_tracked_entity_types` and `tbl_submission_tracked_entities`.

| Command | SEAD role | Identity role |
|---|---|---|
| Backfill | `SELECT` on the entity set tables, the record tables, and every sequence in schema `public` that a column owns and the table of that column. It must also be able to lock the entity set and record tables, which takes `UPDATE`, `DELETE` or `TRUNCATE` on them, for example as their owner. `sead_authority` only reads SEAD, so it cannot run the backfill. Nothing is written to SEAD. | `sead_authority` is enough |
| Coverage check | `SELECT` on the entity set and record tables | `SELECT` on the identity tables |

### Before the backfill

- SEAD is prepared: every tracked row has a UUID, no tracked ID or UUID column has a default, the other ID sequences are not behind their data, and no site has an ID in `4235–5531`. The backfill reports each of these that is not true.
- Writes to SEAD are stopped. The backfill locks the tables only while its SEAD connection lives, so the lock does not replace a write freeze.
- Take a [dump of the identity database](#backing-up-the-identity-database).

The backfill is a one-time step. Once SIMS has allocated IDs that are deployed in SEAD, it refuses to run.

### What the backfill does

1. Locks the SEAD tables against changes, then the identity allocators and tracked identities. It waits at most 5 seconds for each lock.
2. Reports every precondition and conflict, and stops if there is any.
3. Adds an identity for each SEAD row that has none, with the SEAD ID and UUID, state `materialized` and `created_by` `sead-backfill`.
4. Sets the allocator of each entity type above the highest ID in the table, its sequence and SIMS. An allocator is never lowered.
5. Runs the coverage check, and rolls everything back on any finding.
6. Commits only with `--execute`.

It prints the number of rows added and skipped for each entity type, and the run time. A rerun adds only rows that have no identity. On a local copy of `sead_staging` with 269,524 rows, a run took about 6 seconds (2026-12-19).

### Exit status

The backfill, the coverage check and the [policy check](#updating-the-entity-set-and-policy) use the same status.

| Status | Meaning |
|---|---|
| `0` | Clean. Information lines do not change this. |
| `1` | At least one finding. The backfill has written nothing. |
| `2` | The command could not run, for example because of a connection error or a lock timeout. |

If the SEAD connection fails after the identities are committed, the backfill exits with `0` and asks you to run the coverage check.

### Findings

A finding line holds a code, an entity type or table, sometimes a detail in parentheses, and then the number of rows and up to 20 of their IDs.

| Code | Reported by | Meaning |
|---|---|---|
| `missing_table`, `missing_column` | Both | A table or column of the entity set or the record tables does not exist. |
| `reserved_site_id` | Backfill | A site has an ID in `4235–5531`, which the Bugs site realignment must have emptied. |
| `missing_uuid` | Backfill | Rows have no UUID. |
| `shared_uuid` | Backfill | The UUID of a row is also on another row, in any entity set table. |
| `column_default` | Backfill | An ID or UUID column still has a default. |
| `sequence_not_reset` | Backfill | A sequence of a table outside the entity set does not return 1 next, although the table is empty. |
| `sequence_behind` | Backfill | A sequence of a table outside the entity set would return a value that is not above the highest ID. |
| `uuid_used_elsewhere` | Backfill | SIMS has the row's UUID for another ID or entity type. |
| `multiple_identities` | Both | SIMS has more than one identity for the row's entity type and ID. |
| `uuid_mismatch` | Both | The identity has another UUID than the row. |
| `invalidated_identity` | Backfill | The row's identity is `invalidated`. |
| `unfinished_identity` | Backfill | The row's identity is `allocated` or `pending_materialization`. |
| `missing_identity` | Coverage | A SEAD row has no identity. |
| `allocator_missing` | Coverage | An entity type has no allocator. |
| `allocator_behind` | Coverage | The allocator is not above the highest ID in the table and in SIMS. |
| `recorded_uuid_missing` | Coverage | `tbl_submission_tracked_entities` records a UUID that is not in the table of its entity type. The values listed are UUIDs. |
| `entity_type_missing`, `entity_type_extra`, `entity_type_differs` | Coverage | `tbl_tracked_entity_types` and the entity set do not list the same types, tables and UUID columns. |
| `info sims_only` | Coverage | Identities without a SEAD row. This is expected for IDs that are allocated but not yet deployed. |

The backfill also runs the coverage checks before it commits, so it can report a `Coverage` code too.

---

## Configuration

### `config/identity_policy.yml`

Read by `src.identity.policy.IdentityPolicy` when a request needs it, so no restart is needed after a change. Entity names are target model entity names, for example `taxa`, not table names. This is the current implementation, not the target SIMS identity contract, which does not consume Shape Shifter's target model.

**Fields per entity entry:**

| Field | Values | Meaning |
|---|---|---|
| `entity_subtype` | `provider_owned` \| `shared_metadata` \| `relationship` | Who owns the rows. Reported by `GET /identity/capabilities` and recorded with each allocated identity. |
| `accept_uuid` | `true` / `false` | Reported by `GET /identity/capabilities`, with no other effect. |
| `auto_confirm` | `true` / `false` | Whether Binding Sets are confirmed without manual review. |
| `operations.bind_existing` | `true` / `false` | Whether a request with an `approved_aggregate_id` is accepted. |
| `operations.allocate_new` | `true` / `false` | Whether SIMS may allocate a new ID. |

A type that is not listed gets the `defaults:` block, and `POST /identity/resolve` refuses it with HTTP 422.

**Operations in the repository file, 2026-12-27:**

| Operations on | Entity types |
|---|---|
| `bind_existing` and `allocate_new` | The 67 tracked types other than the four below, for example `site`, `taxa` and `sample_type` |
| `allocate_new` only | `sample_group`, `sample`, `dataset`, `submission` |
| None | The child types `sample_dimension` and `abundance` |

These are the operations decided for the cutover. `check_identity_policy --cutover-operations` reports a file that differs from them. Only site binding and site and sample allocation are verified against a disposable database. A deployment has its own copy of this file, which a release does not change.

Do not copy this file to a host, and do not run `sync-to-deploy --sync-config`, before the deployment's identity database is backfilled. Until then SIMS has no ID allocators or existing identities for the shared types, so requests for them fail.

### Updating the entity set and policy

`src/identity_backfill/entity_set.yml` lists each tracked entity type with its table, ID column and UUID column. It is generated from Shape Shifter's target model and SEAD schema reference. Do not edit it by hand.

1. When either input changes, run `make generate-identity-entity-set`. The inputs are read from a `sead_shape_shifter` checkout next to this one; set `TARGET_MODEL` and `SEAD_COLUMNS` to use other files. `make check-identity-entity-set` reports whether the committed file is current.
2. Check the policy file, and add or rename the entries it reports:

   ```bash
   uv run python -m src.scripts.check_identity_policy                         # repository file
   uv run python -m src.scripts.check_identity_policy --policy-file <path>    # another file
   uv run python -m src.scripts.check_identity_policy --url <service URL> \
       --token-file ~/.config/sead/sims-operator-token                        # running service
   ```

   The token must belong to a caller with the `sims.capabilities.read` grant, which the SIMS operators have; see [Caller Access](../OPERATIONS.md#caller-access). The service uses plain HTTP, so run this on the deployment host or through the SSH tunnel. Without `--token-file` no token is sent, which works only for a release without caller access.

   | Code | Meaning |
   |---|---|
   | `unknown_entity_type` | The name is not a target model entity. |
   | `missing_policy_entry` | A tracked type with a SEAD table has no entry. |
   | `untracked_operation_enabled` | A child or derived type has an operation on. |
   | `operations_differ` | Only with `--cutover-operations`: the operations of a tracked type are not those decided for the cutover, which are both, except for `sample_group`, `sample`, `dataset` and `submission`, which only allocate. |

3. Run `uv run pytest tests/identity -q`.
4. Regenerate `docs/SIMS/SHAPE_SHIFTER_TARGET_MODEL_ENTITY_REPORT.md` from Shape Shifter's superset model:

   ```bash
   cd /path/to/sead_shape_shifter
   uv run python scripts/target_model/generate_target_model_docs.py resources/target_models/sead_standard_model.yml --format sims --output-dir /tmp/sims-docs
   cp /tmp/sims-docs/sead_standard_model.sims.md /path/to/sead_authority_service/docs/SIMS/SHAPE_SHIFTER_TARGET_MODEL_ENTITY_REPORT.md
   ```

---

## Troubleshooting

### `ValueError: Config context 'default' not properly initialized`

**Cause:** `setup_config_store()` was not awaited before the first repository call.  
**Fix:** The FastAPI lifespan in `main.py` calls it at startup. If hitting this in tests, ensure `SIMS_INTEGRATION_DB=1` and that `tests/identity/conftest.py` fixture ran (session-scoped, automatic).

---

### `psycopg.errors.UndefinedTable: relation "sead_identity.source_scopes" does not exist`

**Cause:** Schema not applied to the target database.  
**Fix:** Run the SQL files in order per the Deployment section above.

---

### `pgcrypto` / `uuid-ossp` extension missing

```
ERROR:  function gen_random_uuid() does not exist
```

**Cause:** `pgcrypto` not installed on the PostgreSQL instance.  
**Fix:** `000_schema.sql` runs `CREATE EXTENSION IF NOT EXISTS pgcrypto;`. If it fails, the DB user lacks `SUPERUSER` or `pg_extension_owner` membership. Ask the DB admin to run:

```sql
CREATE EXTENSION pgcrypto;
```

---

### Duplicate source identity on re-submit

Re-submitting the same entity in the same scope is expected to produce the **same** `source_identity_uuid` (FR-12, FR-13). The `source_identity_keys` uniqueness constraint enforces this. If you see a `UniqueViolation` rather than a silent upsert, the repository `create_or_get` method encountered a race condition — safe to retry.

---

### `LookupError: Tracked identity <uuid> not found` from `detect_change`

**Cause:** A `ChangeDetectionRequest` was submitted for a Tracked Identity UUID that does not exist in `sead_identity.tracked_identities`.  
**Fix:** Ensure the entity was resolved and bound before calling `detect_change`. The Tracked Identity UUID comes from the `Binding` returned by `bind()`.

---

### Identity policy file not found at startup

```
FileNotFoundError: ... config/identity_policy.yml
```

**Cause:** The resolved policy path does not exist. Resolution order is the `IDENTITY_POLICY_FILE` environment variable, then `identity.policy_file` in the loaded configuration (a relative value resolves from the application root), then the default `config/identity_policy.yml`. A container that mounts `config/` without shipping `identity_policy.yml` leaves `/app/config/identity_policy.yml` missing.  
**Fix:** Ship `identity_policy.yml` in the mounted `config/` directory (the tracked deployment bundle includes it), or set `identity.policy_file` in `config.yml`, or set `IDENTITY_POLICY_FILE` in the deployment environment.

---

### Binding Set stays `proposed` — not auto-confirmed

**Cause:** At least one entity type in the batch has `auto_confirm: false` in the policy (e.g. shared metadata entities like `taxa`).  
**Fix:** This is correct behaviour. Use `POST /identity/binding-sets/{id}/confirm` to confirm manually after review, or update the policy if auto-confirm is appropriate for that entity type.

---

### Resolve fails with `unresolved proposed binding in binding set <uuid>`

```
Source identity <uuid> with source key '<key>' has an unresolved proposed binding in binding set <uuid>
```

**Cause:** An earlier run bound the same source identity in a binding set that is still `proposed`. A new run for that source identity is refused until the set is confirmed or rejected. The message names the binding set that blocks the run.  
**Fix:** Look up the set with `GET /identity/binding-sets/{id}`. If it waits for review, confirm it with `POST /identity/binding-sets/{id}/confirm`. If its run was abandoned, for example because the Change Request failed, reject it with `POST /identity/binding-sets/{id}/reject`. Reject sets `invalidated` on the tracked identities the set minted; their aggregate IDs are not reused. Then submit the batch with a new run ID. A replay of the rejected run ID returns `409`. Reject works only on a `proposed` set: a `confirmed` set returns `409`.
