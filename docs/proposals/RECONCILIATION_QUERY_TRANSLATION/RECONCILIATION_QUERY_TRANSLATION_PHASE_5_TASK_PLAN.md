# Reconciliation Query Translation, Phase 5: Show Translated Results in Shape Shifter

## Phase Summary

**Readiness: Validated for execution.** Carry the Authority Service's `matched_term` and per-query `translation` through Shape Shifter's candidate search, project cache and review pane. Release that display before enabling Swedish translation for reviewers.

Sources: [approved proposal](RECONCILIATION_QUERY_TRANSLATION.md), [Phase 5](RECONCILIATION_QUERY_TRANSLATION_PHASE_PLAN.md#phase-5-show-translated-results-in-shape-shifter), and [Phase 4 implementation and validation record](RECONCILIATION_QUERY_TRANSLATION_PHASE_4_TASK_PLAN.md). Phase 2's manual evaluation is not a prerequisite. The Phase 4 code and deployment changes have passing recorded checks but are uncommitted in the Authority Service worktree; its disposable test deployment was removed. Obtain a deployed Phase 4 test service for the live check, and do not enable translation for reviewers until the Shape Shifter release is in place.

1. [x] `PH5-AC-1` (from `P-AC-12`): A reviewer can distinguish candidates scored from translated terms, see each term, and see the same information after reopening the project.
2. [x] `PH5-AC-2` (from `P-AC-4`, `P-AC-12`): A translated row with no candidates still shows its search terms.
3. [x] `PH5-AC-3` (from `P-AC-11`): An omitted query produces an error on its row; other rows keep their candidates.
4. [ ] `PH5-AC-4` (from `P-AC-1`, `P-AC-12`): A project without a `source_language` mapping behaves as before. Enable translation in the deployed service only after the Shape Shifter release satisfies `PH5-AC-1`.

## Repository Findings

**Repository basis:** planned 2026-12-30 against Shape Shifter `dev` at `544149a3` (clean worktree) and Authority Service `feat/reconciliation-query-translation` at `d680b40` plus its uncommitted Phase 4 changes. The latter worktree and the uncommitted Phase 4 task-plan completion record were considered. Graphify located the Shape Shifter cache and review flow; source and tests below establish the contracts. The Authority Service graph predates its uncommitted changes, so its current source, not the graph, defines the response.

All implementation paths below are relative to the **Shape Shifter** repository root unless explicitly labeled Authority Service.

| Evidence | Verified behavior | Planning implication |
|---|---|---|
| Authority Service `src/api/model.py::ReconCandidate`, `ReconQueryResult`; `src/reconcile.py::reconcile_queries` | A successful translated query returns `result` and `translation` (source/target languages, ordered terms), including for an empty result; a candidate has `matched_term` only when its score comes from a term. An unresolved label omits its query ID; untranslated responses omit both additions. | Parse the per-query object without inventing terms for omitted or ordinary queries. Never use `matched_term` as an automatic-match flag. |
| `backend/app/clients/reconciliation_client.py::ReconciliationClient.reconcile_batch`; `backend/app/models/reconciliation.py::ReconciliationCandidate` | The client returns only candidate lists and drops `translation`; the candidate model drops `matched_term`. The query builder already maps `property_mappings` to row columns; eligibility checks property IDs against the service manifest. | Extend the client result and candidate DTO. Prove `source_language` travels through existing property mapping without adding a language setting to Shape Shifter. |
| `src/reconciliation/model.py::ResolutionCandidate`; `backend/app/mappers/reconciliation_mapper.py::ReconciliationMapper`; `backend/app/services/reconciliation/service.py::auto_reconcile_entity` | DTO-to-domain conversion and the service's `searched` map carry only candidates. A missing response key adds `Matching service omitted query result` to the operation result, but does not replace any earlier cached candidates for that row. Completed batches are saved after all requests succeed. | Carry translation metadata alongside candidate lists; clear stale candidates for an omitted key, keep successful keys and keep a whole-request failure atomic. Preserve saved decisions and the existing confidence calculation. |
| `backend/app/services/reconciliation/candidate_cache.py::CandidateCache`; `backend/app/services/reconciliation/service.py::get_reconciliation_preview` | One Feather file per entity/field contains one row per candidate. Empty results have no cache row. Preview reloads cached candidates but not search terms or omitted-query errors. Older files contain only the seven current candidate columns. Deletion is per specification. | Extend the **same Feather file** with a per-business-key metadata row, including for zero candidates or an omitted query. Preserve the old candidate-only `read()` contract for confidence and other callers; accept old cache files with absent optional columns. |
| `frontend/src/types/reconciliation.ts`, `frontend/src/components/reconciliation/ReconciliationDecisionPane.vue`, `frontend/src/components/reconciliation/SelectionBrowseGrid.vue` | Frontend candidate and preview types omit translation. The decision pane maps candidates to `SelectionRecord` for its ranked grid; that grid reads extra display values from `record.fields`. The pane already shows row errors and an empty-candidate state. | Add a translated-score source column to the ranked candidate grid only for translated rows, and show row-level terms outside the candidate-only branch. Leave Search/Browse record selection unchanged. |
| `frontend/src/components/reconciliation/ReconciliationView.vue::handleAutoReconcile`, `frontend/src/stores/reconciliation.ts::loadPreviewData` | Successful matching reloads preview, which supplies the rows in the review pane. Operation errors are also listed in the search summary, but a reload currently loses omitted-query errors. | Return terms and row errors from the preview, not from transient browser state; reopening and a new browser session then use the same data. |
| `data/projects/Strucke_zenodo_v3_MS/shapeshifter.reconciliation.yml`, Authority Service `config/entities.yml::feature_type` | The existing feature-type specification has empty property mappings. The checked-in Authority Service type has no translation setting; Phase 4 used isolated test opt-in. | Test the mapping with a temporary project containing a `sv` source column, not by changing the tracked Strucke project or enabling production early. |

## Scope

- **In scope:** Shape Shifter's reconciliation client, DTO/domain conversion, candidate cache, backend preview and operation response, frontend review display and types, a test-only project mapping, regression tests and user guidance; test-environment verification and the ordered service opt-in.
- **Out of scope:** Authority Service implementation changes, German enablement, Phase 2 quality evaluation, language detection, automatic acceptance, modifying the tracked Strucke project, a new per-field language setting, and changing Search/Browse or saved decision formats.
- **Contracts and data:** `POST /reconcile` per-query `result`/`translation`, optional candidate `matched_term`, source-column `property_mappings`, the project-local `.cache/candidates/<entity>--<field>.feather`, `AutoReconcileResult`, and preview rows. No database migration is needed. Do not copy metadata into the reconciliation catalog or mapping sidecar.

## Work Breakdown

### Area 1: Keep the response and cache the complete search result

**Objective:** Candidate score provenance, terms and per-row omissions survive backend conversion, cache replacement and reopening.

**Affected code:** `backend/app/clients/reconciliation_client.py`, `backend/app/models/reconciliation.py`, `src/reconciliation/model.py`, `backend/app/mappers/reconciliation_mapper.py`, `backend/app/services/reconciliation/candidate_cache.py`; existing client, mapper and cache tests.

**Dependencies:** The tested Phase 4 response shape.

**Tasks:**

* [x] `T1.1` **Parse and type the whole query result.**
  * **Target:** `backend/app/clients/reconciliation_client.py::ReconciliationClient.reconcile_batch`; `backend/app/models/reconciliation.py::ReconciliationCandidate` and a typed per-query result/translation; `src/reconciliation/model.py::ResolutionCandidate` and translation value; `backend/app/mappers/reconciliation_mapper.py::ReconciliationMapper`; `backend/tests/test_reconciliation_client.py`, `backend/tests/mappers/test_reconciliation_mapper.py`.
  * **Current → required:** The client returns `query ID -> candidates` and discards metadata → return `query ID -> {candidates, translation?}`, keeping `matched_term` on candidates through the mapper. `translation` has source language, target language and ordered terms; absent metadata stays absent. Reject a malformed present translation rather than turning it into an untranslated success; keep empty successful results distinct from missing query IDs.
  * **Constraints:** Core models must not import backend models; use the existing mapper for API-to-Core conversion. Do not change request serialization, record-selection methods, candidate IDs, scores or match decisions. Update direct client consumers and their test doubles to the typed result, including `backend/tests/integration/test_manifest_driven_reconciliation_grouped_parity.py`, `test_location_reconciliation_workflow.py`, `test_site_reconciliation_end_to_end.py` and `test_feature_type_reconciliation_workflow.py` under `backend/tests/integration/`.
  * **Validation:** `V-1`: translated candidate, empty translated result, ordinary result, missing query ID and malformed translation; mapper round-trip preserves the optional term.
* [x] `T1.2` **Store metadata for every searched business key in the candidate cache.**
  * **Target:** `backend/app/services/reconciliation/candidate_cache.py::CandidateCache`; `backend/tests/services/test_reconciliation_candidate_cache.py`.
  * **Current → required:** A key has cache rows only when it has candidates → use one metadata row per searched key in the existing Feather file, with nullable candidate ID/name as the marker and nullable translation fields (`source_language`, `target_language`, ordered `terms`) or an omitted-query error. Candidate rows also carry optional `matched_term`. Expose a typed read of candidates plus per-key details for the preview; retain `read()`'s candidate-only result for existing callers. Atomically replace the whole file under the existing project lock, preserving unsearched keys; a successful untranslated rerun clears older translation/error details for its key.
  * **Constraints:** Existing Feather files lack the new columns and marker rows: read them as ordinary candidates with no translation or error, not as corrupt files. A genuinely unreadable file or missing required legacy column keeps the existing logged warning/empty-read behavior. Do not persist a row's source label, LLM prompt or token. `delete()` removes the entire specification cache as before; failed writes keep the old file.
  * **Validation:** `V-2`: no-candidate translation survives a new cache instance, both candidates and terms survive partial replacement, omitted rows carry an error rather than stale candidates, old-schema bytes remain readable, invalid files still warn, and failed replace is atomic.

**Completion evidence:** An old cache still displays its candidates, and a new cache can reload terms for a row with no candidates without storing a review decision.

### Area 2: Send the mapped language and reload row results

**Objective:** Successful and omitted query results are addressed by business key, persist in the cache and appear in preview; unconfigured projects use the old path.

**Dependencies:** Area 1; a Phase 4 test service for the live check, but not for offline tests.

**Affected code:** `backend/app/services/reconciliation/service.py`, `backend/app/models/reconciliation.py`, `backend/tests/services/test_reconciliation_service.py`, `backend/tests/integration/test_feature_type_reconciliation_workflow.py`; `backend/app/api/v1/endpoints/reconciliation.py` is a checked consumer, not a planned edit.

**Tasks:**

* [x] `T2.1` **Prove the existing per-property mapping sends the source language.**
  * **Target:** `backend/tests/integration/test_feature_type_reconciliation_workflow.py` and `backend/tests/services/test_reconciliation_service.py::ReconciliationQueryService.create`.
  * **Current → required:** A specification without mappings sends no language → in a temporary project/fixture, give each Swedish feature-type source row a `source_language_code` column holding `sv`, configure `property_mappings: {source_language: source_language_code}`, and return a manifest that publishes that property for `feature_type`. Assert the outgoing `ReconciliationQuery.to_dict()` contains `{"pid": "source_language", "v": "sv"}`. Verify a specification with no mapping sends no property; an unpublished mapping fails eligibility before any candidate request.
  * **Constraints:** This is a project-configuration and test task, not a new Shape Shifter language setting. Leave checked-in projects unchanged and keep the search field, business key and normalized source row separate.
  * **Validation:** `V-3` and `V-5`: protected endpoint and query-builder tests prove the wire shape and no-mapping regression.
* [x] `T2.2` **Persist searched results and expose them in both operation and preview responses.**
  * **Target:** `backend/app/services/reconciliation/service.py::auto_reconcile_entity`, `get_reconciliation_preview`; `backend/app/models/reconciliation.py::AutoReconcileResult` if immediate operation metadata is exposed; `backend/tests/services/test_reconciliation_service.py`, `backend/tests/integration/test_feature_type_reconciliation_workflow.py`.
  * **Current → required:** Successful batches yield candidate lists and an omission is reported only in operation errors → convert typed results to Core candidates and metadata; cache successful results (including `[]`) by business key, and replace omitted keys with error-only records so stale candidates are not shown. Keep `Matching service omitted query result` in `AutoReconcileResult.errors` and expose it as a preview row error on reload. Return row-level translation in the preview dictionary, which the existing endpoint returns directly; the operation result need not duplicate the metadata because the review view reloads preview. Preserve candidate count semantics, unrelated cached keys and decisions saved before or during matching.
  * **Constraints:** Do not write partial cache or catalog results after a whole-request `503`/timeout. Continue to save successful query IDs when another ID is omitted; do not treat an omission as an empty successful translation. Keep candidate-only reads for acceptance confidence, catalog updates, and export. The preview endpoint already returns `list[dict]`; do not add a new route.
  * **Validation:** `V-3`: two successful keys (one with candidates, one with none), one omitted key with an earlier cached candidate, rerun with all keys successful, reopening preview via a fresh service/cache, and a whole-request failure. Assert the omitted row's error, unaffected candidates, absence of stale metadata, unchanged saved decisions and result counts.

**Completion evidence:** A project-mapped Swedish query reaches the service as a property, and a preview reopened later shows either the stored terms/candidates or the affected row's omission error.

### Area 3: Show search terms and score provenance to reviewers

**Objective:** The review pane explains translated scores and terms without implying that a translated suggestion was auto-matched.

**Dependencies:** Area 2's preview contract.

**Affected code:** `frontend/src/types/reconciliation.ts`, `frontend/src/components/reconciliation/ReconciliationDecisionPane.vue`, `frontend/src/components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts`, `docs/USER_GUIDE.md`. `SelectionBrowseGrid.vue` already accepts `SelectionRecord.fields` and needs no planned edit.

**Tasks:**

* [x] `T3.1` **Display terms even without candidates and identify term-scored candidates.**
  * **Target:** `frontend/src/types/reconciliation.ts::ReconciliationCandidate`, `ReconciliationPreviewRow` and optional translation type; `frontend/src/components/reconciliation/ReconciliationDecisionPane.vue::suggestionRecord`, `CANDIDATE_COLUMNS` and candidate/empty states; `frontend/src/components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts`.
  * **Current → required:** The pane shows only a ranked candidate table or an empty notice → show the row's source/target language and ordered search terms above those states, including an empty result. On translated rows, add a readable "Score from" column to the candidate grid using `SelectionRecord.fields` and `matched_term`; show the actual term when present and "Original label" when absent. Untranslated rows keep their existing columns. A missing query shows the row error instead of terms or old candidates.
  * **Constraints:** A `matched_term` identifies the term supplying the candidate's score, not every route by which its ID was found. Do not promote a term-only suggestion to `match: true`, alter acceptance/confidence, or change the Search and Browse grids. Keep row errors visible through the existing decision-pane error display.
  * **Validation:** `V-4`: translated candidate with original and term-scored rows; translated empty result; omission error; old untranslated row; remount with a fresh preview response. Assert both text and grid values, not only the presence of a new field.
* [x] `T3.2` **Explain the review workflow and rollback.**
  * **Target:** `docs/USER_GUIDE.md` under "Create a Reconciliation Specification", "How Mappings Are Stored" and "Reconciliation Workflow".
  * **Current → required:** The guide describes candidate scores and cache deletion but not language mapping or translated terms → explain mapping a served `source_language` property to a column, which candidate scores come from English terms, where terms and omissions appear for rows without candidates, and that deleting the candidate cache removes this search information without deleting decisions. State that a removed service opt-in requires removing the project's property mapping before matching again.
  * **Validation:** `V-6`: compare the described labels, cache behavior and fallback with the implemented UI, manifest eligibility and operator flow.

**Completion evidence:** A reviewer can identify a term-scored candidate or an empty translated search from the pane, including after reopening the project.

### Area 4: Verify and release before enabling translation

**Objective:** A test-project run proves the cross-service behavior; production opt-in follows the Shape Shifter release rather than preceding it.

**Dependencies:** Areas 1–3, the deployed Phase 4 API in an isolated test environment, and normal release approval.

**Affected files:** No production project or Authority Service source file is changed by this area. Record the release/opt-in sequence in the task-plan execution evidence; use the deployed Authority Service's mounted entity configuration only after release.

**Tasks:**

* [ ] `T4.1` **Validate a real Swedish batch and enforce the release gate.**
  * **Target:** An isolated test project with `source_language_code: sv` and its `feature_type` property mapping; the Phase 4 test service; the Shape Shifter review page; deployed Authority Service `feature_type` translation setting after the Shape Shifter release.
  * **Current → required:** Runtime translation is off and the review page cannot show term provenance → in the test environment, check that the manifest publishes `source_language`, then search a Swedish label with a translated candidate, one with terms but no candidates and one whose query ID the service omits. Confirm the response, immediate review and a reopened project, including the omission error and unaffected candidates. Repeat a search without the mapping and confirm unchanged response/UI. Release Shape Shifter with translation still off for reviewers, record the release identifier and time, then enable **only `sv`** for the deployed `feature_type` and record the activation time and a smoke check.
  * **Constraints:** Use an isolated/test SEAD database and a test-only opt-in for the live check; do not point test writes at shared or production data. An actual omission may be produced with a controlled test provider if the deployment model cannot reliably produce one. Never edit tracked Authority Service `config/entities.yml` ahead of the gate. On rollback, remove the type's translation setting and remove affected project mappings before the next search, because the service stops publishing the property. If the Phase 4 API or test environment is unavailable, stop before activation and report it; do not claim a completed phase from mocked tests alone.
  * **Validation:** `V-7` (`VM-11`) and `V-8` (`VM-12`).

**Completion evidence:** Test rows display all three outcomes, the no-mapping path is unchanged, and the deployment record orders the Shape Shifter release before the Authority Service opt-in.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH5-AC-1` / `P-AC-12` | `T1.1`, `T1.2`, `T2.2`, `T3.1`, `T4.1` | `V-1`, `V-2`, `V-3`, `V-4`, `V-7` (`VM-10`, `VM-11`) | A term-scored candidate and its term appear immediately and after reopening. |
| `PH5-AC-2` / `P-AC-4`, `P-AC-12` | `T1.1`, `T1.2`, `T2.2`, `T3.1`, `T4.1` | `V-1`, `V-2`, `V-3`, `V-4`, `V-7` (`VM-10`, `VM-11`) | An empty candidate list still carries visible ordered search terms. |
| `PH5-AC-3` / `P-AC-11` | `T1.1`, `T1.2`, `T2.2`, `T3.1`, `T4.1` | `V-2`, `V-3`, `V-4`, `V-7` (`VM-11`) | Omitted row shows its error, without stale candidates; other rows retain results. |
| `PH5-AC-4` / `P-AC-1`, `P-AC-12` | `T2.1`, `T2.2`, `T3.1`, `T4.1` | `V-3`, `V-4`, `V-5`, `V-7`, `V-8` (`VM-10`, `VM-12`) | No-mapping project stays unchanged; release precedes the Swedish-only opt-in. |

## Validation And Testing

Run repository commands from the Shape Shifter root unless the row says `frontend/`. Tests that mock a service do not prove the Phase 4 deployment. Planning baselines did not change either repository.

| ID | Check and target | Command or method | Expected result | Baseline |
|---|---|---|---|---|
| `V-1` | Client and mapper contract: translated candidate, zero-result translation, missing query ID, malformed metadata and ordinary result in `backend/tests/test_reconciliation_client.py`, `backend/tests/mappers/test_reconciliation_mapper.py`. | `uv run pytest backend/tests/test_reconciliation_client.py backend/tests/mappers/test_reconciliation_mapper.py -n 0 -q` | Whole result and optional term survive conversion; invalid present metadata fails explicitly. | Pass for existing behavior; new cases not run. |
| `V-2` | Feather migration and atomicity in `backend/tests/services/test_reconciliation_candidate_cache.py`: new/old schema, empty and omitted keys, replacement, deletion, corrupted file and failed rename. | `uv run pytest backend/tests/services/test_reconciliation_candidate_cache.py -n 0 -q` | Existing cache files read without errors; new metadata survives reopening and cannot leak across keys. | Pass for existing behavior; new cases not run. |
| `V-3` | Service and protected project workflow in `backend/tests/services/test_reconciliation_service.py`, `backend/tests/integration/test_feature_type_reconciliation_workflow.py`: mapped `sv`, omissions, empty results, reload, prior saved decision and whole-request failure. Update affected existing mocks in the other integration files named in `T1.1`. | `uv run pytest backend/tests/services/test_reconciliation_service.py backend/tests/integration/test_feature_type_reconciliation_workflow.py backend/tests/integration/test_manifest_driven_reconciliation_grouped_parity.py backend/tests/integration/test_location_reconciliation_workflow.py -n 0 -q` | Correct API response and preview per business key; no stale candidate on omission; no partial write on failure. | Pass for the existing service and feature-type workflow when run separately; grouped/location variants not run in this planning pass. New cases not run. |
| `V-4` | Component display in `frontend/src/components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts`, plus candidate-search/reload regression in `ReconciliationView.test.ts`. | From `frontend/`: `pnpm test:run src/components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts src/components/reconciliation/__tests__/ReconciliationView.test.ts` | Term source, empty-row terms and omitted-row error visible; ordinary rows retain the original grid. | Pass: 133 existing tests in two files; new cases not run. |
| `V-5` | Offline dependent client/API regressions and project mapping in `backend/tests/api/v1/test_reconciliation_specifications.py`, the grouped/location workflow tests in `V-3`, and `backend/tests/test_reconciliation_client.py`. Update the direct client assertions in `backend/tests/integration/test_reconciliation_client.py` and `test_site_reconciliation_end_to_end.py` too, but do not run the latter's SIMS/database workflow without its disposable environment. | `uv run pytest backend/tests/api/v1/test_reconciliation_specifications.py backend/tests/test_reconciliation_client.py -n 0 -q` | Unmapped projects still send no `source_language`, and offline API consumers/tests use the updated result contract. The two live integration files are checked separately only with their required isolated services. | Not run: this additional API selector was not part of the planning baseline. |
| `V-6` | Code, schema and documentation checks after implementation. | `make check-layer-imports check-schemas`; `uv run ruff check backend/app/clients/reconciliation_client.py backend/app/models/reconciliation.py backend/app/mappers/reconciliation_mapper.py backend/app/services/reconciliation/candidate_cache.py backend/app/services/reconciliation/service.py src/reconciliation/model.py`; `uv run black --check backend/app/clients/reconciliation_client.py backend/app/models/reconciliation.py backend/app/mappers/reconciliation_mapper.py backend/app/services/reconciliation/candidate_cache.py backend/app/services/reconciliation/service.py src/reconciliation/model.py`; from `frontend/`, `pnpm exec vue-tsc --noEmit` and `pnpm exec eslint src/types/reconciliation.ts src/components/reconciliation/ReconciliationDecisionPane.vue src/components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts`; compare `docs/USER_GUIDE.md` with the final UI. | No layer, schema, type, lint or documentation mismatch. `make generate-schemas` only if the configuration schema actually changes; response-only DTOs are not used by the current generator. | Not run: no code or docs changed during planning. |
| `V-7` | `VM-11`: isolated test project against Phase 4 service and actual review page. | In a disposable test environment, inspect the manifest and capture redacted request/response and screenshots or review observations for translated candidate, translated empty result, omitted query and unaffected row; reload the project and compare. Use a controlled provider for the omission if needed. | All three translated outcomes appear on the correct rows; a no-mapping search remains unchanged. | Not run: the Phase 4 disposable service was cleaned up; this planning pass did not deploy it. |
| `V-8` | `VM-12`: production release order and fallback. | Record the Shape Shifter release identifier/time and the reviewer-visible `matched_term` smoke result **before** recording the Authority Service mounted-config change/time for `feature_type` `sv` and the post-opt-in smoke result; document the rollback steps. | Translation is not enabled for reviewers until Shape Shifter can show its matched term; no German opt-in. | Not run: neither release nor reviewer-facing opt-in has occurred. |

Baseline notes: `uv run pytest backend/tests/test_reconciliation_client.py backend/tests/services/test_reconciliation_candidate_cache.py backend/tests/services/test_reconciliation_service.py -n 0 -q` passed. `uv run pytest backend/tests/integration/test_feature_type_reconciliation_workflow.py backend/tests/mappers/test_reconciliation_mapper.py -n 0 -q` passed. The separate frontend command in `V-4` passed 133 tests. These runs test the old contract, not the new behavior.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Typed result and candidate provenance | `backend/app/clients/reconciliation_client.py`, `backend/app/models/reconciliation.py`, `src/reconciliation/model.py`, `backend/app/mappers/reconciliation_mapper.py`; corresponding tests in `backend/tests/test_reconciliation_client.py` and `backend/tests/mappers/test_reconciliation_mapper.py` | `T1.1` | `V-1`, `V-5`; both translated and original results survive parsing. |
| Single-file per-key search cache | `backend/app/services/reconciliation/candidate_cache.py`, `backend/tests/services/test_reconciliation_candidate_cache.py` | `T1.2` | `V-2`; old files still load, empty searches and errors survive reopening. |
| Search/preview and mapped-language checks | `backend/app/services/reconciliation/service.py`, `backend/tests/services/test_reconciliation_service.py`, `backend/tests/integration/test_feature_type_reconciliation_workflow.py` and directly affected existing integration/client mocks listed under `T1.1` | `T1.1`, `T2.1`, `T2.2` | `V-3`, `V-5`; service result, cache and preview agree per business key. |
| Reviewer display and tests | `frontend/src/types/reconciliation.ts`, `frontend/src/components/reconciliation/ReconciliationDecisionPane.vue`, `frontend/src/components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts`, `ReconciliationView.test.ts` in the same test directory | `T3.1` | `V-4`; ranked candidates show their score source, terms appear for empty results. |
| Review instructions | `docs/USER_GUIDE.md` | `T3.2` | `V-6`; configuration and fallback match the shipped UI and manifest. |
| Test and release record | Execution evidence in this task plan, test-project configuration held outside tracked production projects, and deployed Authority Service mounted configuration after the release | `T4.1` | `V-7`, `V-8`; release precedes Swedish opt-in. |

No new source or test file is required by the verified design. If implementation reveals a needed file, mark it `NEW` in this tracker before adding it.

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Response and cache | Done | Phase 4 contract | Client, mapper and cache tests pass; Phase 4 is committed on its feature branch. |
| 2. Mapping and preview | Done | Area 1 | Protected workflow and service tests pass with a temporary mapped language column. |
| 3. Reviewer display | Done | Area 2 | Component tests and the user guide cover translated and untranslated searches. |
| 4. Test and release | Blocked | Areas 1–3; Phase 4 test service; release approval | `V-7` passed in an isolated test stack. `V-8` awaits release approval and a recorded Shape Shifter release; reviewer-facing translation remains off. |

## Execution Evidence

Results from 2026-12-30, from the Shape Shifter root unless otherwise stated:

- `V-1` and `V-2`: `uv run pytest backend/tests/test_reconciliation_client.py backend/tests/mappers/test_reconciliation_mapper.py backend/tests/services/test_reconciliation_candidate_cache.py -n 0 -q -o addopts=''` — 138 passed. These include malformed and omitted responses, translated empty results, legacy Feather files, partial replacement and failed rename.
- `V-3`: `uv run pytest backend/tests/services/test_reconciliation_service.py backend/tests/integration/test_feature_type_reconciliation_workflow.py backend/tests/integration/test_manifest_driven_reconciliation_grouped_parity.py backend/tests/integration/test_location_reconciliation_workflow.py backend/tests/api/v1/test_reconciliation_decisions_batch.py -n 0 -q -o addopts=''` — 178 passed. These include the mapped `sv` property, an unpublished property, preview reopening, an omitted key with stale candidates, a successful rerun, saved decisions and a timeout in a later batch.
- `V-4`: from `frontend/`, `pnpm test:run src/components/reconciliation/__tests__/ReconciliationDecisionPane.test.ts src/components/reconciliation/__tests__/ReconciliationView.test.ts --silent` — 136 passed. Tests check the displayed terms, actual score-source grid values, empty and omitted rows, remounting and preview reload after matching.
- `V-5`: `uv run pytest backend/tests/api/v1/test_reconciliation_specifications.py backend/tests/test_reconciliation_client.py -n 0 -q -o addopts=''` — 136 passed. The two live client integration tests were updated but not run; they require isolated services.
- `V-6`: `make check-layer-imports check-schemas`, the planned Ruff and Black commands, and, from `frontend/`, `pnpm exec vue-tsc --noEmit` and the planned ESLint command all passed. ESLint also checked the changed `ReconciliationView.test.ts`. The user guide was compared with the implemented UI, cache and manifest eligibility. Initial formatting and lint failures were fixed before these passing checks.
- `V-7`: passed against the Phase 4 Authority Service code, the actual Shape Shifter backend and review page, and a disposable PostgreSQL 17 database. The database used the checked-in classifier integration fixture and generated `feature_type` search SQL with synthetic rows; a local deterministic OpenAI-compatible provider supplied translations and deliberately omitted one label. This verifies the live integration, not the quality of a real model or a full SEAD database deployment. The manifest advertised `source_language` for `feature_type`. The service returned `härd` → `hearth`, `fireplace` with a `Hearth` candidate scored from `hearth`; `grop` → `unobtainium` with no candidates; no result for `svårtolkat`; and an ordinary `Hearth` candidate for the unmapped row. The review page showed the terms, score source and omission error, including after reload. A no-mapping search showed ordinary candidates and no translation metadata. After restoring the mapping, the omitted row's previously cached candidate was removed while the other rows kept their results. The browser, services, database and temporary credentials were removed after the check.
- `V-8`: not run. No Shape Shifter release or reviewer-facing opt-in has occurred; release approval is still required.
- Deviation approved during execution: `backend/tests/api/v1/test_reconciliation_decisions_batch.py` had an additional mock returning the old client contract. Its baseline passed before the change; the mock was updated and included in the 178 passing `V-3` checks.
- `VM-10` and `VM-11` support `PH5-AC-1`, `PH5-AC-2` and `PH5-AC-3`, and the no-mapping part of `PH5-AC-4`. `PH5-AC-4` remains incomplete until `VM-12` records the release and the subsequent Swedish-only opt-in.

## Definition Of Done

* [ ] Every `PH5-AC-*` criterion has passing task and validation evidence, including `VM-10`, `VM-11` and `VM-12`.
* [ ] All four areas and deliverables are complete; old and new candidate caches work after reopening.
* [ ] Backend unit, protected workflow and frontend component tests, quality checks and no-mapping regressions pass.
* [ ] Omitted queries produce row errors rather than stale candidates; a whole-request failure leaves prior cache and decisions intact.
* [ ] The client, domain, cache, API preview, TypeScript types, reviewer UI and user guide agree; no catalog/schema migration is needed.
* [ ] The Shape Shifter release is recorded before enabling only Swedish `feature_type` in the deployed Authority Service; rollback removes both the opt-in and incompatible project mappings.
* [ ] Deviations and follow-up work are documented. If verified repository state or the Phase 4 service response conflicts with this plan, stop and report the evidence rather than inventing a replacement design or broadening scope.

## Risks And Open Questions

- **Availability, not a design decision:** Phase 4 is validated in an uncommitted Authority Service worktree and its temporary deployment was removed. Its test deployment must be restored for `V-7` and the service change released before `V-8`; neither is a planning baseline pass.
- **Cache migration:** An older candidate-only Feather file must remain readable. The cache is disposable, but silently dropping its old candidates or showing stale ones for an omitted query would mislead reviewers. Test both cases before release.
- **Deployment gate:** The type-specific opt-in lives in the deployed service's mounted configuration. If Shape Shifter is rolled back after opt-in, disable the type's translation first; remove `source_language` mappings before another search if the service no longer publishes that property.
