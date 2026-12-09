# Task Plan: Operating Tools And Documentation (Phase 2)

## Phase Summary

**Goal:** Install, upgrade, backup, restore and copy work against the identity database, and a SEAD rebuild no longer involves it.

**Readiness:** Validated. Phase 1, the only dependency, is on `dev`.

**Sources:** [proposal](./SIMS_SHARED_IDENTITY_DATABASE.md), [phase plan, Phase 2](./SIMS_SHARED_IDENTITY_DATABASE_PHASE_PLAN.md#phase-2-operating-tools-and-documentation)

**Constraints**

- Extend the existing backup and restore scripts and timer; do not replace them.
- Identity tools read `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*` and never fall back to `SEAD_AUTHORITY_OPTIONS_DATABASE_*`.
- Experiments and tests use a copy of the identity database. Tests run only against a disposable local server.
- Do not write server addresses, ports, versions or backup settings of the real servers into the repository.
- Do not describe the shared identity database as created or in use.

**Acceptance criteria**

- [x] `PH2-AC-1` (from `P-AC-5`) Operations documentation covers install, upgrade, backup, restore and copy, including the proposal's five restore steps and backup recommendations.
- [x] `PH2-AC-2` (from `P-AC-1`) The SEAD rebuild procedure neither backs up nor restores identity data, and does not change the identity database.
- [x] `PH2-AC-3` (from `P-AC-6`) The backup and restore tools back up the identity database and restore it into an empty one, with the same data and access rights.

If the repository no longer matches a finding below, stop and report it. Do not design a replacement or widen the scope.

## Repository Findings

**Repository basis:** branch `dev`, commit `a31273e`, 2026-12-08, no uncommitted changes.

| Evidence | Finding | Planning implication |
|---|---|---|
| `scripts/backup_identity_schema.sh`, `restore_identity_schema.sh` | Connection defaults come from the SEAD variables in `<root>/.env`, then `~/vault` for host and user. Restore always requires `--database`. | Switch the variables. Keep the vault fallback: the identity database runs on the same server. |
| `deployment/container/bin/scheduled_identity_backup.sh` | Database, host, port, user and password come from the SEAD variables. `SEAD_IDENTITY_BACKUP_HOST` and `_USER` override. | Switch the variables and keep the overrides. `.env` already holds the identity variables, which the service requires. |
| `deployment/container/Makefile::setup`, `deployment/scripts/sync-to-deploy` | Both copy `backup_identity_schema.sh` into the deployment's `bin/`. | No change to either. Deployments must sync the bundle to get the new scripts. |
| `schema/create_schema.sh` | One target (`g_db`, `g_host`, …) for both schemas, from the SEAD variables. `--schema` defaults to `both`. | Each schema needs its own default target. |
| Restore into an empty database (run during planning) | Rows, table and schema grants and default privileges match the source. `pgcrypto` is missing, and running `sead_identity.sql` afterwards does not add it, because `000_schema.sql` is recorded as applied. | The restore script must create the extension. |
| `scripts/rebuild_database_with_identity.sh` | Backs up, restores and installs `sead_identity` around a rebuild command. Its usage example names a server port and an administrator role. | Remove the identity steps, rename the script and use placeholders in the example. |
| `git grep` in this repository; search in `sead_change_control` and `sead_shape_shifter` | Only `docs/SIMS/OPERATIONS.md` and `tests/identity/test_rebuild_with_identity.py` name the rebuild script. Its header refers to `humlab-sead/sead-deployment#3`. | Update both. Mention the rename in the release note, since a caller outside these repositories cannot be ruled out. |
| `schema/build_identity_sql.sh`, `.releaserc.json` | `sead_identity.sql` applies only missing scripts and is attached to `main` releases. | Install and upgrade need documentation only. |
| `schema/sql/identity/009`, `010`; `src/identity/repository.py` (`mint`) | `internal_id_allocators(entity_type, next_internal_id)` holds the next ID; a missing row stops allocation. Issued IDs are in `tracked_identities.aggregate_id`. | The documented allocator step must raise existing rows and add missing ones. |
| `docs/RELEASE_CHECKLIST.md` section 6 | Runs `create_schema.sh --schema both --database <db>`, which installs `sead_identity` into the SEAD database. | Split into one step per database. |
| `tests/identity/test_two_instances_integration.py` | Has helpers to create databases and run real service processes (`psql`, `service_env`, `start_service`, `wait_until_alive`, `resolve`, `free_port`). | Reuse them in the restore drill. |
| `scripts/backup_identity_schema.sh` and `restore_identity_schema.sh` (`source "$root_dir/.env"`); `create_schema.sh` (`source .env`) | A local `.env` overrides environment variables. | Tool tests run copies of the scripts in a temporary directory. |

## Scope

**In scope:** connection settings of the identity install, backup, restore and scheduled backup scripts; restore into an empty database; the SEAD rebuild script; a restore drill; operations documentation.

**Out of scope:** creating the database, switching instances, removing old schemas and handing the recommendations to operations (Phase 3); monthly retention, off-machine copies, failure alerts and point-in-time recovery (operations); a script that raises allocators; schema, API and service code; the identity backfill.

**Delivery:** one pull request into `dev`.

## Work Breakdown

### Area 1: Point the identity tools at the identity database

**Objective:** Every identity tool reaches the identity database by default and restores it completely.

**Affected code:** the scripts below; `NEW` `tests/identity/test_identity_tools.py`.

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Read identity connection defaults in backup and restore.
  * **Target:** `scripts/backup_identity_schema.sh`, `scripts/restore_identity_schema.sh` (defaults and `usage`).
  * **Current → required:** SEAD variables → `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_{HOST,PORT,USER,DBNAME}`.
  * **Constraints:** Command-line options still win. Restore still requires `--database`. No SEAD fallback.
  * **Validation:** `V-1`: with only SEAD variables set and an empty `HOME`, backup exits non-zero and does not run `pg_dump`; with both sets, `pg_dump` receives the identity values.
* [x] `T1.2` **Change:** Create `pgcrypto` during restore.
  * **Target:** `scripts/restore_identity_schema.sh`, the `prepare` array.
  * **Current → required:** The extension is missing after restore into an empty database → it exists.
  * **Implementation:** Always add `create extension if not exists pgcrypto` to the commands run in the single transaction, before the drop and the dump SQL. State in `usage` that the restoring role needs `CREATE` on the database and that the roles in the backup must exist.
  * **Constraints:** A failed restore still leaves the database unchanged. Keep the check that rejects other dumps.
  * **Validation:** `V-3`: extension present after restore; with a role from the backup missing, restore fails and neither schema nor extension is created.
* [x] `T1.3` **Change:** Back up the identity database on the timer.
  * **Target:** `deployment/container/bin/scheduled_identity_backup.sh`.
  * **Current → required:** SEAD variables → identity variables, including the password used when the backup user is the service user.
  * **Constraints:** Keep `SEAD_IDENTITY_BACKUP_*`, the container host name rewrite, the 30-day retention and "delete only after a new backup". Do not change the timer or service units.
  * **Validation:** `V-1`: with `.env` naming different SEAD and identity databases, `pg_dump` receives the identity database, host, port, user and password; the output file name holds the identity database name.
* [x] `T1.4` **Change:** Give `create_schema.sh` one default target per schema.
  * **Target:** `schema/create_schema.sh` (defaults, option parsing, validation, `deploy_schema`, `deploy_identity_schema`, `print_usage`).
  * **Current → required:** One target → `authority` defaults to the SEAD variables and `sead_identity` to the identity variables.
  * **Implementation:** Keep the values of `--database`, `--host`, `--port` and `--user` separate from the defaults. Per schema use the option, else that schema's variable, else the vault file (host and user), else 5432 (port). For `--deploy`, require a complete target for each selected schema before deploying either, and log each target.
  * **Constraints:** An option applies to every selected schema, so `--schema both --database X` still installs both into one local or test database. Generation, `--bundle-only` and `--schema authority` behave as before (`Makefile::deploy-authority-schema`, `scripts/verify_sims_identity_candidates.sh`).
  * **Validation:** `V-1`: `both` without options sends `authority_schema.sql` to the SEAD database and the identity file to the identity database; `both --database x` sends both to `x`; `sead_identity` uses the identity target; `both` without identity variables fails before any `psql` call.

For `V-1`, copy `scripts/`, `schema/` and the scheduled script (to `bin/`) into `tmp_path`, with a stub `schema/authority_schema.sql`. Put fake `psql` and `pg_dump` programs first on `PATH` that record their arguments and `PGPASSWORD` (`pg_dump` also creates its `--file`). Run `create_schema.sh` with `--no-generate` and `cwd=tmp_path`, set `HOME=tmp_path`, and remove inherited `SEAD_*` and `PG*` variables.

**Completion evidence:** `V-1` and `V-7` pass.

### Area 2: Remove identity from the SEAD rebuild

**Objective:** A SEAD rebuild installs `authority` only and cannot silently destroy identity data.

**Affected code:** `NEW` `scripts/rebuild_sead_database.sh` (from `rebuild_database_with_identity.sh`, with `git mv`); `NEW` `tests/identity/test_rebuild_sead_database.py` (from `test_rebuild_with_identity.py`).

**Dependencies:** None.

**Tasks:**

* [x] `T2.1` **Change:** Rename the script and remove its identity steps.
  * **Target:** `NEW` `scripts/rebuild_sead_database.sh`.
  * **Current → required:** Seven steps around the identity schema → check or create `sead_authority`, run the rebuild command, install `authority.sql`, check access to `public` and `authority`.
  * **Implementation:** Remove the identity backup, restore, install and row-count code, the options `--no-identity-data`, `--backup-file` and `--backup-dir`, and the failure message about backups. Download and require only `authority.sql`. Keep `--release`, `--sql-dir`, `--rebuild-dir`, the confirmation and `--yes`. Keep the SEAD variables as defaults. Replace the port and role in the usage example with placeholders.
  * **Validation:** `V-2`, `V-7`.
* [x] `T2.2` **Change:** Stop when the target database holds identities.
  * **Target:** the same script, `has_identity_schema`.
  * **Current → required:** The schema is required and preserved → its presence stops the run before the confirmation and the rebuild command.
  * **Implementation:** The error says that the database holds a `sead_identity` schema, which the rebuild would destroy; that the identity database must never be rebuilt; and that `--discard-identity-schema` continues when there is nothing to keep. A database that does not exist yet passes.
  * **Constraints:** This is the only guard. It covers a rebuild aimed at the identity database and a deployment that still keeps `sead_identity` in its SEAD database.
  * **Validation:** `V-2`.
* [x] `T2.3` **Change:** Rewrite the rebuild tests.
  * **Target:** `NEW` `tests/identity/test_rebuild_sead_database.py`.
  * **Implementation:** Same opt-in and `database` fixture as today, plus a second database holding the installed identity schema and one test row. Cases:
    * A rebuild installs `authority`, leaves no `sead_identity` in the rebuilt database, and leaves the identity database's rows and `schema_migrations` unchanged.
    * A target with `sead_identity` stops; a marker file the rebuild command would create is absent and the rows remain.
    * The same target with `--discard-identity-schema` is rebuilt.
    * A wrong confirmation answer stops before the rebuild command.
  * **Validation:** `V-2`.

**Completion evidence:** `V-2` passes with no skipped case.

### Area 3: Prove the restore procedure with a drill

**Objective:** The documented restore steps work on disposable databases with a running service.

**Affected code:** `NEW` `tests/identity/test_restore_drill_integration.py`.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T3.1` **Change:** Add the restore drill.
  * **Target:** `NEW` `tests/identity/test_restore_drill_integration.py`.
  * **Implementation:** Use the skip rule and helpers of `test_two_instances_integration.py`; drop databases and stop processes even on failure.
    1. Create a SEAD database and an identity database, create the `sead_authority` role if missing, install the identity file, add a `site` allocator, and start one instance.
    2. Resolve source "before". Record per-table row contents, table and schema grants, default privileges and extensions. Run the backup script.
    3. Resolve source "after". Stop the instance (restore step 1).
    4. Run the documented query that lists submissions newer than the backup against the old database.
    5. Restore into a new empty database with the restore script, then run the identity file (step 2).
    6. Compare the restored database with the record from item 2.
    7. Run the documented allocator statement with the highest ID issued (step 4), start the instance on the restored database (step 5) and resolve both sources.
  * **Constraints:** Create the roles before installing, so that the grants exist. Use the SQL text of `T4.2` unchanged.
  * **Validation:** `V-3`: rows, grants, default privileges and extensions are equal; "before" returns `matched` with the same `target_id` and tracked UUID; the "after" submission is on the list; resubmitting "after" returns a `target_id` higher than the lost one. Add the missing-role case of `T1.2`.

**Completion evidence:** `V-3` passes with no skipped case.

### Area 4: Document operation of the identity database

**Objective:** An operator can install, upgrade, back up, restore and copy the identity database from the documentation alone.

**Affected code:** documentation below; the commit message.

**Dependencies:** Areas 1 to 3.

**Tasks:**

* [x] `T4.1` **Change:** Separate the identity database from the SEAD database in the operations guide.
  * **Target:** `docs/SIMS/OPERATIONS.md`, section "Deployment".
  * **Current → required:** Both schemas in one database, with backup and restore around a rebuild → one part for the identity database and one for the SEAD database.
  * **Implementation:**
    * **Install:** create an empty database and the `sead_authority` role, then run `releases/latest/download/sead_identity.sql` with `psql`. The role needs no `sead_read` membership for this database.
    * **Upgrade:** only with the file from a `main` release, never `schema-staging`. Try it on a copy and take a dump first. A new script must leave the previously released service working. A staging build that needs a new script cannot do real work until it is released.
    * **Backup:** the script, and the proposal's "Backup recommendations" in full, including point-in-time recovery as preferred.
    * **Copy:** back up, create a database, restore, point the test instance's identity variables at it. A change request generated against a copy must not be released.
    * **SEAD database:** install `authority` and rebuild with `scripts/rebuild_sead_database.sh`; no identity backup or restore.
    * **One database:** local, test and not-yet-switched deployments may keep both schemas together; a rebuild then needs a manual backup and restore, or `--discard-identity-schema` when there is nothing to keep.
    * Remove the sentence saying the backup scripts still read the SEAD variables.
  * **Validation:** `V-8`.
* [x] `T4.2` **Change:** Document the restore steps with commands.
  * **Target:** `docs/SIMS/OPERATIONS.md`, `NEW` section "Restoring an older backup".
  * **Implementation:** State what a restore loses and keep the proposal's five steps and order.
    * Step 1: stop every instance and any command that writes the identity database. If the old database is readable, dump it and save its allocator values before replacing it.
    * Step 2: restore into a new or existing database (`--replace`), then run the `main` release file.
    * Step 3: recover the records or list the affected submissions. From a readable old database:

      ```sql
      select sc.scope_name, s.submission_name, s.created_at, bs.change_request_name
      from sead_identity.submissions s
      join sead_identity.source_scopes sc using (scope_uuid)
      left join sead_identity.binding_sets bs using (submission_uuid)
      where s.created_at > :'backup_time'
      order by s.created_at;
      ```

      Otherwise use records outside the database, such as generated change requests. A listed change request is not released before a decision.
    * Step 4: for each entity type, take the highest ID from the restored `tracked_identities.aggregate_id`, the old allocator, the matching table in every SEAD database and generated change requests, then run:

      ```sql
      insert into sead_identity.internal_id_allocators (entity_type, next_internal_id, initialized_by)
      values (:'entity_type', :highest + 1, 'restore')
      on conflict (entity_type) do update
      set next_internal_id = greatest(internal_id_allocators.next_internal_id, excluded.next_internal_id);
      ```

      Say that this only prevents reuse of an ID and recovers nothing.
    * Step 5: start the writers.
  * **Constraints:** The variables are `psql` variables; show how to pass them with `-v`.
  * **Validation:** `V-3`, `V-8`.
* [x] `T4.3` **Change:** Bring the other documents in line.
  * **Target:** `docs/OPERATIONS.md` ("Backup and Recovery": name the identity database as data that cannot be regenerated and link to the SIMS guide), `deployment/container/README.md` ("Daily `sead_identity` backup": identity variables, bundle sync after upgrade, the daily dump covers only part of the recommendations), `docs/RELEASE_CHECKLIST.md` (the variables line in the configuration checks; section 6 split into an `authority` step for the SEAD database and an identity step for the identity database).
  * **Constraints:** Link to the SIMS guide instead of repeating it.
  * **Validation:** `V-8`.
* [x] `T4.4` **Change:** Announce the tool changes.
  * **Target:** the implementing commit.
  * **Implementation:** `feat(schema):` subject with a `BREAKING CHANGE:` footer: identity tools read the identity variables; `rebuild_database_with_identity.sh` is now `rebuild_sead_database.sh` and keeps no identities; sync the deployment bundle after upgrading.
  * **Constraints:** Do not edit `CHANGELOG.md`.
  * **Validation:** `V-8`.

**Completion evidence:** `V-8` passes.

## Acceptance-Criteria Coverage

| Criterion | Milestone | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|---|
| `PH2-AC-1` | `VM-4` | `T3.1`, `T4.1`-`T4.3` | `V-3`, `V-8` | Every topic, the five steps and the recommendations are documented; the drill follows them. |
| `PH2-AC-2` | `VM-5` | `T2.1`-`T2.3`, `T4.1` | `V-2`, `V-7`, `V-8` | The rebuild has no identity step, leaves the identity database unchanged and stops when aimed at it. |
| `PH2-AC-3` | `VM-4` | `T1.1`-`T1.4`, `T3.1` | `V-1`, `V-3` | Tools reach the identity database; a restored empty database matches the source. |

## Validation And Testing

For `V-2` to `V-4`, start a disposable server first and remove it afterwards:

```bash
podman run --rm -d --name sead-identity-tools -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55440:5432 docker.io/postgis/postgis:18-3.6
export IDENTITY_SQL_INTEGRATION=1 PGHOST=127.0.0.1 PGPORT=55440 PGUSER=postgres
podman stop sead-identity-tools
```

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Tool connection settings | `uv run pytest tests/identity/test_identity_tools.py -q` | `PH2-AC-3` | Pass | Not run: test does not exist |
| `V-2` | SEAD rebuild | `uv run pytest -o addopts='' -q tests/identity/test_rebuild_sead_database.py` | `PH2-AC-2`, `VM-5` | Pass, none skipped | Not run: test does not exist; the current rebuild tests pass |
| `V-3` | Restore drill | `uv run pytest -o addopts='' -q tests/identity/test_restore_drill_integration.py` | `PH2-AC-1`, `PH2-AC-3`, `VM-4` | Pass, none skipped | Not run: test does not exist |
| `V-4` | Identity file and two instances | `uv run pytest -o addopts='' -q tests/identity/test_identity_sql_bundle.py tests/identity/test_two_instances_integration.py` | Existing behavior | Pass | Pass: 19 passed, together with `test_rebuild_with_identity.py` |
| `V-5` | Full suite | `uv run pytest tests -q` | Existing behavior | Pass | Pass (exit code 0) |
| `V-6` | Lint | `shellcheck` on the five changed or renamed shell scripts; `uv run ruff check tests && uv run black --check tests && uv run isort --check-only tests` | Code quality | No new `shellcheck` finding | `shellcheck`: 5 `SC2155` warnings, other findings are info or style; Python checks not run during planning |
| `V-7` | Static search | `grep -n 'SEAD_AUTHORITY_OPTIONS_DATABASE_' scripts/backup_identity_schema.sh scripts/restore_identity_schema.sh deployment/container/bin/scheduled_identity_backup.sh`; `git grep -n rebuild_database_with_identity -- . ':!docs/proposals' ':!CHANGELOG.md'` | `PH2-AC-2`, `PH2-AC-3` | No match | Not run: matches exist before the change |
| `V-8` | Documentation and commit review | Compare each document in `T4.1`-`T4.3` with the scripts and the proposal; read the diff for real server details; `git log -1 --format=%B` | `PH2-AC-1` | Statements match; no server details; footer present | Not run: nothing changed yet |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Identity tools | `scripts/backup_identity_schema.sh`, `scripts/restore_identity_schema.sh`, `deployment/container/bin/scheduled_identity_backup.sh`, `schema/create_schema.sh` | `T1.1`-`T1.4` | `V-1`, `V-3` |
| SEAD rebuild script | `NEW` `scripts/rebuild_sead_database.sh`; remove `scripts/rebuild_database_with_identity.sh` | `T2.1`, `T2.2` | `V-2`, `V-7` |
| Tests | `NEW` `tests/identity/test_identity_tools.py`, `test_rebuild_sead_database.py`, `test_restore_drill_integration.py`; remove `test_rebuild_with_identity.py` | `T1.1`-`T1.4`, `T2.3`, `T3.1` | `V-1`-`V-3` |
| Documentation | `docs/SIMS/OPERATIONS.md`, `docs/OPERATIONS.md`, `deployment/container/README.md`, `docs/RELEASE_CHECKLIST.md` | `T4.1`-`T4.3` | `V-8` |
| Release note | commit footer | `T4.4` | `V-8` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Identity tools | Done | None | `V-1`, `V-7` pass |
| 2. SEAD rebuild | Done | None | `V-2`, `V-7` pass |
| 3. Restore drill | Done | Area 1 | `V-3` passes |
| 4. Documentation and release note | Done | Areas 1-3 | `V-8` passes |

## Definition Of Done

- [x] `PH2-AC-1` to `PH2-AC-3` have passing results from `V-1`, `V-2`, `V-3`, `V-7` and `V-8`.
- [x] `V-4`, `V-5` and `V-6` pass compared with their baselines.
- [x] All areas and deliverables are complete, and documentation matches the code.
- [x] The commit carries the `BREAKING CHANGE:` footer.
- [x] Deviations and follow-up work are recorded in this plan.

## Implementation Record

Run on 2026-12-08 on top of `a31273e`. Implemented in `92dc649`.

| ID | Result |
|---|---|
| `V-1` | Pass: 10 passed |
| `V-2` | Pass: 4 passed, none skipped |
| `V-3` | Pass: 3 passed, none skipped. Without the `pgcrypto` line in the restore script, the drill fails on the missing extension. |
| `V-4` | Pass: 14 passed (the baseline of 19 included 5 rebuild tests, now in `V-2`) |
| `V-5` | Pass (exit code 0) |
| `V-6` | Pass: `shellcheck` has no new finding and one fewer; `ruff`, `black` and `isort` pass on `tests` |
| `V-7` | Pass: no match |
| `V-8` | Documents compared with the scripts; links and anchors resolve; the two SQL statements are identical in the guide and the drill; no server details found. The commit carries the `BREAKING CHANGE:` footer. |

**Deviations and additions**

- The tool and drill tests remove `BASH_ENV`, which on a developer machine can change `PATH` inside the scripts.
- The documented SQL is passed to `psql` on standard input, because `-c` does not expand `-v` variables. The SQL text is unchanged.
- Extra tests: restore reads the identity variables and requires `--database`; the allocator statement adds a missing row and never lowers one.
- The guide adds that the step 3 query does not list a change request recorded after the backup for an older submission.

## Risks And Open Questions

- **Rebuild callers.** A procedure outside these repositories that calls the old script name will fail with "file not found", which is visible and changes nothing.
- **Rebuilds before the switch.** While both settings name the SEAD database, the rebuild stops at the guard. No identities there have to be kept (confirmed in the phase plan).
- **Server permissions.** Creating the database and roles on the real server needs an administrator. Phase 3 handles this.
- **For Phase 3.** Sync the deployment bundle before pointing `.env` at the identity database; the old scheduled script would keep backing up the SEAD database.

No open question changes the implementation.
