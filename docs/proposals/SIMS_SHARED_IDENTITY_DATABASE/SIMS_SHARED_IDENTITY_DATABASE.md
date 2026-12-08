# Store `sead_identity` In Its Own Database

## Status

- Proposed change — draft for review
- Scope: where `sead_identity` is stored, and how Authority Service instances and operators use it
- Goal: one identity store that staging and production share and that no SEAD rebuild touches

## Summary

Move `sead_identity` out of the SEAD database into its own PostgreSQL database, called the identity database here. It is never rebuilt. Staging and production Authority Service instances both connect to it. `authority` stays in the SEAD database that each instance searches, so the service gets a second connection pool.

Do this before the [identity backfill](https://github.com/humlab-sead/sead_shape_shifter/blob/dev/docs/proposals/CUTOVER_AND_DEPLOYMENT/BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) and before the first real delivery.

## Problem

- `sead_identity` holds issued IDs and bindings that cannot be regenerated, but it is stored in a database that is dropped and rebuilt from change control. Each rebuild needs a backup and a restore, and identities issued after the backup are lost.
- Staging and production each have their own copy. Work done on staging does not reach production, and the two ID allocators can issue the same ID for different things.
- Users prepare a delivery on staging and release that same change request to production (decided 2026-12-07). Its IDs must therefore come from the store that production uses, and users must not have to repeat identity work at release.

## Scope

- the identity database and which instances use it
- how the service connects to it
- installing, upgrading, backing up and copying it
- the rule for experiments and tests
- changes needed in related proposals

## Non-Goals

- what belongs in `sead_change_control`, including how `authority` is installed after a SEAD build
- changing the identity tables, allocation rules or HTTP API
- running more than one identity database for real work, or synchronizing identity databases
- deciding the cutover order

## Current Behavior

- The service has one connection pool, configured by `options:database`. Reconciliation and identity code both use it through [`get_connection()`](../../../src/configuration/setup.py). A nested call reuses the active connection.
- [`create_schema.sh`](../../../schema/create_schema.sh) installs `authority` and `sead_identity` into the same database. Releases publish `authority.sql` and `sead_identity.sql` as separate files, and `sead_identity.sql` applies only missing scripts.
- The identity SQL creates the `pgcrypto` extension and grants access to the `sead_authority` role. No foreign key to SEAD tables and no query on them was found in `schema/sql/identity/` or `src/identity/`.
- [Operations](../../SIMS/OPERATIONS.md) describes backup and restore of the schema around a rebuild.
- Shape Shifter reaches SIMS through one setting, `SHAPE_SHIFTER_SIMS_SERVICE_URL`.

## Proposed Design

### One identity database

The identity database holds only the `sead_identity` schema. The schema name is unchanged, so the identity queries do not change. It runs on the existing PostgreSQL server: the host named by `SEAD_HOST` in `.env`, port 9023.

Every instance used for real work connects to it. Each instance keeps its own SEAD database for `authority` and reconciliation. Shape Shifter keeps calling the instance it is paired with.

### Service configuration

Add `options:identity_database`, with the same fields as `options:database`. Identity code uses a pool for that database, and everything else keeps the existing one.

- Active connections are tracked per pool, so a nested call cannot receive a connection to the wrong database.
- `options:identity_database` is required, and the service does not start without it. It never falls back to `options:database`, because an instance with an old `sead_identity` schema in its SEAD database would then issue identities on its own. Local development and the disposable test database set both to the same database.
- The service does not start when the identity database cannot be reached.
- No transaction spans both databases.
- The service logs which identity database it connected to at startup.

### Install, upgrade and backup

- `sead_identity.sql` is run against the identity database. It is no longer part of rebuilding a SEAD database.
- The identity database is upgraded only with the file from a `main` release. A new identity script must leave the previously released service working, because instances are not restarted at the same moment.
- A new identity script is tested on a copy. A staging build that needs it cannot do real work until it is released.
- The minimum backup below must be in place before the first real write. This includes the backfill and any preparation on staging, because both create identities that cannot be regenerated.

### Backup requirements

For SEAD deployment and operations. The server on port 9023 had WAL archiving off (`archive_mode=off`, PostgreSQL 18.6) on 2026-12-08, so it offers no point-in-time recovery through archiving. Other backups of the server were not checked.

**Minimum, required.** Works on the server as it is.

- A dump of the identity database at least once a day.
- A dump before a generated change request is added to `sead_change_control`, before the backfill and before an identity upgrade. Every ID that reaches a shared SEAD database is then in a backup.
- Dumps are stored on another machine than the database server.
- Daily dumps are kept for 30 days, and one a month for a year.
- A restore is tested before the first real write, and then once a year.
- A failed or missing dump is noticed by a named person.

Accepted loss: up to one day of identity work that is not yet in a change request. That work is redone, with new IDs.

**Recommended, point-in-time recovery.**

- Continuous WAL archiving to another machine, with `archive_timeout` of 5 minutes, and a weekly base backup, for example with pgBackRest.
- Base backups and WAL kept for 30 days.
- The daily dumps stay, because copies for experiments are made from them.

This limits the loss to about 5 minutes. Turning archiving on needs a server restart. Recovery works on the whole server, so the identity database is restored by recovering to a separate instance and copying that database back.

### Restoring an older backup

A restore loses everything written after the backup: identities and their UUIDs, source identities, bindings, contract registrations and replay records. A source processed in that period would get a new identity if submitted again.

1. Stop every writer: all service instances and any command that writes the identity database.
2. Restore the backup.
3. Recover the missing records, or list the affected submissions and generated change requests and decide what happens to each. A listed change request is not released before that decision.
4. Raise each allocator above every ID already issued, including IDs found only in SEAD or in generated change requests. This only prevents an ID from being issued twice; it recovers nothing.
5. Start the writers.

### Experiments and tests

Experiments, tests and trial imports use a copy of the identity database, made with the existing backup and restore scripts. An unused ID only leaves a gap, but a wrong binding stays until someone invalidates it. A change request generated against a copy must not be released, because its IDs can collide with real ones.

### Existing `sead_identity` schemas

No current schema holds identities that must be kept, so the identity database is installed empty. Remove the existing schemas from the SEAD databases, so that no instance can keep writing to them. Existing SEAD rows still get their identities from the backfill.

### Changes in related documents

- The [backfill](https://github.com/humlab-sead/sead_shape_shifter/blob/dev/docs/proposals/CUTOVER_AND_DEPLOYMENT/BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) assumes one shared database. It writes only SIMS, so it can read SEAD on one connection, holding the table locks, and write all identities in one transaction on another. The all-or-nothing rule still holds.
- The coverage check in [identity lifecycle after cutover](https://github.com/humlab-sead/sead_shape_shifter/blob/dev/docs/proposals/CUTOVER_AND_DEPLOYMENT/IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) needs both connections.
- SIMS no longer requires a `materialized` identity for an approved ID, as defined in the [reconciliation contract](../RECONCILIATION_IDENTITY_CONTRACT/RECONCILIATION_IDENTITY_CONTRACT.md). One state could not say whether a row is in staging or in production.
- [Existing `site` adoption](../SIMS_EXISTING_SITE_ADOPTION.md) asks whether the two share a database. Under this proposal they do not.

## Alternatives Considered

- **Keep the schema and copy it into each new database:** needs no code change, but identities issued between the copy and the switch are lost, and staging and production still diverge.
- **Separate ID issuers for staging and production:** a change request prepared on staging could not be released unchanged.
- **One Authority Service instance serves identity for both:** avoids a second client of the identity database, but still needs the second pool, and staging work would then depend on the production instance.
- **A git repository as the identity store:** issuing an ID and committing it cannot succeed or fail as one step, and two sets of allocators cannot be merged.
- **Foreign data wrapper from each SEAD database:** keeps one connection pool, but every rebuild must recreate the connection and its credentials.

## Risks And Tradeoffs

- The identity database is production data even while its SEAD rows are only on staging. A mistake made from staging affects production.
- Pointing a test instance at the shared database writes real identities. Only the configuration prevents this.
- Instances can run different versions and different `identity_policy.yml` files against the same data.
- Checks that compare SIMS with SEAD can no longer be one SQL query.
- One more database must be backed up and monitored, and both staging and production depend on it.
- `scripts/backup_identity_schema.sh` can take the dumps, but nothing schedules it or copies the dumps to another machine. The dump before a change request is added is a manual step; if it is skipped, IDs can reach SEAD without being in a backup.

## Testing And Validation

Using two disposable databases:

- identity requests write only the identity database, and reconciliation reads only the SEAD database
- an identity request still succeeds after the SEAD database is rebuilt, with earlier bindings intact
- two instances with different SEAD databases see the same bindings and never receive the same new ID
- the service does not start when `options:identity_database` is missing or unreachable
- with both settings pointing at one database, the existing tests pass
- in a restore drill, a source processed after the backup is resubmitted only after step 3, and then either returns its earlier identity or is on the list of affected submissions

## Acceptance Criteria

- `P-AC-1` Rebuilding a SEAD database changes nothing in the identity database and needs no identity backup or restore.
- `P-AC-2` A binding created through the staging instance is returned by the production instance.
- `P-AC-3` Concurrent allocations from two instances never return the same ID for an entity type.
- `P-AC-4` The service does not start when `options:identity_database` is missing or unreachable.
- `P-AC-5` Operations documentation states how to install, upgrade, back up, restore and copy the identity database, including the restore steps above.
- `P-AC-6` The minimum backup is running, and a restore has succeeded, before the first real write.

## Planning Handoff

**Confirmed decisions**

- IDs issued during staging work reach production, so there is one real SIMS.
- The identity database runs on the existing PostgreSQL server (`SEAD_HOST`, port 9023).
- No existing identity data is moved into it.
- The current server is used. Point-in-time recovery is recommended, not required.
- SIMS does not require or track that an identity's row has been deployed to SEAD.

**Proposed here, to confirm at approval**

- A separate database rather than copying the schema, and upgrades only from `main` releases.
- A required `options:identity_database`, with no fallback.

**Preserve**

- SIMS does not read SEAD tables at runtime.
- The identity HTTP API and the `sead_identity` schema name.

**Open questions by phase**

- The question below does not block implementation. It must be answered before the first real write.

## Open Questions

- **Backup owner:** Who runs and checks the backups of the identity database?

## Final Recommendation

Give `sead_identity` its own database, shared by staging and production and never rebuilt, and add a second connection pool to the service. Do it before the backfill.
