# Task Plan: Reject A Proposed Binding Set

## Phase Summary

**Goal:** A caller can reject a `proposed` binding set it has abandoned, so a new run for the same source identities can proceed. Confirm cannot revive a rejected set, the conflict error names the blocking set, and a replay returns the set's current state.

**Readiness:** Validated. The proposal is one change with no phase plan, so this plan covers the whole proposal as a single phase and takes its criteria straight from the proposal's `P-AC-*`. The proposal's status still reads "draft for review". Approval is the only dependency and must be given before implementation. The operator approved it on 2026-12-16, and the plan was implemented the same day; see the Implementation Record.

**Sources:** [proposal](./SIMS_REJECT_BINDING_SET.md)

**Constraints**

- Use no schema change. `binding_sets` already allows `rejected`, and `tracked_identities` already allows `invalidated`.
- Never change a `confirmed` set or a `materialized` identity.
- Keep the existing message text `unresolved proposed binding`. Existing tests match it.
- Keep the stored replay record unchanged. Only the replay response reads the current binding set.
- Tests never connect to a real identity database. Integration tests use the helper-owned disposable database.

**Acceptance criteria**

- [x] `PH1-AC-1` (from `P-AC-1`) `POST /identity/binding-sets/{uuid}/reject` moves a `proposed` set to `rejected`, returns `404` for an unknown set, returns a rejected set unchanged, and returns `409` for any other state without changes.
- [x] `PH1-AC-2` (from `P-AC-2`) After reject, every tracked identity the set minted is `invalidated`. No `materialized` identity and no identity with a binding in another `proposed` or `confirmed` set changes state.
- [x] `PH1-AC-3` (from `P-AC-3`) A resolve with a new `run_id` for the same source identities succeeds after reject.
- [x] `PH1-AC-4` (from `P-AC-4`) A replay of a rejected set's `run_id` returns `409`.
- [x] `PH1-AC-5` (from `P-AC-5`) Confirm returns `409` for a set that is neither `proposed` nor `confirmed`.
- [x] `PH1-AC-6` (from `P-AC-6`) Every `IdentityBindingConflict` raised for a proposed binding names the binding set UUID.
- [x] `PH1-AC-7` (from `P-AC-7`) A replay of a set that was not rejected returns the binding set's current state, with the stored outcomes and aggregate IDs unchanged.

If the repository no longer matches a finding below, stop and report it. Do not design a replacement or widen the scope.

## Repository Findings

**Repository basis:** branch `dev`, commit `e5bbb97`, 2026-12-16, no uncommitted changes.

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/identity/repository.py::BindingSetRepository.transition` | Plain `UPDATE ... SET lifecycle_state`, with no state check and no lock. It sets `confirmed_at` only for `CONFIRMED`. `bind` also uses it to auto-confirm. | Keep `transition` unchanged. Add a locking read and do the state checks in the service. |
| `src/identity/service.py::IdentityService.confirm_binding_set` | Calls `transition(..., CONFIRMED)` for any state and returns `BindingSet \| None`. | Lock the set, check its state, then transition. Keep the return type and raise a new exception for a wrong state. |
| `src/configuration/setup.py::_pooled_connection` | A nested `get_identity_connection()` reuses the active connection. The outer block commits or rolls back. | Wrap reject and confirm in `async with get_identity_connection():` as `bind` and `resolve_batch` do, so the lock and the writes share one transaction. |
| `src/identity/repository.py::TrackedIdentityRepository.mint` | Inserts without a `lifecycle_state`, so the column default `allocated` applies. | "Minted by this set" means bound in this set and still `allocated`. |
| `scripts/verify_sims_identity_candidates.sh` (bootstrap) | Creates `materialized` identities for existing SEAD rows without any binding. Its preflight stops on an `invalidated` match. | The invalidation query must require `lifecycle_state = 'allocated'`. |
| `src/identity/service.py::resolve_identity`, `_reuse_confirmed_bindings` | Both raise `IdentityBindingConflict` with "has an unresolved proposed binding". `list_active_bindings` returns `(Binding, BindingSetState)` pairs, and `Binding` has `binding_set_uuid`. | Add the UUID of the proposed binding's set to both messages. No repository change is needed. |
| `src/identity/service.py::resolve_batch` (replay branch) | Returns `existing.result` as stored, after the fingerprint check and the approved-identity lock. | Read the current set with `binding_set_repo.get`. Raise `IdentityBatchConflict` for `rejected`; otherwise copy the current state, `confirmed_at` and `change_request_name` into the response. |
| `src/api/identity_router.py::resolve` | Maps `IdentityBatchConflict` and `IdentityBindingConflict` to `409`. | The replay changes need no router change. |
| `src/api/identity_router.py::confirm_binding_set` | Returns `404` for `None`, then reads the set with `service.get_binding_set`. No authorization dependency. | Model the reject route on it, and map the new exception to `409` in both routes. |
| `src/identity/models.py::BindingSetResponse` | Fields: `binding_set_uuid`, `submission_uuid`, `lifecycle_state`, `change_request_name`, `binding_count`, `created_at`, `confirmed_at`. | The replay update touches `lifecycle_state`, `confirmed_at` and `change_request_name` only. |
| `tests/identity/test_service.py::TestResolveBatch` | `test_replays_stored_result_for_same_fingerprint` asserts `result == stored`, and `binding_set_repo` is a bare `AsyncMock`. | After the replay change, both replay tests must set `binding_set_repo.get.return_value`, or the comparison fails. |
| `config/identity_policy.yml` | `site` has `auto_confirm: true`. `taxa_tree_master` has `auto_confirm: false` and `allocate_new: false`. | An integration batch of one new `site` and one new `taxa_tree_master` request leaves a `proposed` set with one minted site identity. That is the real-world case. |
| `tests/identity/test_service_integration.py::test_distinct_run_proposed_binding_conflicts` | Builds a proposed set by hand that binds a `materialized` site identity. | Reuse this pattern for the `materialized` case in `PH1-AC-2`. |
| `src/identity/contracts.py::PROVIDER_SCOPE_PREFIX` | `provider://`. The integration `scope_name` fixture uses `sead://test-integration/...`. | The integration tests need no contract registration. |
| Shape Shifter `ingesters/` | Does not match on the `unresolved proposed binding` text. | Changing the message text cannot break Shape Shifter. |

## Scope

**In scope**

- `src/identity/repository.py`, `src/identity/service.py`, `src/api/identity_router.py`.
- Unit, API and integration tests under `tests/identity/`.
- Short documentation updates in `src/identity/README.md`, `docs/SIMS/DIAGRAMS.md` and `docs/SIMS/OPERATIONS.md`.

**Out of scope**

- The Shape Shifter call to reject on failure.
- Authorization for binding-set routes.
- Automatic expiry, `superseded`, and rejecting `confirmed` sets.
- Schema changes.

## Work Breakdown

### Area 1: Add repository methods

**Objective:** The service can lock a binding set and invalidate the identities a set minted in one statement.

**Affected code:** `src/identity/repository.py::BindingSetRepository`, `TrackedIdentityRepository`.

**Dependencies:** None.

**Tasks:**

* [x] `T1.1` **Change:** Add a locking read for one binding set.
  * **Target:** `src/identity/repository.py::BindingSetRepository.get_for_update` `NEW`.
  * **Current → required:** No locking read exists → `SELECT * FROM sead_identity.binding_sets WHERE binding_set_uuid = %s FOR UPDATE`, returning `BindingSet | None`.
  * **Constraints:** Use `self._fetchone` and `self._to_model`, like the other methods.
  * **Validation:** `V-2`.
* [x] `T1.2` **Change:** Add a method that invalidates the identities a set minted.
  * **Target:** `src/identity/repository.py::TrackedIdentityRepository.invalidate_minted_by_set` `NEW`, returning the number of rows changed.
  * **Current → required:** None → one `UPDATE sead_identity.tracked_identities ti SET lifecycle_state = 'invalidated'` limited to identities that:
    - have `ti.lifecycle_state = 'allocated'`;
    - have a row in `sead_identity.bindings` for the given set;
    - have no binding in another set (`b.binding_set_uuid <> %s`) whose state is `proposed` or `confirmed`.
  * **Constraints:** Never change `materialized` or `pending_materialization` rows. Do not delete any row.
  * **Validation:** `V-2`, `V-6`.

**Completion evidence:** The new repository tests in `V-2` pass. The executed SQL contains `FOR UPDATE`, `'allocated'` and the other-set exclusion.

### Area 2: Add reject and the confirm state check in the service

**Objective:** `IdentityService.reject_binding_set` follows proposal steps 1–5, and `confirm_binding_set` refuses wrong states.

**Affected code:** `src/identity/service.py`.

**Dependencies:** Area 1.

**Tasks:**

* [x] `T2.1` **Change:** Add an exception for a binding set in the wrong state.
  * **Target:** `src/identity/service.py::BindingSetStateConflict` `NEW`, a subclass of `ValueError` placed next to `IdentityBatchConflict`.
  * **Current → required:** None → raised with a message that names the set UUID, its current state and the operation, for example `Binding set <uuid> is confirmed and cannot be rejected`.
  * **Validation:** `V-1`.
* [x] `T2.2` **Change:** Add reject.
  * **Target:** `src/identity/service.py::IdentityService.reject_binding_set` `NEW`, `(binding_set_uuid: UUID) -> BindingSet | None`.
  * **Implementation:** Inside `async with get_identity_connection():`:
    1. Call `get_for_update`. Return `None` when the set does not exist.
    2. Return the set unchanged when it is `REJECTED`.
    3. Raise `BindingSetStateConflict` when it is not `PROPOSED`.
    4. Call `transition(..., REJECTED)`.
    5. Call `invalidate_minted_by_set`, and log the set UUID and the number of invalidated identities.
  * **Constraints:** An exception rolls back every write.
  * **Validation:** `V-1`, `V-6`.
* [x] `T2.3` **Change:** Add the state check to confirm.
  * **Target:** `src/identity/service.py::IdentityService.confirm_binding_set`.
  * **Current → required:** Transitions from any state → inside `async with get_identity_connection():`:
    1. Call `get_for_update`. Return `None` when the set does not exist.
    2. Return the set unchanged when it is `CONFIRMED`.
    3. Raise `BindingSetStateConflict` when it is not `PROPOSED`.
    4. Otherwise call `transition(..., CONFIRMED)`.
  * **Constraints:** Keep the signature. `bind` keeps calling `transition` directly for auto-confirm.
  * **Validation:** `V-1`, `V-6`.
* [x] `T2.4` **Change:** Name the blocking set in both proposed-binding conflicts.
  * **Target:** `src/identity/service.py::IdentityService.resolve_identity` and `_reuse_confirmed_bindings`.
  * **Current → required:** The message names the source identity and key → it also names the `binding_set_uuid` of the proposed binding taken from `list_active_bindings`, for example `... has an unresolved proposed binding in binding set <uuid>`.
  * **Constraints:** Keep the substring `unresolved proposed binding`.
  * **Validation:** `V-1`, `V-6`.
* [x] `T2.5` **Change:** Make replay read the current binding set.
  * **Target:** `src/identity/service.py::IdentityService.resolve_batch`, the branch where `existing is not None` and the fingerprints match.
  * **Implementation:**
    1. Call `binding_set_repo.get(existing.result.binding_set.binding_set_uuid)`.
    2. If it is `REJECTED`, raise `IdentityBatchConflict` with a message that the run `<run_id>` for scope `<scope>` was rejected and a new run ID is needed. Do this before the approved-identity lock.
    3. If the row is missing, return the stored result unchanged.
    4. Otherwise run the existing approved-identity lock. Then return `existing.result.model_copy(update={"binding_set": existing.result.binding_set.model_copy(update={"lifecycle_state": ..., "confirmed_at": ..., "change_request_name": ...})})`.
  * **Constraints:** Leave `outcomes`, `submission_uuid`, `scope_uuid`, `binding_count` and the stored record unchanged.
  * **Validation:** `V-1`, `V-6`.

**Completion evidence:** `V-1` passes, including the updated replay tests.

### Area 3: Add the reject route and map state conflicts

**Objective:** The HTTP API exposes reject and returns `409` for state conflicts on reject and confirm.

**Affected code:** `src/api/identity_router.py`.

**Dependencies:** Area 2.

**Tasks:**

* [x] `T3.1` **Change:** Add the reject route.
  * **Target:** `src/api/identity_router.py::reject_binding_set` `NEW`, `POST /binding-sets/{binding_set_uuid}/reject`, `response_model=BindingSetResponse`.
  * **Implementation:** Copy the shape of `confirm_binding_set`:
    - Call `service.reject_binding_set`.
    - Return `404` for `None`, and `409` for `BindingSetStateConflict`.
    - Otherwise return `service.get_binding_set`.
    - Document `404` and `409` in `responses`.
  * **Constraints:** Use the same dependencies as confirm. Add no authorization.
  * **Validation:** `V-3`.
* [x] `T3.2` **Change:** Map the state conflict on confirm.
  * **Target:** `src/api/identity_router.py::confirm_binding_set`.
  * **Current → required:** No `409` → `BindingSetStateConflict` returns `409`, which is documented in `responses`.
  * **Validation:** `V-3`.
* [x] `T3.3` **Change:** List the new endpoint.
  * **Target:** The module docstring of `src/api/identity_router.py`.
  * **Current → required:** No reject line → add `POST /identity/binding-sets/{binding_set_uuid}/reject  Reject a proposed binding set`.
  * **Validation:** Review.

**Completion evidence:** `V-3` passes.

### Area 4: Add tests and update documentation

**Objective:** Every criterion has a passing test, and the operator documents describe reject.

**Affected code:** `tests/identity/test_service.py`, `tests/identity/test_repository.py`, `tests/identity/test_api.py`, `tests/identity/test_service_integration.py`, `src/identity/README.md`, `docs/SIMS/DIAGRAMS.md`, `docs/SIMS/OPERATIONS.md`.

**Dependencies:** Areas 1–3. Write each test with the change it covers.

**Tasks:**

* [x] `T4.1` **Change:** Add service unit tests.
  * **Target:** `tests/identity/test_service.py`. Use the `no_database_transaction` monkeypatch fixture from `TestResolveBatch`, and `_make_service` and `_make_binding_set`.
  * **Implementation:**
    - `TestRejectBindingSet` `NEW`:
      - A proposed set is transitioned, and `invalidate_minted_by_set` is awaited with its UUID.
      - An unknown set returns `None`.
      - A rejected set is returned unchanged, with no `transition` and no invalidation.
      - Parametrize over `confirmed`, `superseded` and `invalidated`: each raises `BindingSetStateConflict` with no writes.
    - `TestConfirmBindingSet` `NEW`:
      - A proposed set is transitioned.
      - A confirmed set is returned without `transition`.
      - Parametrize over `rejected`, `superseded` and `invalidated`: each raises `BindingSetStateConflict`.
      - An unknown set returns `None`.
    - `TestResolveBatch`:
      - Set `binding_set_repo.get.return_value` in `test_replays_stored_result_for_same_fingerprint` and `test_replay_rechecks_current_approved_identity_state`.
      - `test_replay_returns_current_binding_set_state` `NEW`: the stored state is `proposed` and the current state is `confirmed`, with `confirmed_at` and `change_request_name` set. The result has the current values and the stored outcomes.
      - `test_replay_of_rejected_run_conflicts` `NEW`: raises `IdentityBatchConflict` matching `rejected`, and `resolve_batch_repo.create` is not awaited.
    - `TestResolveIdentity` and `TestBind`: new tests check that the conflict message contains `str(binding_set_uuid)`, in `resolve_identity` and through `bind` respectively.
  * **Validation:** `V-1`.
* [x] `T4.2` **Change:** Add repository unit tests.
  * **Target:** `tests/identity/test_repository.py::TestBindingSetRepository` and `TestTrackedIdentityRepository`, using `_make_cursor`, `_make_conn` and `_patch_connection`.
  * **Implementation:**
    - `get_for_update`: returns a `BindingSet`, returns `None`, and the SQL contains `FOR UPDATE`.
    - `invalidate_minted_by_set`: the SQL contains `'invalidated'`, `'allocated'`, `'proposed'` and `'confirmed'`, and the set UUID is passed for both placeholders.
  * **Validation:** `V-2`.
* [x] `T4.3` **Change:** Add API tests.
  * **Target:** `tests/identity/test_api.py`. Add `reject_binding_set` to `_make_service_mock`.
  * **Implementation:**
    - `TestRejectBindingSet` `NEW`:
      - Returns `200`.
      - Calls reject, then get.
      - Returns `404` for `None`.
      - Returns `409` when `reject_binding_set` raises `BindingSetStateConflict`.
    - `TestConfirmBindingSet`: `test_returns_409_for_state_conflict` `NEW`.
  * **Validation:** `V-3`.
* [x] `T4.4` **Change:** Add integration tests against the disposable database.
  * **Target:** `tests/identity/test_service_integration.py::TestRejectBindingSet` `NEW`, using `@skip_without_db`, `disposable_service` and `scope_name`.
  * **Implementation:**
    - `test_reject_invalidates_minted_identities_only`:
      1. Resolve site C with `resolve_batch`. Site auto-confirms, so C's new tracked identity is bound in a `confirmed` set and is still `allocated`.
      2. Resolve source identities A and B with `resolve_identity`.
      3. Build a proposed set by hand, as `test_distinct_run_proposed_binding_conflicts` does. A is bound to a site identity from `tracked_identity_repo.mint`. B is bound to an existing `materialized` site identity. A fourth source identity is bound to C's tracked identity.
      4. Reject the set.
      5. Expect: the set is `rejected`, A's identity is `invalidated`, B's identity is still `materialized`, and C's identity keeps its state.
    - `test_new_run_succeeds_after_reject`:
      1. `resolve_batch` with one new `site` and one new `taxa_tree_master` request leaves a `proposed` set.
      2. A new `run_id` raises `IdentityBindingConflict`, and its message contains the set UUID.
      3. After reject, a new `run_id` succeeds with a new binding set and a different site `aggregate_id`.
      4. Replaying the first `run_id` raises `IdentityBatchConflict` matching `rejected`.
    - `test_replay_after_confirm_returns_confirmed`:
      1. The same two-request batch leaves a `proposed` set.
      2. Confirm it.
      3. Replay the run: the result is `confirmed` with the first call's outcomes and aggregate IDs.
      4. Rejecting it now raises `BindingSetStateConflict`.
    - `test_confirm_rejected_set_conflicts`: reject a proposed set, then confirm it. Expect `BindingSetStateConflict`, and the state stays `rejected`.
  * **Validation:** `V-6`.
* [x] `T4.5` **Change:** Update the documentation.
  * **Target:**
    - `src/identity/README.md`, Core Operations: add `reject_binding_set()  — proposed → rejected (abandoned run; invalidates minted identities)`.
    - `docs/SIMS/DIAGRAMS.md`, the binding set state diagram: change `Proposed --> Rejected : Operator rejects` to `Proposed --> Rejected : POST /binding-sets/{uuid}/reject`.
    - `docs/SIMS/OPERATIONS.md`: add a troubleshooting entry next to "Binding Set stays `proposed`" for a resolve that fails with `unresolved proposed binding in binding set <uuid>`. The fix: confirm the set when it waits for review, or reject it when the run was abandoned; then submit with a new run ID.
  * **Validation:** `V-5`.

**Completion evidence:** `V-1` to `V-6` pass, or are recorded as not run with the reason.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH1-AC-1` | `T1.1`, `T2.1`, `T2.2`, `T3.1`, `T4.1`, `T4.3`, `T4.4` | `V-1`, `V-3`, `V-6` | Reject tests for `proposed`, unknown, `rejected` and other states pass, at both service and HTTP level. |
| `PH1-AC-2` | `T1.2`, `T2.2`, `T4.2`, `T4.4` | `V-2`, `V-6` | `test_reject_invalidates_minted_identities_only` passes. |
| `PH1-AC-3` | `T2.2`, `T4.4` | `V-6` | `test_new_run_succeeds_after_reject` passes with a new binding set. |
| `PH1-AC-4` | `T2.5`, `T4.1`, `T4.4` | `V-1`, `V-6` | Replay of a rejected run raises `IdentityBatchConflict`, which the router maps to `409`. |
| `PH1-AC-5` | `T2.3`, `T3.2`, `T4.1`, `T4.3`, `T4.4` | `V-1`, `V-3`, `V-6` | Confirm of `rejected`, `superseded` and `invalidated` sets conflicts. The API returns `409`. |
| `PH1-AC-6` | `T2.4`, `T4.1`, `T4.4` | `V-1`, `V-6` | Both conflict messages contain the set UUID. |
| `PH1-AC-7` | `T2.5`, `T4.1`, `T4.4` | `V-1`, `V-6` | A replay after confirm returns `confirmed` with the stored outcomes. |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Service unit tests | `uv run pytest tests/identity/test_service.py -q` | `PH1-AC-1`, `-4` to `-7` | All pass, including the new and updated tests | Pass (part of 150 passed, together with `V-2` and `V-3`, at `e5bbb97`) |
| `V-2` | Repository unit tests | `uv run pytest tests/identity/test_repository.py -q` | `PH1-AC-1`, `-2` | All pass | Pass (see `V-1`) |
| `V-3` | API tests | `uv run pytest tests/identity/test_api.py -q` | `PH1-AC-1`, `-5` | All pass | Pass (see `V-1`) |
| `V-4` | Full unit suite and lint | `make test`, then `make lint` | Regression | No failures. `make lint` reports no new pylint or ruff findings. | 1459 passed, 89 skipped; pylint 10.00/10; ruff reports no findings (at `39f652b`, before the first edit) |
| `V-5` | Documentation review | Read the three changed documents. Check that the endpoint path matches the router and that the diagram renders. | `T4.5` | Paths and states match the code | Not applicable before the change |
| `V-6` | Integration tests | Start the disposable database as described in `docs/DEVELOPMENT.md` ("Disposable database for integration tests"). Set `SIMS_INTEGRATION_DB=1`, and set `SEAD_AUTHORITY_OPTIONS_DATABASE_*` and `SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_*` to `127.0.0.1`, `55432`, `sead_staging`, `postgres`. Run `uv run pytest -o addopts='' -q tests/identity/test_service_integration.py` | `PH1-AC-1` to `-7` | All pass, including `TestRejectBindingSet` and the existing replay and proposed-binding tests | 36 passed, 1 skipped (at `39f652b`, before the first edit). The skip is `sample_group ID allocator is not bootstrapped in the disposable database`. |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Locking read | `src/identity/repository.py::BindingSetRepository.get_for_update` `NEW` | `T1.1` | `V-2` |
| Identity invalidation | `src/identity/repository.py::TrackedIdentityRepository.invalidate_minted_by_set` `NEW` | `T1.2` | `V-2`, `V-6` |
| State exception | `src/identity/service.py::BindingSetStateConflict` `NEW` | `T2.1` | `V-1` |
| Reject operation | `src/identity/service.py::IdentityService.reject_binding_set` `NEW` | `T2.2` | `V-1`, `V-6` |
| Confirm state check | `src/identity/service.py::IdentityService.confirm_binding_set` | `T2.3` | `V-1`, `V-6` |
| Conflict messages | `src/identity/service.py::resolve_identity`, `_reuse_confirmed_bindings` | `T2.4` | `V-1`, `V-6` |
| Replay of current state | `src/identity/service.py::IdentityService.resolve_batch` | `T2.5` | `V-1`, `V-6` |
| Reject route and confirm `409` | `src/api/identity_router.py` | `T3.1`–`T3.3` | `V-3` |
| Tests | `tests/identity/test_service.py`, `test_repository.py`, `test_api.py`, `test_service_integration.py` | `T4.1`–`T4.4` | `V-1`–`V-3`, `V-6` |
| Documentation | `src/identity/README.md`, `docs/SIMS/DIAGRAMS.md`, `docs/SIMS/OPERATIONS.md` | `T4.5` | `V-5` |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1: Repository methods | Done | None | `T1.1`, `T1.2`; `V-2` and `V-6` pass |
| Area 2: Service | Done | Area 1 | `T2.1`–`T2.5`; `V-1` and `V-6` pass |
| Area 3: Router | Done | Area 2 | `T3.1`–`T3.3`; `V-3` passes |
| Area 4: Tests and documentation | Done | Areas 1–3 | `T4.1`–`T4.5`; the diagram was not rendered (see `V-5` in the Implementation Record) |

## Definition Of Done

* [x] `PH1-AC-1` to `PH1-AC-7` each have a passing test listed in Acceptance-Criteria Coverage.
* [x] All tasks and deliverables are complete.
* [x] `V-1` to `V-4` pass. `V-6` passes, or is recorded as not run with the reason.
* [x] The existing replay, proposed-binding, auto-confirm and associate-change-request tests still pass.
* [x] The documentation matches the endpoint and its states.
* [x] The proposal's acceptance criteria are checked, and its status is updated after merge.
* [x] No unresolved question affects implementation, correctness or validation.

## Risks And Open Questions

- **Integration database not available.** `V-6` is the only check that runs the real SQL for `PH1-AC-2` and the real transaction lock. If the disposable database cannot be started, record `V-6` as not run and do not mark `PH1-AC-2` done on unit tests alone.
- **Changed replay tests.** `T2.5` changes the result of two existing replay tests. Update them in the same change. A failure elsewhere in replay tests means the stored record was changed by mistake.

## Implementation Record

Implemented on 2026-12-16 on branch `dev`, on top of `39f652b`. That commit adds only this plan to the planning basis `e5bbb97`, so every finding above still held. The changes were merged into `dev` in pull request #152 and promoted to `staging` in pull request #153.

| ID | Result |
|---|---|
| `V-1` | Pass: `uv run pytest tests/identity/test_service.py` collects 85 tests (71 before), all pass. |
| `V-2` | Pass: `uv run pytest tests/identity/test_repository.py`, 46 passed. |
| `V-3` | Pass: `uv run pytest tests/identity/test_api.py` collects 42 tests (37 before), all pass. |
| `V-4` | Pass: `make test`, 1482 passed and 93 skipped (baseline 1459 and 89). The 23 new tests are unit tests; the 4 new skips are `TestRejectBindingSet`, which runs only with `SIMS_INTEGRATION_DB=1`. `make lint`: black and isort changed no file, pylint 10.00/10, ruff reports no findings. |
| `V-5` | Partial. The paths and states in the three documents match the router: `POST /identity/binding-sets/{binding_set_uuid}/reject`, with prefix `/identity`. Not run: rendering the diagram. `mmdc` could not start a browser, because the installed Chromium builds need `libatk-bridge-2.0.so.0`, which is missing on this machine. The change only replaces one transition label with text in the same `{uuid}` form as the confirm label in the same diagram. |
| `V-6` | Pass: `uv run pytest -o addopts='' -q tests/identity/test_service_integration.py` against the helper-owned disposable database, 40 passed and 1 skipped (baseline 36 and 1, same skip). |

**Criteria**

| Criterion | Evidence |
|---|---|
| `PH1-AC-1` | Service: `TestRejectBindingSet` (proposed, unknown, rejected, and `confirmed`, `superseded`, `invalidated`). API: `TestRejectBindingSet` (`200`, `404`, `409`). Integration: `test_reject_invalidates_minted_identities_only` also rejects the set twice and an unknown UUID. |
| `PH1-AC-2` | `test_reject_invalidates_minted_identities_only`: the minted identity becomes `invalidated`, the `materialized` identity stays `materialized`, and the identity bound in a `confirmed` set stays `allocated`. The repository tests check the SQL conditions. |
| `PH1-AC-3` | `test_new_run_succeeds_after_reject`: a new run gets a new binding set and a different site aggregate ID. |
| `PH1-AC-4` | Service `test_replay_of_rejected_run_conflicts`; integration `test_new_run_succeeds_after_reject`, last step. The router already maps `IdentityBatchConflict` to `409`. |
| `PH1-AC-5` | Service `TestConfirmBindingSet` (`rejected`, `superseded`, `invalidated`); API `test_returns_409_for_state_conflict`; integration `test_confirm_rejected_set_conflicts`. |
| `PH1-AC-6` | Service `test_unresolved_proposed_binding_error_names_binding_set` (`resolve_identity`) and `test_bind_proposed_binding_conflict_names_binding_set` (`bind`); integration `test_new_run_succeeds_after_reject`, second step. |
| `PH1-AC-7` | Service `test_replay_returns_current_binding_set_state`; integration `test_replay_after_confirm_returns_confirmed`. |

**Deviations**

- `TestConfirmBindingSet` already existed in `tests/identity/test_service.py`. Its two tests were rewritten for the locking read rather than added as a new class. The file also gained two helpers, `_patch_no_transaction` and `_stored_batch_result`.
- `invalidate_minted_by_set` counts the changed rows with `RETURNING` and `_fetchall`, because `_execute` returns no row count.
- In the replay branch, the approved-identity lock also runs when the binding-set row is missing, as it did before. The plan's step order could be read as skipping it in that case.
- The `service.py` row of the file table in `src/identity/README.md` now also lists `reject_binding_set`.

**Remaining**

- Done 2026-12-16: the proposal's acceptance criteria are checked and its status updated, after merge into `dev` (#152) and promotion to `staging` (#153).
- Out of scope here: the Shape Shifter call to reject a set on failure.
