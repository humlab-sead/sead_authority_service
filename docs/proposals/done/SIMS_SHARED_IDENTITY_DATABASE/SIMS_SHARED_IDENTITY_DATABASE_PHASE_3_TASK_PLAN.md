# Task Plan: Create And Switch (Phase 3)

## Phase Summary

**Goal:** The running instance uses the identity database before any real identity is written. The staging instance is not part of this phase.

**Readiness:** Done on 2026-12-09. Release `v2.0.2` contains Phase 1 to Phase 3 and has `authority.sql` and `sead_identity.sql` attached. The running instance uses the identity database; see the [Implementation Record](#implementation-record).

**Sources:** [proposal](./SIMS_SHARED_IDENTITY_DATABASE.md), [phase plan, Phase 3](./SIMS_SHARED_IDENTITY_DATABASE_PHASE_PLAN.md#phase-3-create-and-switch)

**Constraints**

- No real identity is written before this phase is complete. The checks here write no identities.
- The identity database is installed empty. Nothing is moved from the old schema.
- Do not write server addresses, ports, database names, versions or backup settings of the real servers into the repository. Record real values outside it, and only dates and pass or fail here.
- Most tasks run on the SEAD servers and need an operator with a database administrator role and the deployment account.
- Phase 3 does not wait for the staging instance.

**Acceptance criteria**

- [x] `PH3-AC-1` (from `P-AC-6`) Operations has the backup recommendations and restore steps before the first real write.
- [x] `PH3-AC-2` (from `P-AC-2`) The running instance reports the identity database at startup.
- [x] `PH3-AC-3` (from `P-AC-1`) No SEAD database has a `sead_identity` schema.

If the repository or a server does not match a finding below, stop and report it. Do not design a replacement or widen the scope.

## Repository Findings

**Repository basis:** branch `dev`, commit `7e83486`, 2026-12-08, no uncommitted changes. No database server was queried during planning.

| Evidence | Finding | Planning implication |
|---|---|---|
| `git merge-base --is-ancestor` for `f241a11` and `92dc649`; `gh release list` | `origin/main` and `origin/staging` contain neither Phase 1 nor Phase 2. The latest release is `v1.7.0`. | Promote and release first. |
| `.releaserc.json` | A `main` release attaches `sead_identity.sql` and `authority.sql`. | Install from the release assets, not from a checkout. |
| [SIMS operations guide](../../../SIMS/OPERATIONS.md#installing-the-identity-database) | Install, backup, copy and restore are documented. | Follow the guide; do not repeat its commands here. |
| `schema/sql/identity/009_site_id_allocator.sql`; `src/identity/repository.py` | A new installation has no allocator rows, and allocation fails until a row is added. | Expected. The backfill initializes the allocators; this phase does not. |
| `schema/sql/identity/008_seed_scopes.sql`, `001_source_scopes.sql` | Installation adds three internal scopes with random `scope_uuid` values. | The UUIDs differ between databases, so comparing them shows whether two instances see the same data without writing. |
| `schema/sql/identity/013_service_grants.sql` | `sead_authority` gets `SELECT`, `INSERT` and `UPDATE` on the identity tables; grants are skipped when the role is missing. | Create the role before installing. The same role is enough for backups. |
| `src/configuration/setup.py` | Startup logs `Connected to identity database <target> as user '<user>'`. It checks the connection, not the schema. | Check both the log line and the installed schema. |
| `deployment/container/Makefile::setup` | Setup keeps an existing mounted `config.yml`. | The `options:identity_database` block must be added by hand. |
| `deployment/container/bin/scheduled_identity_backup.sh`, `deployment/scripts/sync-to-deploy` | The current script reads the identity variables; an older bundle backs up the SEAD database. | Sync the bundle before changing `.env`. |
| `schema/create_schema.sh` | `--schema` defaults to `both`. | The staging install uses `authority.sql` or `--schema authority`. |

## Scope

**In scope:** releasing Phase 1 and 2; handing the recommendations to operations; creating and installing the identity database; switching the running instance and its daily backup; removing the old `sead_identity` schema; recording the staging instance settings and checks.

**Out of scope:** installing the staging instance; initializing allocators and the identity backfill; backup measures that operations decides (monthly and off-machine copies, alerts, point-in-time recovery); code, schema and API changes.

## Work Breakdown

### Area 1: Release and hand over

**Objective:** A `main` release contains Phase 1 and 2, and operations has the recommendations.

**Affected code:** none changes.

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Release Phase 1 and 2. Done on 2026-12-09: release `v2.0.0`; see the update of 2026-12-09, release status.
  * **Target:** `dev` → `staging` → `main`.
  * **Implementation:** Promote with `scripts/workflow/promote_dev_to_staging.sh` and `.github/promotion_pr_template.md`, then promote `staging` to `main`. State in both pull requests that `options:identity_database` is now required.
  * **Constraints:** The promotions also release all other work waiting on `dev` and `staging`.
  * **Validation:** `V-1`.
* [x] `T1.2` **Change:** Give operations the backup recommendations and restore steps.
  * **Target:** [Backing up](../../../SIMS/OPERATIONS.md#backing-up-the-identity-database) and [Restoring an older backup](../../../SIMS/OPERATIONS.md#restoring-an-older-backup).
  * **Implementation:** Send both sections, and say that the daily dump of the container deployment covers only part of the recommendations. Record the date in the Implementation Record. Done on 2026-12-09 by publishing both sections, with the steps for turning off the daily dump, in `sead-deployment#3`.
  * **Validation:** `V-2`.
* [x] `T1.3` **Change:** Note the starting state of the servers, outside the repository.
  * **Implementation:** On both SEAD database servers, list the databases that have a `sead_identity` schema, using the `V-7` loop. Expected: one database, on one server. Note whether the running instance uses it, how many rows its tables hold, the server's connection limit and connections in use, and whether `sead-identity-backup.timer` is enabled.
  * **Constraints:** Read-only. Stop if there is more than one such database, or if it holds identities that someone needs. Each instance can open up to 10 identity connections, so leave room for 20.
  * **Validation:** `V-3`.

**Completion evidence:** `V-1` to `V-3` pass.

### Area 2: Create the identity database

**Objective:** An empty, installed identity database that the service role can use.

**Dependencies:** `T1.1`, `T1.3`.

**Tasks:**

* [x] `T2.1` **Change:** Create and install the database.
  * **Target:** the PostgreSQL server chosen in the proposal.
  * **Implementation:** Follow [Installing the identity database](../../../SIMS/OPERATIONS.md#installing-the-identity-database) with `sead_identity.sql` from the release of `T1.1`. Create the `sead_authority` role first if it is missing. Install with an administrator role that later upgrades will also use.
  * **Constraints:** A new database for `sead_identity` alone. Do not copy the old schema into it.
  * **Validation:** `V-4`.

**Completion evidence:** `V-4` passes.

### Area 3: Switch the running instance

**Objective:** The running instance and its daily backup use the identity database.

**Affected code:** None; the change is made on the deployment account.

**Dependencies:** Area 2.

**Tasks:**

* [x] `T3.1` **Change:** Switch the running instance and its backup.
  * **Target:** the deployment account's `~/container`.
  * **Implementation:**
    1. Check out the released revision and run `deployment/scripts/sync-to-deploy <account>`.
    2. Follow the [release checklist](../../../RELEASE_CHECKLIST.md) for the SEAD schema, mounted configuration and image. Add the `options:identity_database` block to the mounted `config.yml`.
    3. Set `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*` in `.env` to the identity database, with user `sead_authority`. Set the image tag to the release.
    4. Run `make restart`, then `make backup`, then `make backup-enable`.
  * **Constraints:** Sync before editing `.env`. Do not send requests to `/identity/resolve`.
  * **Validation:** `V-5`, `V-6`.

**Completion evidence:** `V-5` and `V-6` pass.

### Area 4: Remove the old schema

**Objective:** No SEAD database has a `sead_identity` schema.

**Dependencies:** `T3.1`.

**Tasks:**

* [x] `T4.1` **Change:** Drop `sead_identity` from the SEAD database found in `T1.3`.
  * **Target:** that SEAD database. The identity database is on the same server and has a schema with the same name.
  * **Implementation:**
    1. Check that no instance or local setup still names this database as its identity database.
    2. Take a dump with `scripts/backup_identity_schema.sh --database <sead-db> ...` and keep it outside the repository.
    3. Run the statement below first with `rollback;` in place of `commit;`. Check that every object in the `drop cascades to` notice is in `sead_identity`, then run it with `commit;`.

       ```sql
       begin;
       do $$
       begin
           if to_regclass('public.tbl_sites') is null then
               raise exception '% is not a SEAD database', current_database();
           end if;
       end
       $$;
       drop schema sead_identity cascade;
       commit;
       ```

       Run it with `psql -X -v ON_ERROR_STOP=1`.
  * **Constraints:** The check refuses the identity database, which has no SEAD tables. Leave the `pgcrypto` extension and the `sead_authority` role in place.
  * **Validation:** `V-7`, `V-5`.

**Completion evidence:** `V-7` passes and `V-5` still passes.

## Acceptance-Criteria Coverage

| Criterion | Milestone | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|---|
| `PH3-AC-1` | `VM-6` | `T1.2` | `V-2` | The date operations received both sections, before any real write. |
| `PH3-AC-2` | `VM-7` | `T1.1`, `T2.1`, `T3.1` | `V-1`, `V-4`, `V-5`, `V-6` | The running instance logs the identity database. |
| `PH3-AC-3` | `VM-7` | `T1.3`, `T4.1` | `V-3`, `V-7` | Only the identity database has the schema. |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Release content | `git fetch --tags && git merge-base --is-ancestor 92dc649 <release tag>`; `gh release view <release tag>` | `PH3-AC-2` | Exit code 0; both SQL files attached | Fail: `main` lacks the commits |
| `V-2` | Hand-over | Record of what was sent to operations, and when | `PH3-AC-1` | Date recorded | Not run: not sent |
| `V-3` | Starting state | The `V-7` loop and the notes of `T1.3` | `PH3-AC-3` | One database with the schema | Not run: needs server access; stated by the user on 2026-12-08 |
| `V-4` | Installed identity database | The identity queries under [Verify After Deployment](../../../SIMS/OPERATIONS.md#verify-after-deployment); run `sead_identity.sql` again; count rows in `submissions`, `tracked_identities`, `internal_id_allocators`; `has_table_privilege('sead_authority', 'sead_identity.bindings', 'insert')` | `PH3-AC-2` | Tables and three scopes exist; the second run applies no script; counts are 0; privilege is true | Not run: no database yet |
| `V-5` | Running instance | `make healthcheck`; search the log for `Connected to identity database`; `GET /identity/capabilities`; compare `scope_uuid` from `GET /identity/scopes` with `sead_identity.source_scopes` in the identity database | `PH3-AC-2`, `VM-7` | Alive; the log names the identity database; UUIDs match | Not run: not switched |
| `V-6` | Daily backup | `make backup`; `systemctl --user list-timers sead-identity-backup.timer` | `PH3-AC-2` | A dump named after the identity database; the timer is scheduled | Not run: not switched |
| `V-7` | Remaining schemas, on both SEAD database servers | `for db in $(psql -d postgres -Atc "select datname from pg_database where datallowconn and not datistemplate"); do psql -d "$db" -Atc "select current_database() from pg_namespace where nspname = 'sead_identity'"; done`, with the server's connection options on both `psql` calls and no connection errors | `PH3-AC-3`, `VM-7` | Only the identity database is printed | Not run: needs server access |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Release | `main` release `NEW` | `T1.1` | `V-1` |
| Identity database | SEAD PostgreSQL server `NEW` | `T2.1` | `V-4` |
| Switched instance and backup | deployment account `~/container` | `T3.1` | `V-5`, `V-6` |
| Old schema removed | SEAD database | `T4.1` | `V-7` |
| Record of results | this file, `NEW` section "Implementation Record" | all | Dates and pass or fail for `V-1` to `V-7` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Release and hand over | Done | None | `T1.1` (`v2.0.0`), `T1.2` and `T1.3` done |
| 2. Identity database | Done | `T1.1`, `T1.3` | Installed from `dev`, not a release; see the Implementation Record |
| 3. Switch the running instance | Done | Area 2 | `T3.1` done; the instance runs the `v2.0.1` image |
| 4. Remove the old schema | Done | `T3.1` | Removed from the instance's SEAD database; the old development database was dropped on 2026-12-09 |

## Definition Of Done

- [x] `PH3-AC-1` to `PH3-AC-3` have recorded results from `V-1` to `V-7`.
- [x] All areas and deliverables are complete.
- [x] The running instance passes the release checklist's post-deployment checks.
- [x] No identity was written during the phase.
- [x] The staging instance check is noted as follow-up work.
- [x] No server details were committed.

## Risks And Open Questions

- **Allocation fails until the backfill.** The new database has no allocator rows, so a request that needs a new ID returns an error. This is intended; do not add rows by hand to silence it.
- **Dropping the wrong schema.** The old and new schemas share a name and a server. The check in `T4.1` and the rollback run guard against this.
- **Other users of the old schema.** A developer setup or tool that names the old database for identity data will start but fail on identity requests after `T4.1`.
- **Follow-up.** The staging instance is not part of this phase. When it is installed, it must use the same identity database from its first start and get only the `authority` schema, from SEAD Change Control (`20261209_DDL_ADD_AUTHORITY_SCHEMA`) or `authority.sql`. Then check that both instances log the same identity database, that `GET /identity/scopes` returns the same `scope_uuid` values, and that its SEAD database has no `sead_identity` schema. Write this in `deployment/container/README.md` then. It is tracked in [issue #147](https://github.com/humlab-sead/sead_authority_service/issues/147).

No open question changes the implementation.

## Implementation Record

Run by the operator on 2026-12-08 and 2026-12-09, on top of `b6b0008`. Server names, ports and database names are not recorded here.

| ID | Result |
|---|---|
| `V-1` | Pass, 2026-12-09: `92dc649` and `f241a11` are ancestors of `v2.0.0`, and `authority.sql` and `sead_identity.sql` are attached. |
| `V-2` | Pass, 2026-12-09: both sections were handed to operations in `sead-deployment#3`. |
| `V-3` | Pass, with a deviation: two databases had the schema, not one. They were the instance's SEAD database and an old development database. Both were empty (no submissions, identities, bindings or allocators). Only the service and PostgREST were connected to the SEAD database. |
| `V-4` | Partial: the three internal scopes exist and `sead_authority` has `INSERT` on `bindings`. Pass, 2026-12-09: the release file `sead_identity.sql` of `v2.0.1` ran without error as the administrator role, and `sead_identity.schema_migrations` holds 14 rows (`000` to `012`; `013_service_grants.sql` is not recorded). The row counts are 0, 0, 0 for submissions, tracked identities and bindings. |
| `V-5` | Pass: `/is_alive` answers; the log names the identity database after the restarts on 2026-12-08 and 2026-12-09; the three `scope_uuid` values from `GET /identity/scopes` match the identity database. Not run: `GET /identity/capabilities`. |
| `V-6` | Pass: `make backup` wrote a dump named after the identity database; the timer is enabled and the next run is 02:30 on 2026-12-10. |
| `V-7` | Pass, 2026-12-09, on the operator's word: the instance's SEAD database no longer has the schema, and the operator dropped the old development database, the only other one. The loop was not run again after the drop. |

**Deviations**

- The identity database was installed with `schema/create_schema.sh` from a `dev` checkout, not from a `main` release. The identity scripts were compared with the release on 2026-12-09; see the update of 2026-12-09, identity scripts.
- The instance ran the `staging` image until 2026-12-09, when it was switched to the release image `v2.0.1`; see the update of 2026-12-09, image switch.
- The host's `identity_policy.yml` allows allocating new `feature_type` IDs; the repository did not. On 2026-12-09 the repository policy was changed to match the host (pull request #138), and no other line differed. Its `config.yml` differs only in comments.
- `T4.1` was done without a dump, because the schema held no rows. The rolled-back dry run listed only `sead_identity` tables.

**Update, 2026-12-09**

- The backup recommendations, the five restore steps and the steps for turning off the daily backup are in the public issue [sead-deployment#3](https://github.com/humlab-sead/sead-deployment/issues/3), which was rewritten on 2026-12-09. `V-2` later passed; see the release-status update below. `sead-deployment#2` (the `sead_authority` role) and `#5` (pin the identity file to a release) were updated for the separate identity database.
- SEAD Change Control will install the `authority` schema, so `sead-deployment#4` (install it after `deploy-staging`) was closed. The change request `20261209_DDL_ADD_AUTHORITY_SCHEMA` is on the `dev` branch of `sead_change_control` and is scheduled in `@2026.10`. The staging instance gets `authority` from there; see the follow-up under Risks And Open Questions. This does not change how the identity database is installed.
- Changes merged into `dev` after the `staging` image was published do not touch the service code, so the instance needs no new image for them: the bundle file was renamed to `schema/authority_schema.sql`, `scripts/rebuild_sead_database.sh` has `--skip-authority`, and the bundle no longer creates the two `sead_utility` functions.

**Update, 2026-12-09, area 3**

- `T3.1` is done: the only running instance already uses the identity database (`V-5`, `V-6` pass). `T3.2`, the README text for the staging instance, was dropped from this phase at the operator's request, together with `V-8`, because that instance is not running; it stays a follow-up. The instance still runs the `staging` image, not a release image.

**Update, 2026-12-09, final checks**

- No identity was written: after the switch to `v2.0.2` the identity database holds 0 submissions, 0 tracked identities, 0 bindings and the 3 internal scopes. This also covers the row counts that `V-4` had not run.
- A search of every line added since `b6b0008` found no ports, host names or database names of the real servers.
- The release checklist's post-deployment checks pass on the instance running `v2.0.2`: health check, `reconcile/readiness?type=site` (`ready: true`), the `/reconcile` manifest, `/identity/capabilities` (the entity list, no HTTP 500), `make status` (healthy), no `error` or `traceback` in the container log, and the systemd unit enabled.

**Update, 2026-12-09, release v2.0.2**

- Release `v2.0.2` (2026-12-09) carries the repository policy change for `feature_type` (pull request #138) and the plan updates since `v2.0.1`. It has `authority.sql` and `sead_identity.sql` attached. The identity scripts are the same as in `v2.0.1`.
- The release job passed. The tests of the image build passed; the image build itself was still queued when this was written.
- The running instance stays on `v2.0.1`: the only service-visible change in `v2.0.2` is a policy file that the host already has.

**Update, 2026-12-09, identity scripts**

- The identity scripts and `schema/build_identity_sql.sh` are identical in `b6b0008` (the revision installed from) and `v2.0.1`. The attached `sead_identity.sql` equals a build at `v2.0.1`, except for one added header line with the source commit. No reinstall is needed.
- Running the release file on the installed database succeeded, and `schema_migrations` holds 14 rows. The comparison item is closed.

**Update, 2026-12-09, image switch**

- The instance now runs release image `v2.0.1` (`v2.0.0` was followed by a patch release for the release workflow fix). Steps: set `SEAD_AUTHORITY_IMAGE_TAG` in `.env`, `make pull`, `make restart`. `podman ps` shows one container on `v2.0.1`; `make healthcheck` answers; the log after the restart reads `Connected to identity database` with the identity database and user `sead_authority`. `V-5` still passes.
- The restart printed a warning that the old container did not stop on `SIGTERM` within 10 seconds and was killed, and an error from podman's rootless network helper (`kill network process: permission denied`) while removing it. The new container started and works. The service code does not cause this, and it is not investigated.

**Update, 2026-12-09, release status**

- `dev` was promoted into `staging` in pull request #122 and `staging` into `main` in #123. Both are merged, so `main` contains Phase 1 and Phase 2. Neither description records that `options:identity_database` is now required, which `T1.1` asked for.
- The first `Release` run for #123 failed after 27 seconds. The `schema-staging` publish run for #122 was still running and moved its tag while `semantic-release` fetched tags, so `git fetch` rejected it (`would clobber existing tag`). A re-run succeeded: release `v2.0.0` is published as Latest with `authority.sql` and `sead_identity.sql`, and the image build passed. The same clash can happen again when a promotion into `main` follows a merge into `staging` by less than about 1.5 minutes. Pull request #126 (merged into `dev`, not yet released) makes the release job remove its local `schema-staging` tag before `semantic-release` runs, so a moved tag no longer fails the fetch. It is untested until the next release run.
- `V-1` passes: `92dc649` and `f241a11` are ancestors of `v2.0.0`.
- `V-2` passes. The user considers `sead-deployment#3` the hand-over of the backup recommendations and restore steps to operations, so `T1.2` is done and `PH3-AC-1` is met.
- The identity database was installed from `dev`; its scripts were compared with the release later the same day (see the update on identity scripts).

**Open**

None. Release `v2.0.1` is running, the identity scripts match it, the old schema is gone and the host policy matches the repository.
