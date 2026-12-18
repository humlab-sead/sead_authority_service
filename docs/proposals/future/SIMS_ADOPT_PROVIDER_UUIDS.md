# Adopt Provider-Supplied UUIDs As Tracked Identity UUIDs

## Status

- Deferred placeholder. Not approved, not implemented.
- Tracked by [#156](https://github.com/humlab-sead/sead_authority_service/issues/156).
- Scope: which UUID the SEAD Identity Management System (SIMS) gives a new tracked identity when a data provider supplies one.
- Goal: keep a provider's UUID as the UUID of the row in SEAD, without blocking the current cutover work.

## Summary

SIMS should use a provider-supplied UUID as the tracked identity UUID when it creates a new identity. No current submission supplies UUIDs, so implementation waits. The SEAD identity cutover (`SEAD_IDENTITY_CUTOVER_PHASE_1_TASK_PLAN.md` in `sead_shape_shifter`, decision `D9`) leaves the feature out and refers to this proposal.

## Problem

A provider that already identifies its records with UUIDs would get different UUIDs in SEAD. The link between the two would exist only as a source key inside SIMS.

## Scope

- When SIMS adopts a supplied UUID.
- What current work must preserve so that adoption can be added later.

## Non-Goals

- Changing the UUID of an identity that already exists, including rows loaded by the backfill.
- Adopting provider integer IDs. SIMS alone allocates IDs.
- Matching one provider's UUID to another provider's records.

## Current Behavior

Checked against this repository on 2026-12-18.

- A resolve request can carry a source key of type `uuid`. SIMS stores it in the provider's scope.
- SIMS always generates a new UUID for a new tracked identity.
- [DESIGN.md](../../SIMS/DESIGN.md), "UUID intake", says not to adopt the provider UUID, and calls the `accept_uuid` policy legacy. **This proposal changes that decision.**
- The identity policy has an `accept_uuid` setting per entity type. It is loaded and reported by `GET /identity/capabilities`, but it does not change how identities are created.
- `tracked_identity_uuid` is the primary key of `tracked_identities`, so a UUID can belong to only one identity, of any entity type.
- Shape Shifter sends business keys only. It does not send provider UUIDs.

## Proposed Design

Adopt a supplied UUID when all of these hold:

1. The request supplies a UUID for the row.
2. The identity policy sets `accept_uuid` for the entity type.
3. SIMS is creating a new tracked identity.
4. No tracked identity already has that UUID.

Keep the UUID as a source key as well, so that a later delivery finds the same identity. When the identity already exists, its UUID stays as it is.

Callers keep taking the UUID from the SIMS response. Change requests therefore need no new rule for adopted UUIDs.

## What Current Work Must Preserve

- Callers write the UUID that SIMS returns. They do not generate their own, and do not assume that SIMS generated it.
- A UUID that SIMS adopts counts as issued by SIMS, so the rule that only SIMS issues UUIDs for tracked entities still holds.
- Keep the `accept_uuid` setting and the `uuid` source key type.
- Nothing may depend on the UUID version of a tracked identity.

## Alternatives Considered

- **Keep the provider UUID only as a source key:** the current design. No new code, but SEAD rows do not carry the provider's UUID.
- **Store the provider UUID in an extra SEAD column:** keeps both values, but needs schema changes per table and leaves two UUIDs per row.

## Risks And Tradeoffs

- A UUID is permanent once SEAD holds it. A row that SIMS identified before this feature exists keeps the UUID SIMS generated.
- A provider may reuse a UUID or supply one that another record has. SIMS must not move it between identities.
- UUIDs from a provider may be predictable. Nothing may treat a tracked UUID as a secret.

## Testing And Validation

On a disposable identity database: supply a new UUID, repeat the same request, supply a UUID that another identity has, supply one for an entity type without `accept_uuid`, and supply one for a source key that already has an identity.

## Acceptance Criteria

- `P-AC-1` A new identity gets the supplied UUID when the entity type accepts UUIDs and the UUID is unused.
- `P-AC-2` Repeating the request returns the same identity and UUID.
- `P-AC-3` An existing identity never changes its UUID.
- `P-AC-4` A supplied UUID that another identity has is never assigned a second time, and the caller is told.
- `P-AC-5` Without a supplied UUID, behavior is unchanged.

## Open Questions

- Is a UUID that is already used, or one for a type without `accept_uuid`, refused, or stored as a source key while SIMS generates a new one?
- Which entity types accept provider UUIDs? The repository policy sets `accept_uuid` for a few shared types only.
- If a provider with UUIDs delivers before this is implemented, does Shape Shifter send them as source keys so that they are not lost?
- Does `shares_identity_with` or binding to an existing ID need its own rule?

## Final Recommendation

Adopt provider UUIDs for new identities, per entity type. Implement it when a submission needs it, and keep the items under What Current Work Must Preserve until then.
