# Phase Plan: Store `sead_identity` In Its Own Database

## Summary

This plan sequences the [shared identity database proposal](./SIMS_SHARED_IDENTITY_DATABASE.md) into three phases: let the service use a separate identity database, move the operating tools and documentation to it, then create it and switch the real instances.

The first two phases change the repository and can be validated on disposable databases. The third is carried out on the SEAD servers and must be complete before the first real identity write.

The plan treats the proposal's items marked "to confirm at approval" as approved: a separate database, upgrades only from `main` releases, and a required `options:identity_database` with no fallback.

## Problem

`sead_identity` holds data that cannot be regenerated, but it is stored in SEAD databases that are rebuilt, and staging and production each have their own copy.

## Scope

In scope: the service's database connections and configuration, the identity install, backup and restore tools, operations documentation, and the creation of and switch to the identity database.

Out of scope:

- the change to the SIMS rule for approved IDs, defined in the [reconciliation contract](../RECONCILIATION_IDENTITY_CONTRACT/RECONCILIATION_IDENTITY_CONTRACT.md)
- the [identity backfill](https://github.com/humlab-sead/sead_shape_shifter/blob/dev/docs/proposals/CUTOVER_AND_DEPLOYMENT/BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) and the coverage check
- running and checking the backups, which operations does; the proposal only recommends how

## Current Position

- The service has one connection pool, from `options:database`. Reconciliation and identity code both use it, and a nested call reuses the active connection.
- A missing database configuration logs a warning; it does not stop startup.
- The identity backup, restore, schema and rebuild scripts take their connection defaults from the same `SEAD_AUTHORITY_OPTIONS_DATABASE_*` variables as the service.
- The container deployment already has a daily identity backup: a timer runs at 02:30, writes to the deployment user's home directory and deletes dumps after 30 days.
- No existing identity data has to be moved.
- One Authority Service instance is running. It is not in production use yet.
- The test instance is not running. It will be installed fresh and serves as the staging instance.
- Only one SEAD database server has a `sead_identity` schema.

## Phase Plan

### Phase 1: Separate Identity Connection

**Goal**

The service reads and writes identity data in the database named by `options:identity_database`.

**Focus**

- a second connection pool, with the active connection tracked per pool
- required configuration, startup failure and the startup log line
- configuration for deployment, local development and the disposable test database
- other code that opens identity connections, such as scope seeding

**Depends On**

- approval of the proposal

**Outputs**

- a service that can run with SEAD and identity data in two databases

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-4`) The service does not start when `options:identity_database` is missing or unreachable, and never uses `options:database` instead.
- `PH1-AC-2` (from `P-AC-2`) A binding created through one instance is returned by a second instance that uses another SEAD database and the same identity database.
- `PH1-AC-3` (from `P-AC-3`) Concurrent allocations from two such instances never return the same ID for an entity type.
- `PH1-AC-4` (from `P-AC-1`) Identity requests write only the identity database, reconciliation reads only the SEAD database, and bindings survive a rebuild of the SEAD database.

**Validation Milestones**

- `VM-1` Startup checks for missing and unreachable configuration pass (`PH1-AC-1`).
- `VM-2` Two instances on disposable databases pass the shared-binding, concurrency and rebuild checks (`PH1-AC-2` to `PH1-AC-4`).
- `VM-3` The existing tests pass with both settings pointing at one database.

**Task-Plan Handoff**

- Keep the identity HTTP API, the tables and the `sead_identity` schema name unchanged. SIMS does not read SEAD tables.
- No transaction spans both databases.
- This is a breaking configuration change: each deployment must set the new option before it runs this version. Release notes must say so.

**Readiness**

Ready for a task plan.

### Phase 2: Operating Tools And Documentation

**Goal**

Install, upgrade, backup, restore and copy work against the identity database, and a SEAD rebuild no longer involves it.

**Focus**

- connection settings of the identity schema, backup, restore and scheduled backup scripts
- installing and restoring into an empty database, including the extension and role it needs
- removing identity backup and restore from the SEAD rebuild procedure
- operations documentation: install, upgrade from `main` releases, backup, copy, restore steps and raising the allocators, and the backup recommendations

**Depends On**

- Phase 1 configuration names

**Outputs**

- tools and procedures that Phase 3 can run

**Acceptance Criteria**

- `PH2-AC-1` (from `P-AC-5`) Operations documentation covers install, upgrade, backup, restore and copy, including the proposal's five restore steps and backup recommendations.
- `PH2-AC-2` (from `P-AC-1`) The SEAD rebuild procedure neither backs up nor restores identity data, and does not change the identity database.
- `PH2-AC-3` (from `P-AC-6`) The backup and restore tools back up the identity database and restore it into an empty one, with the same data and access rights.

**Validation Milestones**

- `VM-4` A restore drill on disposable databases follows the documented steps; a source processed after the backup returns its earlier identity or is on the list of affected submissions (`PH2-AC-1`, `PH2-AC-3`).
- `VM-5` A SEAD rebuild leaves the identity database unchanged (`PH2-AC-2`).

**Task-Plan Handoff**

- Use the existing backup and restore scripts and timer; extend them rather than replace them.
- Experiments and tests use a copy of the identity database.
- Do not write server addresses, ports, versions or backup settings of the real servers into the repository.

**Readiness**

Ready for a task plan.

### Phase 3: Create And Switch

**Goal**

The running instance uses the identity database before any real identity is written, and the staging instance joins it when it is installed.

**Focus**

- create the database on the existing SEAD server and install it from a `main` release
- give operations the backup recommendations and restore steps
- point the existing daily backup at the identity database
- point the running instance at the database
- remove the one existing `sead_identity` schema; the other SEAD databases have none
- record what the fresh install of the staging instance must do: use the same identity database from its first start, and install only `authority` in its SEAD database

**Depends On**

- Phase 1 released to the running instance
- Phase 2 tools and documentation

**Outputs**

- the identity database the backfill writes to
- the settings and checks for installing the staging instance

**Acceptance Criteria**

- `PH3-AC-1` (from `P-AC-6`) Operations has the backup recommendations and restore steps before the first real write.
- `PH3-AC-2` (from `P-AC-2`) The running instance reports the identity database at startup, and the settings and checks for the staging instance are recorded.
- `PH3-AC-3` (from `P-AC-1`) No SEAD database has a `sead_identity` schema.

**Validation Milestones**

- `VM-6` A record of what was handed to operations, and when (`PH3-AC-1`).
- `VM-7` A recorded check of the running instance and the SEAD databases, without writing test identities (`PH3-AC-2`, `PH3-AC-3`).

**Task-Plan Handoff**

- The database is installed empty.
- Phase 3 does not wait for the staging instance. When that instance is installed, record that both instances report the same identity database and see the same data, and that its SEAD database has no `sead_identity` schema.
- The staging instance does real work, so it uses this database although it runs on the test deployment. Other instances used for tests or experiments connect to a copy.
- `schema/create_schema.sh` installs both schemas unless `--schema authority` is given.

**Readiness**

Ready for a task plan.

## Cross-Phase Rules

- No real identity is written before Phase 3 is complete.
- Tests and experiments never connect to the real identity database.
- Documentation describes the separate database as current only once the code in the same change supports it.

## Validation Strategy

Phases 1 and 2 are validated on disposable databases. Phase 3 is validated by recorded checks on the real servers that do not create identities, with the two-instance check made when the staging instance is installed; the shared-binding and concurrency criteria are proven in Phase 1.

## Final Recommendation

Start task planning with Phase 1.
