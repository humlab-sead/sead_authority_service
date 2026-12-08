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

- The service has one connection pool, configured by `options:database`. Reconciliation and identity code both use it through [`get_connection()`](../../src/configuration/setup.py). A nested call reuses the active connection.
- [`create_schema.sh`](../../schema/create_schema.sh) installs `authority` and `sead_identity` into the same database. Releases publish `authority.sql` and `sead_identity.sql` as separate files, and `sead_identity.sql` applies only missing scripts.
- The identity SQL creates the `pgcrypto` extension and grants access to the `sead_authority` role. No foreign key to SEAD tables and no query on them was found in `schema/sql/identity/` or `src/identity/`.
- [Operations](../SIMS/OPERATIONS.md) describes backup and restore of the schema around a rebuild.
- Shape Shifter reaches SIMS through one setting, `SHAPE_SHIFTER_SIMS_SERVICE_URL`.

## Proposed Design

### One identity database

The identity database holds only the `sead_identity` schema. The schema name is unchanged, so the identity queries do not change.

Every instance used for real work connects to it. Each instance keeps its own SEAD database for `authority` and reconciliation. Shape Shifter keeps calling the instance it is paired with.

### Service configuration

Add `options:identity_database`, with the same fields as `options:database`. Identity code uses a pool for that database, and everything else keeps the existing one.

- Active connections are tracked per pool, so a nested call cannot receive a connection to the wrong database.
- When `options:identity_database` is not set, identity code uses `options:database`. Local development and the disposable test database then work as today.
- No transaction spans both databases.
- The service logs which identity database it connected to at startup.

### Install, upgrade and backup

- `sead_identity.sql` is run against the identity database. It is no longer part of rebuilding a SEAD database.
- The identity database is upgraded only with the file from a `main` release. A new identity script must leave the previously released service working, because instances are not restarted at the same moment.
- A new identity script is tested on a copy. A staging build that needs it cannot do real work until it is released.
- The identity database is backed up on its own schedule from the first real delivery.
- Restoring an older backup also moves the allocators back. Before the service starts again, each allocator must be raised above every ID already issued, including IDs found only in SEAD or in generated change requests.

### Experiments and tests

Experiments, tests and trial imports use a copy of the identity database, made with the existing backup and restore scripts. An unused ID only leaves a gap, but a wrong binding stays until someone invalidates it. A change request generated against a copy must not be released, because its IDs can collide with real ones.

### Moving the existing data

Pick one current `sead_identity` schema as the source and restore it into the identity database. Allocators and bindings from two schemas cannot be merged. Remove the other copies, so that no instance can keep writing to them.

### Changes in related documents

- The [backfill](https://github.com/humlab-sead/sead_shape_shifter/blob/dev/docs/proposals/CUTOVER_AND_DEPLOYMENT/BACKFILL_SEAD_IDENTITIES_INTO_SIMS.md) assumes one shared database. It writes only SIMS, so it can read SEAD on one connection, holding the table locks, and write all identities in one transaction on another. The all-or-nothing rule still holds.
- The coverage check and the reconcile command in [identity lifecycle after cutover](https://github.com/humlab-sead/sead_shape_shifter/blob/dev/docs/proposals/CUTOVER_AND_DEPLOYMENT/IDENTITY_LIFECYCLE_AFTER_CUTOVER.md) need both connections.
- [Existing `site` adoption](./SIMS_EXISTING_SITE_ADOPTION.md) asks whether the two share a database. Under this proposal they do not.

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

## Testing And Validation

Using two disposable databases:

- identity requests write only the identity database, and reconciliation reads only the SEAD database
- an identity request still succeeds after the SEAD database is rebuilt, with earlier bindings intact
- two instances with different SEAD databases see the same bindings and never receive the same new ID
- without `options:identity_database`, the existing tests pass

## Acceptance Criteria

- `P-AC-1` Rebuilding a SEAD database changes nothing in the identity database and needs no identity backup or restore.
- `P-AC-2` A binding created through the staging instance is returned by the production instance.
- `P-AC-3` Concurrent allocations from two instances never return the same ID for an entity type.
- `P-AC-4` Without `options:identity_database`, the service behaves as before.
- `P-AC-5` Operations documentation states how to install, upgrade, back up, restore and copy the identity database, including raising allocators after a restore.

## Planning Handoff

**Confirmed decisions**

- IDs issued during staging work reach production, so there is one real SIMS.

**Proposed here, to confirm at approval**

- A separate database rather than copying the schema, and upgrades only from `main` releases.

**Preserve**

- SIMS does not read SEAD tables at runtime.
- The identity HTTP API and the `sead_identity` schema name.

**Open questions by phase**

- The first two questions below before implementation; the third before the first real delivery.

## Open Questions

- **Host:** On which PostgreSQL server does the identity database run, and who backs it up?
- **Source data:** Which current `sead_identity` schema, if any, holds identities that must be kept?
- **Meaning of `materialized`:** SIMS binds an accepted link only to a `materialized` identity. With one store, does that mean deployed to production or to staging? Recommended: the change request is merged into `sead_change_control` and has deployed on a database built from that plan. This avoids waiting for a release and ignores local experiments. A change request withdrawn after a later one has linked to its rows would leave that later one broken. This can be decided together with the identity lifecycle proposal.

## Final Recommendation

Give `sead_identity` its own database, shared by staging and production and never rebuilt, and add a second connection pool to the service. Do it before the backfill, while there is little identity data to move.
