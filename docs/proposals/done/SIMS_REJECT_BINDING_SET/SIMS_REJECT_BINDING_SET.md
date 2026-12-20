# Reject A Proposed Binding Set

## Status

- **Implemented and validated** (2026-12-16). Merged into `dev` in pull request #152 and promoted to `staging` in pull request #153. Every acceptance criterion has a passing test, including integration tests against the disposable database; see the [task plan](./SIMS_REJECT_BINDING_SET_TASK_PLAN.md#implementation-record).
- Follow-up: the Shape Shifter call to reject a set when a Change Request fails is not part of this work.
- Scope: SIMS binding-set lifecycle, one new endpoint
- Goal: let a caller release a `proposed` binding set it has abandoned, so the next submission for the same source identities can proceed

Related: Shape Shifter [Allow Declared Business Key Columns To Hold NULL](https://github.com/humlab-sead/sead_shape_shifter/blob/dev/docs/proposals/NULLABLE_BUSINESS_KEYS.md), which avoids most of these failures by checking required values before it calls SIMS.

## Summary

Add `POST /identity/binding-sets/{binding_set_uuid}/reject`. It moves a `proposed` set to `rejected` and invalidates the tracked identities the set minted. Also make confirm refuse a set that is not `proposed` or `confirmed`, name the blocking binding set in the conflict error so a caller can find it, and make a replay return the binding set's current state.

## Problem

Shape Shifter's Change Request ingester calls `POST /identity/resolve` before it has finished checking the package. `resolve_batch` commits a binding set in that call. When the Change Request then fails, for example on a collision or a missing required value, the set stays `proposed`.

`resolve_identity` raises `IdentityBindingConflict` for a source identity that already has a `proposed` binding. The next dispatch gets a new `run_id`, so it is not a replay. It fails for every source identity in the earlier set. SIMS offers no way to clear the set, and the error does not say which set blocks it.

A `proposed` set is not always a leftover. It is also the normal state of a set that waits for manual confirmation: every entity type with `auto_confirm: false` in `config/identity_policy.yml` leaves its set `proposed`. Shape Shifter then reports the set as pending confirmation and tells the operator to confirm it and rerun with the same `run_id`. Reject is only for a set the caller has abandoned. A set waiting for review must be confirmed, not rejected.

That confirm-and-rerun path does not work today. The rerun is a replay, and a replay returns the stored result, which still says `proposed`. Shape Shifter uses the state from the response, so it blocks the rows again after the set was confirmed.

## Scope

- A reject operation for `proposed` binding sets: service method and endpoint.
- Invalidating tracked identities that the rejected set minted.
- Returning the binding set's current state on replay, and refusing a replay of a `run_id` whose binding set was rejected.
- A state check on confirm, so it cannot revive a rejected set.
- The blocking binding set UUID in every `IdentityBindingConflict` message raised for a proposed binding.

## Non-Goals

- Rejecting a `confirmed` set. Undoing confirmed identity work is a different decision.
- Reusing the aggregate IDs of invalidated identities. They are not reissued, in line with forward-only change control.
- Authorization for binding-set routes. See Risks And Tradeoffs.
- The Shape Shifter call to reject on failure. That is a follow-up in Shape Shifter. It must not reject a set it reports as pending confirmation.
- Automatic expiry of old `proposed` sets.

## Current Behavior

Verified in `src/identity/`, `src/api/identity_router.py`, `schema/sql/identity/` and `scripts/verify_sims_identity_candidates.sh` on `dev`, 2026-12-16:

- `binding_sets.lifecycle_state` allows `proposed`, `confirmed`, `rejected`, `superseded` and `invalidated`. No code sets `rejected`.
- `bind` leaves a set `proposed` unless every entity type in the batch has `auto_confirm: true`.
- `BindingSetRepository.transition` writes the new state without checking the current one. `confirm_binding_set` uses it, so it would confirm a set in any state.
- `bind` mints a tracked identity in state `allocated` for each `new` outcome. `tracked_identities.lifecycle_state` allows `invalidated`.
- The existing-ID bootstrap creates `materialized` tracked identities for existing SEAD rows without any binding. A request with `approved_aggregate_id` binds to such an identity as `matched`.
- `list_active_bindings` and `find_confirmed_binding` only count bindings in `proposed` or `confirmed` sets. A binding in a `rejected` set is already ignored by a later resolve.
- `resolve_identity` and `bind` (through `_reuse_confirmed_bindings`) both raise `IdentityBindingConflict` for a proposed binding. Both messages name the source identity, not the binding set.
- `resolve_batch` stores its result per `(scope_name, run_id)` and replays it for the same `run_id` and payload. The stored result holds the binding set state from the time of the first call.
- Shape Shifter's Change Request ingester takes the binding set state from the resolve response and fetches it from SIMS only when the response has none (`ingesters/sead_change_request/orchestration.py`, verified in the Shape Shifter repository on `dev`).
- The binding-set routes have no authorization check.

## Proposed Design

### Reject

`POST /identity/binding-sets/{binding_set_uuid}/reject`, no request body. In one transaction:

1. Lock the set. Return `404` when it does not exist.
2. When the set is `rejected`, return it unchanged. Rejecting twice is safe.
3. When the set is not `proposed`, return `409` and change nothing.
4. Set the state to `rejected`.
5. Set `invalidated` on each tracked identity the set minted: one that is bound in this set, is still `allocated`, and is bound in no other `proposed` or `confirmed` set. Any other identity keeps its state. In particular, a `materialized` identity, such as one bound through an approved aggregate ID, is never invalidated.

The response is the `BindingSetResponse` that confirm returns.

### Replay

A replay reads the binding set's current state:

- When the set is `rejected`, the replay returns `409` with a message that the run was rejected.
- Otherwise it returns the stored result with the binding set's state, confirmed time and change request name replaced by the current values. The outcomes and aggregate IDs stay as stored. A rerun after confirm then gets `confirmed`.

### Resolve after reject

No change is needed. A later resolve with a new `run_id` ignores the rejected bindings and mints new tracked identities.

### Conflict message

Every `IdentityBindingConflict` raised because a source identity has a `proposed` binding also names that binding set's UUID. An operator can then confirm or reject the set without a database query.

### Confirm

Confirm only moves `proposed` to `confirmed`, and returns a confirmed set unchanged as today. For any other state it returns `409`.

## Risks And Tradeoffs

- Each rejected set uses up the aggregate IDs it minted. A project that fails often leaves gaps in the ID sequence. This is acceptable under forward-only change control, and the earlier required-value check in Shape Shifter keeps it rare.
- Reject cannot be undone, and like confirm it has no authorization check. Anyone who can reach the service can reject any `proposed` set, which burns its IDs and forces a new submission. The damage is limited: reject cannot touch a `confirmed` set or a `materialized` identity. Protecting the binding-set routes is a separate decision for all of them.
- A caller can reject a set that another process is about to confirm. The transaction lock decides the order: the second call gets `409`.
- Confirm returning `409` for a rejected set is a behavior change. No caller is known to confirm a non-`proposed` set.
- A replay no longer returns exactly the first response: the binding set fields can change. The outcomes and aggregate IDs, which a caller uses to build its package, do not.

## Testing And Validation

- Reject a `proposed` set: the state is `rejected`, and the identities the set minted are `invalidated`.
- Reject a `proposed` set that binds an identity from a confirmed set and a `materialized` identity through an approved aggregate ID: both keep their state.
- Reject twice: the second call returns the set unchanged.
- Reject a `confirmed` set: `409`, nothing changes.
- While the set is `proposed`, resolve the same source identities with a new `run_id`, and call `bind` directly for them: each conflict message names the set's UUID.
- Confirm a `proposed` set, then replay its `run_id`: the response says `confirmed`, with the same outcomes and aggregate IDs as the first call.
- Resolve the same source identities with a new `run_id` after reject: no `IdentityBindingConflict`, and a new binding set is created.
- Replay the rejected `run_id`: `409`.
- Confirm a `rejected` set: `409`.

## Acceptance Criteria

All seven criteria are met. The test for each is listed under Criteria in the [task plan's implementation record](./SIMS_REJECT_BINDING_SET_TASK_PLAN.md#implementation-record).

- [x] `P-AC-1` `POST /identity/binding-sets/{uuid}/reject` moves a `proposed` set to `rejected`, returns `404` for an unknown set, returns a rejected set unchanged, and returns `409` for any other state without changes.
- [x] `P-AC-2` After reject, every tracked identity the set minted is `invalidated`. No `materialized` identity and no identity with a binding in another `proposed` or `confirmed` set changes state.
- [x] `P-AC-3` A resolve with a new `run_id` for the same source identities succeeds after reject.
- [x] `P-AC-4` A replay of a rejected set's `run_id` returns `409`.
- [x] `P-AC-5` Confirm returns `409` for a set that is neither `proposed` nor `confirmed`.
- [x] `P-AC-6` Every `IdentityBindingConflict` raised for a proposed binding names the binding set UUID.
- [x] `P-AC-7` A replay of a set that was not rejected returns the binding set's current state, with the stored outcomes and aggregate IDs unchanged.

## Final Recommendation

Add the reject endpoint with the state checks and identity invalidation above, fix the confirm state check, name the blocking set in the conflict message, and return the current set state on replay, all in one change. Then add the reject call to Shape Shifter's Change Request failure paths, leaving sets that are pending confirmation alone.
