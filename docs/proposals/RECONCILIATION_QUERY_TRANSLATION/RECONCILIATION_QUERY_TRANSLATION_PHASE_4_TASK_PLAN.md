# Reconciliation Query Translation, Phase 4: Add Translation to Reconciliation

## Phase Summary

**Readiness: Validated for execution.** Connect the completed Phase 3 batch translator to `POST /reconcile` for configured `simple` and `lookup` types. Return translated suggestions without changing requests that omit `source_language` or specify `en`.

Sources: [approved proposal](RECONCILIATION_QUERY_TRANSLATION.md), [Phase 4](RECONCILIATION_QUERY_TRANSLATION_PHASE_PLAN.md#phase-4-add-translation-to-reconciliation), [completed Phase 3 task plan](RECONCILIATION_QUERY_TRANSLATION_PHASE_3_TASK_PLAN.md#phase-4-handoff), and [Phase 1 measurements](RECONCILIATION_QUERY_TRANSLATION_PHASE_1_MEASUREMENTS.md). Phase 2's manual evaluation is not a prerequisite. Use the measured 15-second translation limit; its warm-model measurement does not establish the latency of the deployed endpoint or a cold model.

Keep translation **off in the checked-in runtime entity configuration** until Phase 5 makes the matched term visible to reviewers. Enable only Swedish (`sv`) for `feature_type` in an isolated test configuration and test deployment. Do not enable German or change interactive record selection.

1. [x] `PH4-AC-1` (from `P-AC-1`): Missing `source_language` or `en` preserves the existing result and makes no LLM request.
2. [x] `PH4-AC-2` (from `P-AC-2`, `P-AC-3`, `P-AC-13`): A term-only record has `matched_term` and `match: false`; original matches remain matches within the same limit, and translated scores stay below the threshold and below matched candidates.
3. [x] `PH4-AC-3` (from `P-AC-4`): Each translated query includes both languages and its terms, including a query with no candidates.
4. [x] `PH4-AC-4` (from `P-AC-5`, `P-AC-11`): An initial LLM failure returns `503` with no candidates; missing terms omit only affected query IDs; a source language unsupported by the type returns `422`.
5. [x] `PH4-AC-5` (from `P-AC-6`): A warm-model request for 50 distinct uncached labels completes within 30 seconds.
6. [x] `PH4-AC-6` (from `P-AC-7`): Cached terms survive replacement of the service container.
7. [x] `PH4-AC-7` (from `P-AC-8`): A second marked `simple` or `lookup` type can opt in through configuration without a type-specific code change.

## Repository Findings

**Repository basis:** Authority Service `feat/reconciliation-query-translation` at `d680b40`, inspected 2026-12-30; clean worktree. The Phase 3 plan records completed tasks and passing focused tests; current `src/llm/translation/translation.py` and `src/llm/providers/openai.py` confirm its handoff.

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/reconcile.py::reconcile_queries`, `src/api/router.py::reconcile` | The endpoint validates each query, converts it back to a dict and processes queries sequentially. It currently sends all properties to the strategy and turns unexpected exceptions into `500`. | Collect translation batches before any candidate searches; preserve the existing path verbatim for untranslated queries. Map only the explicit unsupported-language and LLM-unavailable outcomes to `422` and `503`. |
| `src/llm/translation/translation.py::TranslationService.translate_batch`, `create_translation_deadline`, `src/llm/providers/provider.py::LLMUnavailableError` | The batch accepts one type/language, context, optional hints and an absolute deadline. It returns terms and missing labels; initial failure raises, while a failed retry leaves missing labels. | Construct one deadline before reading hints, pass it to every group, omit all query IDs for each missing label, and do not search original labels as a fallback. Cache-write errors remain server errors. |
| `src/strategies/strategy.py::ReconciliationStrategy.find_candidates`, `as_candidates`, `src/strategies/configured_classifier.py::ConfiguredClassifierStrategy.as_candidates` | The classifier converts the whole returned row set to enforce `label_ambiguous` and `context_match`. It currently treats *any* published property as proof that the type is scoped. | Add a separate translation-aware method on the shared strategy, leaving `find_candidates` untouched. Convert original and term row sets through `as_candidates`; publishing `source_language` must not turn an unscoped classifier into a scoped one. |
| `src/utility.py::build_classifier_specification`, `src/strategies/configured_classifier.py::validate_classifier_configuration`, `src/metadata.py`, `src/api/router.py::suggest_properties` | Marked classifiers derive published properties from their specs. Startup rejects declared `properties` and `property_settings`; metadata and property suggestions read the derived property list. | Derive `source_language` from a validated `translation` block rather than allowing arbitrary property declarations. Publish it only for opted-in types, alongside `context` for scoped types. |
| `src/api/model.py::ReconCandidate`, `ReconQueryResult`, `ReconBatchResponse` | Response-model serialization retains declared fields and drops unknown candidate fields. | Declare optional `matched_term` and `translation` fields; use `response_model_exclude_none=True` so untranslated JSON keeps its existing shape. |
| `config/entities.yml::feature_type`, `tests/config/config.yml::table_specs.feature_type`, `src/scripts/measure_reconciliation_translation.py::_read_sead_labels` | The tracked `feature_type` is unscoped and does not opt into translation. The measurement script reads distinct nonblank labels from `authority.feature_type` as prompt hints. | Leave the runtime type off; enable `sv` and hints in test config. Read hints from the validated type's generated view, not from a fixed `feature_type` table. |
| `schema/generated/feature_type.sql`, `schema/generated/rdb_code.sql` | `feature_type` scores only labels; `rdb_code` adds a nonnegative description bonus to label similarity. Original matches reach at least the configured auto-accept threshold on these generated paths. | Test score ordering with both a label-only type and a type with description scoring. Preserve the original candidate's `match` and context flags. |
| `deployment/container/podman-compose.yml`, `deployment/container/Makefile::setup`, `deployment/scripts/sync-to-deploy`, `deployment/container/Containerfile` | The image runs in `/app`; compose mounts only config and logs. Setup creates those directories, and the sync helper excludes only config and logs from its delete pass. | Bind a writable `./cache` to `/app/cache`, create it with the deployment user's ownership and exclude it from sync deletion. Keep credentials in the existing `.env`, not in tracked configuration. |

## Scope

- **In scope:** per-type translation validation and metadata; batch orchestration, existing search and candidate conversion, score/merge behavior, API response fields and failure codes; a persistent deployment cache, test-environment LLM settings and operator instructions; unit, contract, database and timed deployment validation.
- **Out of scope:** translating properties, non-classifier strategies, interactive search/suggest/record-selection behavior, Ollama fixes, Phase 2 evaluation, German enablement, Shape Shifter changes and activating translation for production reviewers.

## Work Breakdown

### Area 1: Validate opt-in and publish the source-language property

**Objective:** An enabled type advertises one request property without changing the scope or behavior of unenabled types.

**Affected code:** `src/strategies/configured_classifier.py`, `src/utility.py`, `src/metadata.py` (consumer, no planned edit), `config/entities.yml` (unchanged production default), `tests/config/config.yml`, `tests/configuration/test_setup.py`, `tests/strategies/test_configured_classifier.py`, `tests/test_metadata.py`, `tests/api/test_router.py`.

**Tasks:**

* [x] `T1.1` **Validate per-type translation configuration at startup.**
  * **Target:** `src/strategies/configured_classifier.py::validate_classifier_configuration`; `tests/configuration/test_setup.py`; `tests/config/config.yml::table_specs.feature_type`.
  * **Current → required:** Marked types reject declared OpenRefine properties and do not inspect `translation` → accept only a well-formed `translation` block on marked `simple`/`lookup` types: a nonempty list of distinct supported ISO 639-1 source-language codes, nonblank context and boolean `label_hints`. Reject malformed blocks, unknown options and source language equal to configured target language with a named startup error. Keep unrelated property declarations invalid. In tests, opt `feature_type` into `sv` only; leave `config/entities.yml` without translation.
  * **Constraints:** Do not accept `de` in the first `feature_type` opt-in or enable it for reviewers. An unconfigured type must not silently translate or advertise the property.
  * **Validation:** `V-1`, `V-2`: valid Swedish and second-type configs register; malformed, unsupported-type and conflicting language settings fail startup.
* [x] `T1.2` **Derive the published property without changing context matching.**
  * **Target:** `src/utility.py::build_classifier_specification`, `src/strategies/configured_classifier.py::ConfiguredClassifierStrategy.as_candidates`; `tests/strategies/test_configured_classifier.py`, `tests/test_metadata.py`, `tests/api/test_router.py`.
  * **Current → required:** Properties come only from scope columns, and `bool(get_properties_meta())` determines whether context is applied → append the `source_language` string property only when translation is configured, while determining context handling from the actual `context` property/scope. Keep `GET /reconcile` property settings and `GET /reconcile/properties?type=feature_type` consistent.
  * **Validation:** `V-1`, `V-2`: enabled unscoped type publishes `source_language` but never gains `context_match`; scoped type keeps `context` and its ambiguity and context rules; disabled types publish neither translation property nor changed candidate flags.

**Completion evidence:** Startup rejects bad opt-ins; the test `feature_type` advertises only `source_language`, and adding it does not change unscoped conversion.

### Area 2: Batch translation and merge candidates in the existing endpoint

**Objective:** Translate before searching, merge term searches with original candidates, and return precisely classified results.

**Dependencies:** Area 1 for validated per-type settings and Phase 3's batch contract.

**Affected code:** `src/reconcile.py`, `src/strategies/strategy.py`, `src/api/model.py`, `src/api/router.py`, `src/llm/translation/translation.py` (caller contract, no planned edit), `src/strategies/configured_classifier.py`, `tests/test_reconcile.py`, `tests/api/test_router.py`, `tests/strategies/test_configured_classifier.py`.

**Tasks:**

* [x] `T2.1` **Collect request groups and translate them within one deadline.**
  * **Target:** `src/reconcile.py::reconcile_queries`; `tests/test_reconcile.py`.
  * **Current → required:** Each query immediately searches its original label → for a declared non-`en` source language, validate it against its marked type, group distinct labels by `(entity_type, source_language)`, start one `create_translation_deadline()` before loading any label hints, and call `TranslationService(OpenAIProvider(), TranslationCache("cache/translations")).translate_batch` once per group with the same deadline. For `label_hints: true`, read sorted distinct nonblank labels from that type's generated `authority` view using a validated, safely quoted identifier and `get_connection()`. Pass `None` when hints are off. Skip the translator and hint reads for omitted/`en` properties.
  * **Constraints:** Use only the supported OpenAI translation provider; reject unsupported translation-provider configuration explicitly instead of treating another provider's output as usable. Do not include `source_language` in the strategy's search properties. Keep original and term searches sequential and do not return any candidates if initial translation in any group fails. The existing site and other unconfigured paths must remain unchanged.
  * **Validation:** `V-1`, `V-2`: 50 distinct same-group labels share one initial completion, duplicate labels and multiple groups share a request-wide deadline, warm cache makes no completion request, and initial failure returns no partial results.
* [x] `T2.2` **Merge by record ID while preserving original match decisions.**
  * **Target:** `src/strategies/strategy.py::ReconciliationStrategy` (new translation-aware method); `tests/test_reconcile.py`, `tests/strategies/test_configured_classifier.py`.
  * **Current → required:** One search yields candidates limited by `find_candidates` → call that same method once on the original label and once per term, with the same non-language properties and per-search `limit`. Convert each full row set with `as_candidates` for its search text; merge records by the strategy's ID field, retaining the best original score and best term score. Apply the proposal's reduced term score, `term score × (auto_accept_threshold − 0.05)` in the 0–100 score scale; take the higher score, carry `matched_term` only when a term supplies it, and set `match` exclusively from the original candidate. Sort by final score and cut to `limit`; keep stable order for ties and preserve the original candidate's `context_match`, description and other public fields.
  * **Constraints:** Never change `find_candidates` or pass an entire search row set through `as_candidate` one row at a time: that would bypass duplicate-label handling. Original matches must remain within the same limit even when a term finds the same ID. Do not convert a term-only candidate into an auto-match or expose raw SQL flags.
  * **Validation:** `V-1`, `V-3`: exact/original match and term-only record at `limit=1`, shared ID with original versus reduced term score, duplicate labels, scoped context, several terms for one ID, ties and `limit=3`. Check scores strictly below the threshold for term-sourced scores.
* [x] `T2.3` **Serialize translation and handle its two failure outcomes.**
  * **Target:** `src/api/model.py::ReconCandidate`, `ReconQueryResult`; `src/api/router.py::reconcile`; `src/reconcile.py::reconcile_queries`; `tests/api/test_router.py`, `tests/test_reconcile.py`.
  * **Current → required:** Responses contain only `result`, and the broad error handler maps translation failures to `500` → add optional `matched_term` and a typed `translation` object (`source_language`, `target_language`, ordered `terms`). Include the object for each successfully translated query, even for `result: []`. Omit every query ID whose label is in `missing_labels`, log the omission without raw labels, and return the others. Map unsupported source language to `422` and `LLMUnavailableError` to `503` with a translation-specific message and no candidate body. Keep unrelated error handling and the existing JSON/form request formats.
  * **Validation:** `V-1`, `V-2`: round-trip through the actual FastAPI response model for empty, matched and omitted results; unsupported language and unavailable provider produce the expected status; ordinary requests omit both new fields.

**Completion evidence:** Fake-provider batches produce the proposed result shape, keep original matches, omit only unresolved query IDs, and do not silently fall back after an LLM failure.

### Area 3: Persist translations and validate the deployed behavior

**Objective:** The isolated test deployment uses the Phase 3 cache across container replacement and meets the warm-model time budget; reviewers still receive no translated results.

**Dependencies:** Areas 1 and 2.

**Affected files:** `deployment/container/podman-compose.yml`, `deployment/container/Makefile`, `deployment/scripts/sync-to-deploy`, `deployment/container/.env.example`, `deployment/container/.env.dev.example`, `deployment/container/README.md`, `docs/OPERATIONS.md`, `tests/strategies/test_classifier_prelimit_integration.py`.

**Tasks:**

* [x] `T3.1` **Mount and preserve the translation cache.**
  * **Target:** `deployment/container/podman-compose.yml`, `deployment/container/Makefile::setup`, `deployment/scripts/sync-to-deploy`; `deployment/container/.env.example`, `.env.dev.example`.
  * **Current → required:** `/app/cache/translations` is inside the replaceable container, and sync can remove a new runtime directory → mount `./cache:/app/cache:rw`, create the host `cache` directory for the same rootless UID/GID as the service, and exclude it from both sync delete passes. Document example `LLM_PROVIDER=openai`, `OPENAI_BASE_URL`, `OPENAI_MODEL=default` and private `OPENAI_API_KEY`; never commit real credentials.
  * **Validation:** `V-4`, `V-6`: setup and sync preserve the directory and contents; replacing a disposable container reuses cached terms without another completion.
* [x] `T3.2` **Document the opt-in and release sequence.**
  * **Target:** `deployment/container/README.md`, `docs/OPERATIONS.md`.
  * **Current → required:** Runtime docs describe config/log mounts and general LLM variables but not query-translation opt-in or its cache → document the cache path and permissions, 15-second translation budget and `503`/omitted-query behavior, sync of mounted config, a Swedish-only test opt-in, and the Phase 5 gate before any reviewer-facing enablement. Include disabling translation by removing that type's setting; a client mapping `source_language` must also be removed if the property is no longer published.
  * **Validation:** `V-4`: the documented paths, settings, status codes and release order agree with the code and bundle.
* [x] `T3.3` **Prove database matching and the deployment thresholds.**
  * **Target:** `tests/strategies/test_classifier_prelimit_integration.py` (extend its disposable PostgreSQL fixture/test); isolated test deployment and Phase 1's 50-label input.
  * **Current → required:** The database regression exercises original classifier queries, not translated terms → seed an English feature type, use the generated `authority.fuzzy_feature_type` function for a Swedish label's fake-provider term, and assert the API result has that record with `match: false`, `matched_term` and translation metadata. Then measure a 50-distinct-label POST on a test instance with the deployment model loaded; replace that container with its cache directory intact and repeat the identical request.
  * **Constraints:** Use a disposable database and isolated service/cache, not a shared or production database. The warm request must finish strictly below 30 seconds with HTTP 200 and all 50 result keys unless the fake/model supplies a deliberately missing label. The second request must return identical terms with zero new completion requests; a model-list request after restart is allowed. Record cold-load behavior separately, without claiming the warm threshold covers it.
  * **Validation:** `V-3`, `V-5`, `V-6`.

**Completion evidence:** The generated search function returns a translated suggestion, and an isolated container replacement preserves the terms with no new completion while the warm 50-label request takes less than 30 seconds.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH4-AC-1` / `P-AC-1` | `T2.1`, `T2.3` | `V-1`, `V-2` (`VM-7`) | Untranslated JSON and candidates unchanged; no completion or hint request. |
| `PH4-AC-2` / `P-AC-2`, `P-AC-3`, `P-AC-13` | `T1.2`, `T2.2`, `T3.3` | `V-1`, `V-3` (`VM-7`, `VM-8`) | Term-only suggestions are below the threshold and original matches remain first and matched at the same limit. |
| `PH4-AC-3` / `P-AC-4` | `T2.1`, `T2.3` | `V-1`, `V-2` (`VM-7`) | Languages and terms survive response serialization for nonempty and empty results. |
| `PH4-AC-4` / `P-AC-5`, `P-AC-11` | `T1.1`, `T2.1`, `T2.3` | `V-1`, `V-2` (`VM-7`) | `422` unsupported language, `503` with no candidates on initial failure, and selective omission after retry. |
| `PH4-AC-5` / `P-AC-6` | `T2.1`, `T2.2`, `T3.3` | `V-5` (`VM-9`) | Warm-model 50-label HTTP request completes in under 30 seconds. |
| `PH4-AC-6` / `P-AC-7` | `T3.1`, `T3.3` | `V-4`, `V-6` (`VM-9`) | Same terms, no new completion after container replacement. |
| `PH4-AC-7` / `P-AC-8` | `T1.1`, `T1.2`, `T2.1` | `V-1`, `V-2` (`VM-7`) | Second marked type opts in through test config, publishes the property and uses the same code path. |

## Validation And Testing

Run from the Authority Service root with its `.venv`. Do not treat a skipped live check as a pass. The planned code and tests do not yet exist, so baseline results below describe only current behavior.

| ID | Check and target | Command or method | Expected result | Baseline |
|---|---|---|---|---|
| `V-1` | Unit tests in `tests/test_reconcile.py`, `tests/strategies/test_configured_classifier.py`, `tests/configuration/test_setup.py`, `tests/test_metadata.py` with fake translation provider, `tmp_path` cache and marked `feature_type` plus a second marked type; include 50-label counts, duplicates, mixed languages, score/limit boundary, malformed configuration and unscoped/scoped regression. | `.venv/bin/python -B -m pytest -p no:cacheprovider tests/test_reconcile.py tests/strategies/test_configured_classifier.py tests/configuration/test_setup.py tests/test_metadata.py -m 'not integration and not manual and not debug'` | New and existing cases pass, including one/two completion counts and no LLM use for ordinary queries. | Pass for existing selected cases in the combined run below; new cases not run. |
| `V-2` | HTTP contract tests in `tests/api/test_router.py` plus Phase 3's `tests/llm/test_translation_service.py`: JSON and form batches, manifest and property suggestions, response serialization with no candidates, selectively omitted IDs, `422`, `503` and other type regressions. | `.venv/bin/python -B -m pytest -p no:cacheprovider tests/api/test_router.py tests/llm/test_translation_service.py -m 'not integration and not manual and not debug'` | Required fields and codes survive FastAPI serialization; Phase 3 remains green. | Fail: the existing `test_meta_endpoint_publishes_approved_classifiers` fails even alone because the expected marked types are absent from that test's registry. Other selected cases pass; do not attribute this failure to Phase 4. |
| `V-3` | Disposable-PostgreSQL test in `tests/strategies/test_classifier_prelimit_integration.py`: existing generated-SQL fixture, an English feature-type row and a fake Swedish-to-English translation. | `CLASSIFIER_SQL_INTEGRATION=1 .venv/bin/python -B -m pytest -p no:cacheprovider tests/strategies/test_classifier_prelimit_integration.py -q` | Real generated fuzzy search finds the English record; returned suggestion is nonmatching with the expected term; existing ambiguity/context regressions pass without skips. | Not run: opt-in requires the disposable Podman/PostgreSQL fixture; new case does not exist yet. |
| `V-4` | Deployment bundle and docs: confirm `cache/` exists, is writable for the container UID, is mounted at `/app/cache`, and survives setup and both sync delete passes. | `bash -n deployment/scripts/sync-to-deploy`; run `deployment/container/Makefile::setup` and `deployment/scripts/sync-to-deploy --dry-run` against an isolated deployment directory, inspect the compose mount and documentation; leave any shared deployment untouched. | Cache persists, config stays mounted read-only, no credentials enter tracked files, and production opt-in remains absent. | Not run: planned cache mount and sync rules do not exist yet. |
| `V-5` | Timed deployment-model POST: 50 distinct uncached Swedish labels from Phase 1's Strucke input, isolated SEAD test database, `feature_type` opt-in and warmed model. | Start the isolated test service; POST the 50-query JSON batch to `/reconcile`, record wall-clock elapsed time, HTTP status, key count, completion count and model state. | HTTP 200, 50 query results (or explicitly reported missing-term IDs), one initial completion on full success and elapsed time **< 30.0 s**. Record any cold-load result separately. | Not run: Phase 1 measured translation and sequential searches, not a deployed HTTP request. |
| `V-6` | Cache across replacement: repeat the exact request from `V-5` after recreating only the isolated service container on the same mounted cache directory, with the same model and configuration. | Compare the two JSON `translation` objects and the model server's completion counts before/after; confirm cache directory persists, then remove the disposable service and database. | Identical terms and zero additional completions (model discovery may occur again). | Not run: no persistent mount or test deployment in this planning pass. |
| `V-7` | Changed Python lint, formatting and offline regression suite after implementation. | `.venv/bin/ruff check src/reconcile.py src/strategies/strategy.py src/strategies/configured_classifier.py src/utility.py src/api/model.py src/api/router.py tests/test_reconcile.py tests/api/test_router.py tests/strategies/test_configured_classifier.py tests/configuration/test_setup.py tests/test_metadata.py`; `.venv/bin/black --check` on the same paths; `.venv/bin/python -B -m pytest -p no:cacheprovider tests/test_reconcile.py tests/api/test_router.py tests/test_metadata.py tests/strategies/test_configured_classifier.py tests/configuration/test_setup.py tests/llm/test_translation_service.py -m 'not integration and not manual and not debug' -q` | No new lint or test failures; isolate the known metadata failure and confirm it independently rather than hiding it. | Full selected baseline failed only at `tests/api/test_router.py::TestMetaEndpoint::test_meta_endpoint_publishes_approved_classifiers`; that test also failed alone. The same command with `-k 'not test_meta_endpoint_publishes_approved_classifiers'` passed every other selected case. Lint/format not run: no Python files changed during planning. |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Validated opt-in and metadata | `src/strategies/configured_classifier.py`, `src/utility.py`, `tests/config/config.yml`, `tests/configuration/test_setup.py`, `tests/strategies/test_configured_classifier.py`, `tests/test_metadata.py` | `T1.1`, `T1.2` | `V-1` and `V-2`; no opt-in in `config/entities.yml`. |
| Batch translation and candidate merge | `src/reconcile.py`, `src/strategies/strategy.py`, `tests/test_reconcile.py` | `T2.1`, `T2.2` | `V-1`, `V-3`, `V-5`. |
| Response and HTTP error contract | `src/api/model.py`, `src/api/router.py`, `tests/api/test_router.py` | `T2.3` | `V-2`; required and optional fields serialize correctly. |
| Persistent deployment cache and settings templates | `deployment/container/podman-compose.yml`, `deployment/container/Makefile`, `deployment/scripts/sync-to-deploy`, `deployment/container/.env.example`, `deployment/container/.env.dev.example` | `T3.1` | `V-4`, `V-6`. |
| Operator instructions | `deployment/container/README.md`, `docs/OPERATIONS.md` | `T3.2` | `V-4`; rollout waits for Phase 5. |
| Generated-SQL regression | `tests/strategies/test_classifier_prelimit_integration.py` | `T3.3` | `V-3`; English record returned from translated term. |
| Measured test-deployment result | Execution results in this task plan | `T3.3` | `V-5`, `V-6` record elapsed time, 50-query shape and restart reuse. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Validate opt-in and publish property | Done | Phase 3 complete | `T1.1` and `T1.2` verified; runtime entity config stays off. |
| 2. Batch translation and merge candidates | Done | Area 1; Phase 3 translator | `T2.1`–`T2.3` verified, including the generated-SQL case. |
| 3. Persist and validate deployment | Done | Areas 1 and 2 | `T3.1`–`T3.3` verified, including the sync helper dry run and container replacement. |

## Execution Evidence

Results from 2026-12-30:

- `V-1`: `.venv/bin/python -B -m pytest -p no:cacheprovider tests/test_reconcile.py tests/strategies/test_configured_classifier.py tests/configuration/test_setup.py tests/test_metadata.py -m 'not integration and not manual and not debug' -q -o addopts=''` — 119 passed. These include the second configured type, a 50-label batch, original/translated score and limit rules, and database hint failures and timeouts.
- `V-2`: `.venv/bin/python -B -m pytest -p no:cacheprovider tests/api/test_router.py tests/llm/test_translation_service.py -m 'not integration and not manual and not debug'` — 77 passed, one failed. The failure is the pre-existing `TestMetaEndpoint::test_meta_endpoint_publishes_approved_classifiers` registry-initialization failure described in the baseline. Adding `-k 'not test_meta_endpoint_publishes_approved_classifiers' -q -o addopts=''` gives 77 passed, one deselected. The translation HTTP contract tests pass.
- `V-3`: `CLASSIFIER_SQL_INTEGRATION=1 .venv/bin/python -B -m pytest -p no:cacheprovider tests/strategies/test_classifier_prelimit_integration.py -q -o addopts=''` — 15 passed, no skips. The new API test uses the real generated `authority.fuzzy_feature_type` function with a fake translation provider. All disposable containers were removed.
- `V-4`: passed. `bash -n deployment/scripts/sync-to-deploy` and `podman-compose -f deployment/container/podman-compose.yml config` passed. Both rsync option sets preserved cache contents while deleting an obsolete scratch file. Two rootless `--userns keep-id` containers wrote and reread the same mounted cache; they and their scratch directories were removed. The documentation, example settings and compose mount were checked against the implementation. A YAML check confirmed that no tracked runtime entity opts in.
- The user ran `make -f deployment/container/Makefile setup DEPLOY_DIR="$target"` and `deployment/scripts/sync-to-deploy "$(id -un)" --remote-dir "$(basename "$target")" --dry-run` against `/data/roger/authority-phase4.f8CJNU`. The dry run reported that it would delete `obsolete`, did not list the cache for deletion, and reported that all four configuration files matched. A subsequent read-only check confirmed that the cache remained writable and both the cache sentinel and `obsolete` file were unchanged. The user's scratch directory remains for cleanup.
- An additional `shellcheck deployment/scripts/sync-to-deploy` reports existing `SC1007` warnings on unchanged lines 5–7.
- `V-5`: passed after the user separately approved the Phase 4 plain-HTTP model connection. The command `PYTHONPATH=. .venv/bin/python -B /data/roger/.copilot/session-state/2a6d570a-fe8d-4cb3-abc5-cd37ba0986ab/files/phase4_live_validate.py` ran a temporary harness against a disposable PostgreSQL 18 database, a rootless Authority service container and an empty mounted cache; the harness was removed after cleanup. The database contained the 156 feature types restored from the previously approved snapshot and the tracked generated search function. The service used the local staging image with the current uncommitted application code mounted read-only. The Phase 1 CSV checksum matched; the same 50 distinct labels were sent with hints to the loaded `Mistral-5-Nano-Preview` model. The first POST returned HTTP 200 in **11.213 seconds**, with 50 result keys, one model-list request, one completion and no missing query IDs. The model was loaded before and after the check. Cold-load latency remains unverified.
- `V-6`: passed in the same isolated run. After replacing the service container and retaining its mounted cache, the identical POST returned HTTP 200 and 50 keys with identical translation objects, one additional model-list request and **zero additional completions**. A loopback-only counting proxy recorded the model requests. The two containers, proxy, cache and private temporary files were removed.
- Before the successful `V-5`/`V-6` run, one setup attempt timed out while checking model availability. It sent no translation request and removed its disposable database and private files before the successful retry.
- `V-7`: the planned Ruff and Black checks, also including `tests/strategies/test_classifier_prelimit_integration.py`, passed for all 12 changed Python files. `.venv/bin/python -B -m pytest -p no:cacheprovider tests/test_reconcile.py tests/api/test_router.py tests/test_metadata.py tests/strategies/test_configured_classifier.py tests/configuration/test_setup.py tests/llm/test_translation_service.py -m 'not integration and not manual and not debug' -q -o addopts=''` — 197 passed. This combined ordering initializes the registry, so it does not remove the independently reproduced `V-2` baseline failure.

All `PH4-AC-*` criteria and tasks have supporting results. The independently reproduced `V-2` metadata failure is a documented pre-existing baseline failure.

## Definition Of Done

* [x] Every `PH4-AC-*` criterion has passing task and validation evidence, including the strict **< 30.0 s** warm-model request and container replacement.
* [x] Every area and deliverable is complete; `VM-7`, `VM-8` and `VM-9` have recorded results, not skips presented as passes.
* [x] Existing untranslated JSON, matching, ambiguity, context and interactive behavior pass regressions; the known pre-existing metadata test failure is resolved or clearly distinguished without weakening the test.
* [x] Marked type configuration, published properties, response models, runtime bundle and operator documentation agree; reviewer-facing translation remains off until Phase 5.
* [x] Ruff, Black and relevant tests pass, with any unrelated baseline failures reported separately.
* [x] Stop and report evidence if implementation finds repository behavior that conflicts with this plan or the approved proposal. Do not choose a replacement design or widen the phase without a decision.

## Risks And Open Questions

- The Phase 1 loaded-model check timed sequential searches on one machine, not the deployed API with its actual network and database. `V-5` must measure the complete request; a failure to meet 30 seconds requires a new decision about performance or client timeout, not an unplanned search redesign.
- Hint reads and model discovery must share the 15-second budget. A database failure while fetching hints is not an LLM outage and must not be reported as `503` for translation.
- The baseline metadata test fails on the current clean commit even when run alone. Keep it visible during execution and distinguish its registry setup from any new metadata regression.
