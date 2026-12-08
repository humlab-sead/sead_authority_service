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

### Applying Both Schemas

Start with a SEAD database that contains the public tables used by the
reconciliation strategies. From the Authority Service repository, generate
and apply both schemas:

```bash
schema/create_schema.sh --schema both --deploy \
  --database "$DB_NAME" \
  --host "$DB_HOST" \
  --port "$DB_PORT" \
  --user "$DB_USER"
```

The script generates `schema/__deploy__.sql`, deploys the `authority` schema,
then applies the numbered `sead_identity` SQL files in lexical order. The
generated authority SQL drops and recreates `authority` with `CASCADE`, creates
the required extensions, and builds the configured reconciliation views and
functions. Use it only when that schema replacement is appropriate for the
target database. Store credentials in `~/.pgpass` or `PGPASSFILE`, not in
command arguments.

Use `--schema authority` to install only the authority schema or
`--schema sead_identity` to install or upgrade only the identity schema. The
identity step runs the file written by `schema/build_identity_sql.sh`. It records
each applied script in `sead_identity.schema_migrations`, runs only the missing
ones in one transaction, and is safe to run again. The grants in
`013_service_grants.sql` run every time.

A database installed through `012` before that table existed is adopted: the
existing scripts are recorded without being run. An older installation is
refused; apply its missing scripts by hand first.

A new identity script must have a higher number than the existing ones. Do not
change a script that has been released, because it is not run again.

`011_resolve_batch_idempotency.sql` and
`012_scope_entity_contracts.sql` are the latest table changes. Together with
`010` they rename `sead_internal_id` to
`aggregate_id`, add the `resolve_batches` table, and add the
`scope_entity_contracts` table.

`012_scope_entity_contracts.sql` must be applied before the Shape Shifter client
starts registering provider-scope contracts. Provider scopes have no contract
rows before that change, so no backfill is needed. Existing internal scopes
(`sead://admin`, `sead://migration`, `sead://reconciliation`) stay valid without
contracts.

`013_service_grants.sql` gives the `sead_authority` role `SELECT`, `INSERT` and
`UPDATE` on the identity tables. It does nothing when the role does not exist.
Create the role before installing, with membership in `sead_read` so it can read
the SEAD tables, and use it as `SEAD_AUTHORITY_OPTIONS_DATABASE_USER` and
`SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_USER`. On a database that already has
`sead_identity`, run the identity step again.

### Installing from a release

Releases from `main`, and the `schema-staging` pre-release built from `staging`,
carry `authority.sql` and `sead_identity.sql`:

```
https://github.com/humlab-sead/sead_authority_service/releases/latest/download/authority.sql
https://github.com/humlab-sead/sead_authority_service/releases/download/schema-staging/authority.sql
```

On a rebuilt database, run them in this order:

1. Create the `sead_authority` role if it is missing.
2. `psql -f authority.sql` (drops and recreates `authority`).
3. Restore the `sead_identity` backup, if there is one (see below).
4. `psql -f sead_identity.sql` (installs the schema, or applies changes newer than the backup).

### Rebuilding a database

`scripts/rebuild_database_with_identity.sh` runs the whole sequence: back up
`sead_identity`, check the `sead_authority` role, run your rebuild command,
install `authority.sql`, restore the backup, run `sead_identity.sql` and check
the row counts and access grants. Stop the Authority Service first, because
identities issued after the backup are lost.

```bash
scripts/rebuild_database_with_identity.sh --database "$DB_NAME" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER" \
  --rebuild-dir ../sead_change_control -- ./bin/deploy-staging <its options>
```

It asks for the database name before changing anything. If a step fails after the
backup, run it again with the `--backup-file` it prints. `--help` lists the rest.

### Backing Up and Restoring `sead_identity`

`sead_identity` stores issued identities that cannot be regenerated, so back it
up before replacing or dropping the database. `authority` needs no backup: it is
rebuilt from SEAD data by the commands above.

```bash
scripts/backup_identity_schema.sh --database "$DB_NAME" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER"

scripts/restore_identity_schema.sh --file backups/<file>.dump \
  --database "$DB_NAME" --host "$DB_HOST" --port "$DB_PORT" --user "$DB_USER"
```

The backup includes data, owners and grants, and is written to `backups/` unless
`--output` is given. The restore runs in one transaction. Afterwards, run the
identity step to apply scripts newer than the backup. The restore stops if
`sead_identity` already exists, unless `--replace` is given, which drops the
schema and everything in it first.

### Verify After Deployment

```sql
-- Both schemas and required extensions
SELECT schema_name FROM information_schema.schemata WHERE schema_name = 'sead_identity';
SELECT schema_name FROM information_schema.schemata WHERE schema_name = 'authority';
SELECT extname FROM pg_extension WHERE extname = 'pgcrypto';
SELECT to_regprocedure('authority.fuzzy_site(text,integer)');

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
| `SIMS_CONTRACT_REGISTRATION_TOKEN`       | (secret)                    | Token that a caller sends in `X-SIMS-Caller-Token` when it registers provider-scope contracts. The matching caller entry lives under `identity.contract_registration.callers` in `config/config.yml`. An unset token keeps the caller disabled and registration closed. |

The identity module has its own connection pool, opened by `setup_config_store()` from `options:identity_database` and used through `get_identity_connection()`. The setting is required, and the service does not start without a reachable identity database. It may name the same database as `options:database`. The identity backup and restore scripts still read `SEAD_AUTHORITY_OPTIONS_DATABASE_*`, so keep both settings on one database until those scripts use the identity setting.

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

## Configuration

### `config/identity_policy.yml`

Loaded once at startup by `src.identity.policy.IdentityPolicy`. This describes the current legacy implementation, which uses per-entity subtype defaults. It is not the target SIMS identity contract: the target uses generic allocator code with independently validated SIMS configuration and does not consume Shape Shifter's target model.

**Fields per entity entry:**

| Field              | Values                                                  | Meaning                                                                    |
|--------------------|---------------------------------------------------------|----------------------------------------------------------------------------|
| `entity_subtype`   | `provider_owned` \| `shared_metadata` \| `relationship` | Classification driving default behaviour                                   |
| `accept_uuid`      | `true` / `false`                                        | Legacy behavior: whether a caller-supplied UUID is accepted as the Tracked Identity; the target contract retains it as a source key and SIMS mints its own tracked UUID |
| `allow_allocation` | `true` / `false`                                        | Whether the service may mint a new Tracked Identity when no match is found |
| `auto_confirm`     | `true` / `false`                                        | Whether Binding Sets are auto-confirmed without manual review (D6)         |

**Subtype defaults:**

| Subtype           | `accept_uuid` | `allow_allocation` | `auto_confirm` |
|-------------------|---------------|--------------------|----------------|
| `provider_owned`  | `false`       | `true`             | `true`         |
| `shared_metadata` | `true`        | `false`            | `false`        |
| `relationship`    | `false`       | `false`            | `false`        |

Entities not listed in the file fall back to the `defaults:` block (currently `shared_metadata` conservative defaults: no allocation, no auto-confirm).

**Phase coverage as of 2026-04-06:**

| Entity                                                            | Subtype           | Phase             |
|-------------------------------------------------------------------|-------------------|-------------------|
| `site`, `sample_group`, `sample`, `dataset`                       | `provider_owned`  | Phase 1–2 (live)  |
| `taxa_tree_master`, `feature_type`, `method`, `data_type`, `unit` | `shared_metadata` | Phase 3 (planned) |
| `sample_dimension`, `abundance`                                   | `relationship`    | Phase 3 (planned) |

### Refreshing the Legacy Policy from Shape Shifter

The current `identity_policy.yml` was seeded from Shape Shifter's `sead_standard_model.yml`. Until the generic SIMS configuration replaces this legacy process:

1. Open `sead_standard_model.yml` in the Shape Shifter repo (`resources/target_models/`).
2. For each entity, check the `identity_tracking` and `reconciliation` fields.
3. Update `config/identity_policy.yml` to reflect new or changed entity entries.
4. Run the unit test suite to verify policy loads correctly: `uv run pytest tests/identity/test_policy.py -v`.
5. Regenerate `docs/SIMS/SHAPE_SHIFTER_TARGET_MODEL_ENTITY_REPORT.md` from Shape Shifter's superset model:

  ```bash
  cd /path/to/sead_shape_shifter
  python scripts/generate_target_model_docs.py resources/target_models/sead_standard_model.yml --format sims --output-dir /tmp/sims-docs
  cp /tmp/sims-docs/sead_standard_model.sims.md /path/to/sead_authority_service/docs/SIMS/SHAPE_SHIFTER_TARGET_MODEL_ENTITY_REPORT.md
  ```

There is no automated sync — this is intentional (D5: avoids runtime cross-repo dependency).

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

**Cause:** At least one entity type in the batch has `auto_confirm: false` in the policy (e.g. shared metadata entities like `taxa_tree_master`).  
**Fix:** This is correct behaviour. Use `POST /identity/binding-sets/{id}/confirm` to confirm manually after review, or update the policy if auto-confirm is appropriate for that entity type.
