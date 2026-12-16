# Reject A Proposed Binding Set

## Status

- Proposed change request — draft for review
- Scope: SIMS binding-set lifecycle, one new endpoint
- Goal: let a caller release a `proposed` binding set whose submission failed, so the next submission for the same source identities can proceed

Related: Shape Shifter [Allow Declared Business Key Columns To Hold NULL](https://github.com/humlab-sead/sead_shape_shifter/blob/dev/docs/proposals/NULLABLE_BUSINESS_KEYS.md), which avoids most of these failures by checking required values before it calls SIMS.

## Summary

Add `POST /identity/binding-sets/{binding_set_uuid}/reject`. It moves a `proposed` set to `rejected` and invalidates the tracked identities that only this set uses. Also make confirm refuse a set that is not `proposed` or `confirmed`.

## Problem

Shape Shifter's Change Request ingester calls `POST /identity/resolve` before it has finished checking the package. `resolve_batch` commits a binding set in that call. When the Change Request then fails, for example on a collision or a missing required value, the set stays `proposed`.

`resolve_identity` raises `IdentityBindingConflict` for a source identity that already has a `proposed` binding. The next dispatch gets a new `run_id`, so it is not a replay. It fails for every source identity in the earlier set, and SIMS offers no way to clear it.

## Scope

- A reject operation for `proposed` binding sets: service method and endpoint.
- Invalidating tracked identities that are bound only in the rejected set.
- Refusing a replay of a `run_id` whose binding set was rejected.
- A state check on confirm, so it cannot revive a rejected set.

## Non-Goals

- Rejecting a `confirmed` set. Undoing confirmed identity work is a different decision.
- Reusing the aggregate IDs of invalidated identities. They are not reissued, in line with forward-only change control.
- Authorization for binding-set routes. Reject uses the same protection as confirm.
- The Shape Shifter call to reject on failure. That is a follow-up in Shape Shifter.
- Automatic expiry of old `proposed` sets.

## Current Behavior

Verified in `src/identity/` and `schema/sql/identity/` on `dev`, 2026-12-16:

- `binding_sets.lifecycle_state` allows `proposed`, `confirmed`, `rejected`, `superseded` and `invalidated`. No code sets `rejected`.
- `BindingSetRepository.transition` writes the new state without checking the current one. `confirm_binding_set` uses it, so it would confirm a set in any state.
- `bind` mints a tracked identity for each `new` outcome (`tracked_identity_repo.mint`). `tracked_identities.lifecycle_state` allows `invalidated`.
- `list_active_bindings` and `find_confirmed_binding` only count bindings in `proposed` or `confirmed` sets. A binding in a `rejected` set is already ignored by a later resolve.
- `resolve_batch` stores its result per `(scope_name, run_id)` and replays it for the same `run_id` and payload.

## Proposed Design

### Reject

`POST /identity/binding-sets/{binding_set_uuid}/reject`, no request body. In one transaction:

1. Lock the set. Return `404` when it does not exist.
2. When the set is `rejected`, return it unchanged. Rejecting twice is safe.
3. When the set is not `proposed`, return `409` and change nothing.
4. Set the state to `rejected`.
5. Set `invalidated` on each tracked identity that is bound in this set and in no other `proposed` or `confirmed` set. An identity matched from an earlier confirmed set keeps its state.

The response is the `BindingSetResponse` that confirm returns.

### Resolve after reject

No change is needed. A later resolve ignores the rejected bindings and mints new tracked identities.

A replay of the rejected set's `run_id` returns `409` with a message that the run was rejected. Otherwise the caller would get a rejected set back as if it were valid.

### Confirm

Confirm only moves `proposed` to `confirmed`, and returns a confirmed set unchanged as today. For any other state it returns `409`.

## Risks And Tradeoffs

- Each rejected set uses up the aggregate IDs it minted. A project that fails often leaves gaps in the ID sequence. This is acceptable under forward-only change control, and the earlier required-value check in Shape Shifter keeps it rare.
- A caller can reject a set that another process is about to confirm. The transaction lock decides the order: the second call gets `409`.
- Confirm returning `409` for a rejected set is a behavior change. No caller is known to confirm a non-`proposed` set.

## Testing And Validation

- Reject a `proposed` set: the state is `rejected`, the identities minted by the set are `invalidated`, and an identity also bound in a confirmed set keeps its state.
- Reject twice: the second call returns the set unchanged.
- Reject a `confirmed` set: `409`, nothing changes.
- Resolve the same source identities with a new `run_id` after reject: no `IdentityBindingConflict`, and a new binding set is created.
- Replay the rejected `run_id`: `409`.
- Confirm a `rejected` set: `409`.

## Acceptance Criteria

- `P-AC-1` `POST /identity/binding-sets/{uuid}/reject` moves a `proposed` set to `rejected`, returns `404` for an unknown set, returns a rejected set unchanged, and returns `409` for any other state without changes.
- `P-AC-2` After reject, every tracked identity bound only in that set is `invalidated`. Identities with a binding in another `proposed` or `confirmed` set keep their state.
- `P-AC-3` A resolve with a new `run_id` for the same source identities succeeds after reject.
- `P-AC-4` A replay of a rejected set's `run_id` returns `409`.
- `P-AC-5` Confirm returns `409` for a set that is neither `proposed` nor `confirmed`.

## Final Recommendation

Add the reject endpoint with the state checks and identity invalidation above, and fix the confirm state check in the same change. Then add the reject call to Shape Shifter's Change Request failure paths.
