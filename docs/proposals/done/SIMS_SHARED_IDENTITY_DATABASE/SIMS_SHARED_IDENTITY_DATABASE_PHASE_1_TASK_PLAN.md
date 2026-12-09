# Task Plan: Separate Identity Connection (Phase 1)

## Phase Summary

**Goal:** The service reads and writes identity data in the database named by `options:identity_database`.

**Readiness:** Validated. The plan assumes, as the phase plan does, that the proposal's items "to confirm at approval" are approved: a separate database and a required `options:identity_database` with no fallback. The proposal's status still reads "draft for review"; approval is the phase's only dependency and must be given before implementation.

**Sources:** [proposal](./SIMS_SHARED_IDENTITY_DATABASE.md), [phase plan, Phase 1](./SIMS_SHARED_IDENTITY_DATABASE_PHASE_PLAN.md#phase-1-separate-identity-connection)

**Constraints**

- Keep the identity HTTP API, the tables and the `sead_identity` schema name unchanged. SIMS does not read SEAD tables.
- No transaction spans both databases.
- This is a breaking configuration change, and the release notes must say so.
- Tests never connect to a real identity database.

**Acceptance criteria**

- [x] `PH1-AC-1` (from `P-AC-4`) The service does not start when `options:identity_database` is missing or unreachable, and never uses `options:database` instead.
- [x] `PH1-AC-2` (from `P-AC-2`) A binding created through one instance is returned by a second instance that uses another SEAD database and the same identity database.
- [x] `PH1-AC-3` (from `P-AC-3`) Concurrent allocations from two such instances never return the same ID for an entity type.
- [x] `PH1-AC-4` (from `P-AC-1`) Identity requests write only the identity database, reconciliation reads only the SEAD database, and bindings survive a rebuild of the SEAD database.

If the repository no longer matches a finding below, stop and report it. Do not design a replacement or widen the scope.

## Repository Findings

**Repository basis:** branch `dev`, commit `1280d2b`, 2026-12-08, no uncommitted changes.

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/configuration/setup.py::get_connection`, `_ACTIVE_CONNECTION` | One pool (`runtime:connection_pool`) and one context variable. A nested call reuses the active connection. | The identity pool needs its own runtime key and its own context variable. |
| `src/configuration/setup.py::setup_config_store` | A missing `options:database` only logs a warning. | Keep that for SEAD. Fail for a missing identity database. |
| `src/utility.py::replace_env_vars`, `create_db_uri` | An unset `${VAR}` becomes `""`. With all fields empty the URI is `postgresql://@:/`, which libpq completes from its own defaults. | Check that `host`, `port`, `dbname` and `user` are non-empty. Checking that the block exists is not enough. |
| `src/utility.py::env2dict` (checked by running it) | `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_PASSWORD` is stored as `options:identity:database:password`, because every `_` separates a level. `options:database` gets its password only this way. | The `identity_database` block in `config.yml` must name all five variables, including `password`. `env2dict` stays unchanged. |
| `src/configuration/setup.py::shutdown_connection_pool` | After closing the pool, leftover code raises `ValueError` because nothing sets `runtime:connection` or `runtime:connection_factory`. `main.shutdown` logs the error. | Remove the leftover code, so that both pools close without an error. |
| `src/identity/repository.py`, `src/identity/service.py` | All identity database access goes through `get_connection()`. | These are the only service modules to move. |
| `scripts/seed_identity_scopes.py::_seed` | Reads and writes `sead_identity.source_scopes` through `get_connection()`. | Move it too. |
| `src/strategies/query.py`, `rag_hybrid_strategy.py`, `src/scripts/populate_embeddings.py`, `src/mcp/` | SEAD data only. No code outside `src/identity/` queries `sead_identity`. | Unchanged. |
| `tests/identity/test_repository.py`, `test_scope_contracts_repository.py`, `test_scope_contracts_service.py`, `test_service.py` | Patch `get_connection` in the identity modules by name. | Update the patch targets. |
| `tests/identity/test_service_integration.py`, `test_reconciliation_contract_integration.py` | Query `sead_identity` tables through `get_connection()`. | Move those queries to the identity connection. SEAD and `authority` queries stay. |
| `tests/identity/conftest.py::setup_identity_config` | Skips unless the SEAD variables name the disposable database. It does not look at identity variables, and `.env` is loaded on import. | The guard must also check the identity variables. |
| `tests/identity/test_rebuild_with_identity.py` | Creates and drops databases on a disposable PostgreSQL server (`IDENTITY_SQL_INTEGRATION=1`, `PG*` variables). | Use the same pattern for the two-instance test. |
| `deployment/container/Makefile` (config sync), `podman-compose.yml` | A mounted `config.yml` that differs from the source is kept. `.env` is host-owned. | Each deployment must add both the `config.yml` block and the variables. |
| `.releaserc.json` | Release notes are generated with the `angular` preset and the `BREAKING CHANGE` keyword. | Announce the change with a `BREAKING CHANGE:` footer. Do not edit `CHANGELOG.md` by hand. |

## Scope

**In scope:** the second connection pool, identity callers, configuration for deployment, local development and tests, tests for the four criteria, and documentation of the new setting.

**Out of scope:** identity install, backup, restore, rebuild and scheduled backup scripts and their procedures (Phase 2); creating the database or switching instances (Phase 3); schema, API and allocation rules; automatic fallback; any change to how `options:database` is validated.

**Delivery:** one pull request into `dev`. Areas 1 to 3 do not work separately.

## Work Breakdown

### Area 1: Add and require the identity pool

**Objective:** Startup opens two pools, or fails with a message that names the identity setting.

**Affected code:** `src/configuration/setup.py`, `src/configuration/__init__.py`, `tests/configuration/test_setup.py`.

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Add `get_identity_connection()` with its own active-connection tracking.
  * **Target:** `setup.py::get_connection`; `NEW` `setup.py::get_identity_connection`; export in `__init__.py`.
  * **Current → required:** One context variable → one per pool, so a nested call can only receive a connection of its own pool.
  * **Implementation:** Move the commit, rollback and reuse logic into one private helper that takes the runtime key and the context variable. `get_connection()` passes `runtime:connection_pool`; `get_identity_connection()` passes `NEW` `runtime:identity_connection_pool`. A missing identity pool raises `ValueError` that names the identity pool.
  * **Constraints:** `get_connection()` keeps its name and behavior. The identity function never reads the SEAD pool.
  * **Validation:** `V-1`: nesting each function inside the other yields two different connections; nesting a function inside itself reuses one; an error in the outer identity block rolls back only the identity connection; with only the SEAD pool present, `get_identity_connection()` raises.
* [x] `T1.2` **Change:** Require, validate, open and log the identity database at startup.
  * **Target:** `setup.py::setup_config_store`, `setup.py::_setup_connection_pool`.
  * **Current → required:** Only the SEAD pool is opened → `options:identity_database` is also read and its pool opened.
  * **Implementation:** Add the parameter `identity_db_opts_path: str | None = "options:identity_database"`. Before opening any pool, raise `ValueError` if the block is absent or `host`, `port`, `dbname` or `user` is empty; name the missing fields. Let `_setup_connection_pool` take the runtime key to store, and keep `runtime:dsn` for SEAD only. Pass `pool_timeout` to `pool.wait()`. If the identity pool cannot open, close both pools and raise an error giving `dbname`, `host` and `port`. On success log those and `user`.
  * **Constraints:** Never log a password or DSN. Never copy values from `options:database`. A missing `options:database` still only warns.
  * **Validation:** `V-1`: block absent while `options:database` is complete → raises, and no pool is constructed; each required field empty → raises and names it; identity port `127.0.0.1:1` with `pool_timeout: 1` and a real pool → raises, no password in the message; both valid with mocked pools → two runtime keys and one log line with the database name. `V-3`: a real `uvicorn` process exits non-zero for the missing and unreachable cases.
* [x] `T1.3` **Change:** Close both pools at shutdown.
  * **Target:** `setup.py::shutdown_connection_pool`.
  * **Current → required:** Closes one pool, then raises → closes both and returns.
  * **Implementation:** Close each pool that exists. Remove the `runtime:connection` and `runtime:connection_factory` code.
  * **Constraints:** `tests/strategies/test_modification_type.py` mentions `runtime:connection` in a skipped test; leave it.
  * **Validation:** `V-1`: both pools' `close` are awaited and no exception is raised; with no pools it also returns.

**Completion evidence:** `V-1` passes.

### Area 2: Configure both databases

**Objective:** Every tracked configuration and test fixture sets the identity database explicitly.

**Affected code:** `config/config.yml`, `tests/config/config.yml`, `deployment/container/.env.example`, `.env.dev.example`, `tests/identity/conftest.py`, `tests/configuration/test_config.py`.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T2.1` **Change:** Add `options:identity_database`.
  * **Target:** `config/config.yml`, `tests/config/config.yml`.
  * **Current → required:** No block → a block with the same fields as `options:database`.
  * **Implementation:** In `config/config.yml` set `dbname`, `host`, `port`, `user` and `password` to `${SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_<FIELD>}`, with the same three pool settings. An unset password becomes empty and libpq then uses the password file. In `tests/config/config.yml` repeat the placeholder values of its `database` block.
  * **Constraints:** Do not point the identity variables at the SEAD variables inside the YAML; that would be a fallback.
  * **Validation:** `V-1`: in `test_config.py`, load `config/config.yml` with the five variables set and assert each value under `options:identity_database`, including `password`.
* [x] `T2.2` **Change:** Add the five variables to both environment templates.
  * **Target:** `deployment/container/.env.example`, `.env.dev.example`.
  * **Current → required:** SEAD variables only → identity variables beside them, with a comment: set them to the same database as SEAD until the shared identity database exists, and never point a test instance at the shared one.
  * **Constraints:** Placeholders only. No real host, port or database server details.
  * **Validation:** `V-7`.
* [x] `T2.3` **Change:** Point identity integration tests at the disposable database for both settings.
  * **Target:** `tests/identity/conftest.py::setup_identity_config`.
  * **Current → required:** Checks the SEAD host, port and name → also requires the identity host, port and name to equal `_DISPOSABLE_DB`, and closes both pools afterwards.
  * **Implementation:** Extend the comparison and the docstring; use `shutdown_connection_pool()` for teardown.
  * **Constraints:** Skip, never connect, when any of the six values differs.
  * **Validation:** `V-4` runs; setting a different identity database name makes the tests skip.

**Completion evidence:** `V-1` passes and `V-4` connects only to the disposable database.

### Area 3: Move identity code to the identity pool

**Objective:** No identity query uses the SEAD pool.

**Affected code:** `src/identity/repository.py`, `src/identity/service.py`, `scripts/seed_identity_scopes.py`, identity tests.

**Dependencies:** Areas 1 and 2.

**Tasks:**

* [x] `T3.1` **Change:** Use `get_identity_connection()` in the identity module.
  * **Target:** every `get_connection` use in `repository.py` and `service.py`, and the module docstring of `repository.py`.
  * **Current → required:** SEAD pool → identity pool. The outer transactions in `IdentityService` and the repository calls inside them must use the same function, or they stop sharing a transaction.
  * **Implementation:** Replace the import and all calls in both files together. Update the patch targets in the four unit test files listed in the findings.
  * **Constraints:** No query, API or locking change.
  * **Validation:** `V-2`; `V-4` covers atomic batch and replay behavior; `V-7` finds no remaining `get_connection` in `src/identity/`.
* [x] `T3.2` **Change:** Seed scopes in the identity database.
  * **Target:** `scripts/seed_identity_scopes.py::_seed` and its docstring.
  * **Current → required:** `get_connection()` → `get_identity_connection()`.
  * **Validation:** `V-3`: run `--verify` against the test databases with one well-known scope deleted from the identity database only; it exits 1.
* [x] `T3.3` **Change:** Move identity-table queries in the integration tests.
  * **Target:** `test_service_integration.py`, `test_reconciliation_contract_integration.py`.
  * **Current → required:** `get_connection()` for `sead_identity` queries → `get_identity_connection()`.
  * **Constraints:** Keep `get_connection()` for the `authority` and `public` queries, including the savepoint and read-only tests.
  * **Validation:** `V-4`.

**Completion evidence:** `V-2`, `V-4` and `V-7` pass.

### Area 4: Check two instances on disposable databases

**Objective:** One opt-in test shows `PH1-AC-1` to `PH1-AC-4` with real processes and databases.

**Affected code:** `NEW` `tests/identity/test_two_instances_integration.py`.

**Dependencies:** Areas 1 to 3.

**Tasks:**

* [x] `T4.1` **Change:** Add the two-instance test.
  * **Target:** `NEW` `tests/identity/test_two_instances_integration.py`.
  * **Current → required:** No test uses two databases → two `uvicorn main:app` processes with different SEAD databases and one identity database. Separate processes are needed because the configuration store is one per process.
  * **Implementation:**
    1. Skip unless `IDENTITY_SQL_INTEGRATION=1` and `PGHOST` is `127.0.0.1` or `localhost`.
    2. Create `sead_a`, `sead_b` and `identity` databases with unique suffixes, and drop them afterwards. Install the output of `schema/build_identity_sql.sh` in all three, so that the SEAD databases hold the old schema an instance must not write.
    3. In each database insert a `site` row into `sead_identity.internal_id_allocators`. In each SEAD database create a stub `authority.fuzzy_site(text, integer)` returning `(site_id integer, label text, name_sim double precision)`.
    4. Start both instances with `CONFIG_FILE=config/config.yml`, `ENV_FILE=/dev/null` and all ten database variables set explicitly (empty passwords), so that a local `.env` cannot supply a target. Wait for `/is_alive`.
    5. Use `POST /identity/resolve` with `entity_type: site`, a `business_key` signal and a `sead://test-two-instances/<hex>` scope.
  * **Constraints:** Loopback server only. Stop the processes even when an assertion fails.
  * **Validation:** `V-3` with these cases:
    * Shared binding: a key resolved through A, then through B with a new `run_id`, returns the same `target_id` and `tracked_identity_uuid` with outcome `matched`; B returns A's binding set from `GET /identity/binding-sets/{uuid}`.
    * Concurrency: at least 50 distinct keys sent concurrently, half to each instance, return 50 distinct `target_id` values.
    * Separation: `sead_identity` row counts in both SEAD databases are unchanged; `GET /reconcile/readiness?type=site` is ready on both, and not ready on B after its stub is dropped while A stays ready.
    * Rebuild: drop `sead_a` with force and create it again empty; A still resolves an earlier key to the same `target_id`.
    * Startup: a process without the identity variables, and one with an identity port that refuses connections, each exit non-zero.
    * Seeding: with one well-known scope deleted from the identity database only, `scripts/seed_identity_scopes.py --verify` run with instance A's variables exits 1.

**Completion evidence:** `V-3` passes with no skipped case.

### Area 5: Document the setting and announce the break

**Objective:** An operator who follows the documentation can start the new version.

**Affected code:** documentation listed below; the commit message.

**Dependencies:** Areas 1 to 4.

**Tasks:**

* [x] `T5.1` **Change:** Document the second database.
  * **Target:** `docs/OPERATIONS.md` (variable table), `docs/SIMS/OPERATIONS.md` (variables and the sentence saying no identity connection setting is needed), `deployment/container/README.md`, `docs/RELEASE_CHECKLIST.md` (variables and mounted `config.yml` block), `docs/DEVELOPMENT.md` (`.env` example and disposable database variables), `docs/TESTING.md`, `docs/DESIGN.md` (connection section), `docs/DIAGRAMS.md` (pool nodes), `src/identity/README.md`, `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`.
  * **Current → required:** One connection → identity code uses `get_identity_connection()`; all other code uses `get_connection()`; both databases are configured and may be the same one.
  * **Constraints:** Do not describe the shared database as created or in use, and leave install, backup, restore and rebuild procedures to Phase 2.
  * **Validation:** `V-8`.
* [x] `T5.2` **Change:** Put the breaking change in the release notes.
  * **Target:** the implementing commit.
  * **Implementation:** Use a `feat(config):` subject and a `BREAKING CHANGE:` footer saying: `options:identity_database` is required; add the block to a mounted `config.yml` and the five variables to `.env` before upgrading; until the shared identity database is created, set them to the current SEAD database.
  * **Constraints:** Use the footer, not only `!` in the subject.
  * **Validation:** `V-8`.

**Completion evidence:** `V-8` passes.

## Acceptance-Criteria Coverage

| Criterion | Milestone | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|---|
| `PH1-AC-1` | `VM-1` | `T1.2`, `T2.1`, `T4.1` | `V-1`, `V-3` | Startup fails for missing, empty and unreachable settings with a complete SEAD setting present. |
| `PH1-AC-2` | `VM-2` | `T1.1`, `T3.1`, `T4.1` | `V-3` | B returns the identity and binding set created through A. |
| `PH1-AC-3` | `VM-2` | `T3.1`, `T4.1` | `V-3` | No duplicate `target_id` across concurrent requests. |
| `PH1-AC-4` | `VM-2` | `T1.1`, `T3.1`, `T3.2`, `T4.1` | `V-3`, `V-7` | SEAD identity tables unchanged; readiness follows the SEAD database; bindings survive the rebuild. |
| Existing behavior | `VM-3` | `T2.3`, `T3.3` | `V-2`, `V-4`, `V-5` | Existing tests pass with both settings on one database. |

## Validation And Testing

For `V-3`, start a disposable server first and remove it afterwards:

```bash
podman run --rm -d --name sead-identity-two-db -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55440:5432 docker.io/postgis/postgis:18-3.6
podman stop sead-identity-two-db
```

For `V-4`, create or start the disposable database as described in [DEVELOPMENT.md](../../../DEVELOPMENT.md#disposable-database-for-integration-tests). Set `SIMS_INTEGRATION_DB=1` and both the `SEAD_AUTHORITY_OPTIONS_DATABASE_*` and `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*` variables to `127.0.0.1`, `55432`, `sead_staging`, `postgres`. Run it **before the first edit** as well, to record its baseline.

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Configuration and pools | `uv run pytest tests/configuration -q` | `PH1-AC-1` | Pass, including new cases | Pass as part of `V-5`; new cases do not exist |
| `V-2` | Identity unit tests | `uv run pytest tests/identity -q` | Existing behavior | Pass | Pass as part of `V-5` |
| `V-3` | Two instances | `IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres uv run pytest tests/identity/test_two_instances_integration.py -v` | `PH1-AC-1` to `PH1-AC-4` | All cases pass | Not run: test does not exist |
| `V-4` | Integration tests, one database | `uv run pytest -o addopts='' -q tests/identity/test_service_integration.py tests/identity/test_reconciliation_contract_integration.py` | `VM-3` | No new failure or skip | Not run: planning did not start or write the existing disposable database |
| `V-5` | Full suite | `uv run pytest tests -q` | `VM-3` | Pass | Pass: 1436 passed, 78 skipped |
| `V-6` | Lint and imports | `uv run ruff check src tests main.py && uv run black --check src tests main.py && uv run isort --check-only src tests main.py && uv run pylint src tests main.py && python scripts/check_imports.py` | Code quality | Pass | Pass for ruff, black, isort and imports; pylint run only on `src/configuration`, `src/identity`, `main.py`, `tests/configuration` (10.00) |
| `V-7` | Static search | `grep -rnw get_connection src/identity scripts/seed_identity_scopes.py` returns nothing; read the diff of both `.env` templates for placeholders only | `PH1-AC-4`, `T2.2` | No match; no real server details | Not run: matches exist before the change |
| `V-8` | Documentation and commit review | Read each file in `T5.1` against the code; check the footer with `git log -1 --format=%B` | `T5.1`, `T5.2` | Statements match the code; footer present | Not run: nothing changed yet |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Identity pool | `src/configuration/setup.py`, `src/configuration/__init__.py` | `T1.1`-`T1.3` | `V-1` |
| Configuration | `config/config.yml`, `tests/config/config.yml`, `deployment/container/.env.example`, `.env.dev.example` | `T2.1`, `T2.2` | `V-1`, `V-7` |
| Identity callers | `src/identity/repository.py`, `src/identity/service.py`, `scripts/seed_identity_scopes.py` | `T3.1`, `T3.2` | `V-2`, `V-7` |
| Updated tests | `tests/configuration/test_setup.py`, `test_config.py`, the identity test files and `conftest.py` named above | `T1.1`-`T3.3` | `V-1`, `V-2`, `V-4` |
| Two-instance test | `NEW` `tests/identity/test_two_instances_integration.py` | `T4.1` | `V-3` |
| Documentation and release note | files in `T5.1`; commit footer | `T5.1`, `T5.2` | `V-8` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Identity pool | Done | Proposal approval | Running this plan was taken as approval. The proposal's status line was not changed. |
| 2. Configuration | Done | Area 1 | |
| 3. Identity callers | Done | Areas 1, 2 | |
| 4. Two-instance test | Done | Areas 1-3 | |
| 5. Documentation and release note | Done | Areas 1-4 | |

## Execution Record

2026-12-08, from `dev` at `1280d2b`, on branch `feat/connect-to-the-identity-database-separately`.

| Check | Result |
|---|---|
| `V-1` | Pass: 246 passed. |
| `V-2` | Pass: 280 passed, 66 skipped (opt-in database tests). |
| `V-3` | Pass: 7 passed, none skipped. With `src/identity/` temporarily pointed back at the SEAD pool, the four identity cases failed. |
| `V-4` | Same as baseline, before and after: 41 passed, 1 skipped, 1 failed. The failure, `test_phase1_record_selection_read_only` (`Unsupported record type 'feature_type'`), and the skip (`sample_group` allocator not bootstrapped) existed before the first edit. A different identity database name made all 43 skip. |
| `V-5` | Pass: 1449 passed, 85 skipped. |
| `V-6` | Pass: ruff, black, isort, import check, and pylint on `src tests main.py` (10.00). |
| `V-7` | Pass: no match; both `.env` templates hold placeholders only. |
| `V-8` | Pass: documentation read against the code; `git log -1 --format=%B` shows the footer on the implementing commit. |

**Deviations and additions**

- The two-instance test sends 60 concurrent keys, and all three databases start the `site` allocator at the same ID, so separate allocators would collide.
- Its missing-setting case sets the identity variables to empty values, so that a local `.env` cannot supply them.
- A pool that fails to open is now closed for the SEAD database too, since both use the same function.
- The connection example in `AGENTS.md` no longer awaits `get_connection()`, which did not work.

**Follow-up**

- `scripts/seed_identity_scopes.py` was already not black-formatted, and its docstring names a `DATABASE_URL` override that the script does not read.

## Definition Of Done

- [x] `PH1-AC-1` to `PH1-AC-4` have passing results from `V-1`, `V-3` and `V-7`.
- [ ] `V-2`, `V-4`, `V-5` and `V-6` pass, with the `V-4` result compared to its baseline.
- [x] All areas and deliverables are complete, and documentation matches the code.
- [x] The commit carries the `BREAKING CHANGE:` footer.
- [x] Deviations and follow-up work are recorded in this plan.

## Risks And Open Questions

- **Backups follow the SEAD setting until Phase 2.** The backup scripts still read `SEAD_AUTHORITY_OPTIONS_DATABASE_*`. A deployment that points the identity setting elsewhere before Phase 2 would back up the wrong schema. The release note therefore says to keep both on the current SEAD database; switching is Phase 3.
- **Upgrades fail until configured.** Deployments and local `.env` files without the new variables no longer start. This is intended.
- **Identity database outage stops startup.** An instance that cannot reach it also serves no reconciliation requests after a restart, as the proposal requires.
- **More server connections.** Each instance opens a second pool of 2 to 10 connections. Check that the server's connection limit allows it before Phase 3.

No open question changes the implementation.
