# Reconciliation Query Translation, Phase 3: Build the Translation Service

## Phase Summary

**Readiness: Validated for execution.** Build a batch translation component that Phase 4 can call for English search terms. The [approved proposal](RECONCILIATION_QUERY_TRANSLATION.md) and [Phase 3](RECONCILIATION_QUERY_TRANSLATION_PHASE_PLAN.md#phase-3-build-the-translation-service) do not require Phase 2 results or manual Strucke decisions before implementation.

Start with the [Phase 1 prompt](RECONCILIATION_QUERY_TRANSLATION_FEATURE_TYPE_PROMPT.txt) and label hints for Swedish `feature_type`. The [measurement record](RECONCILIATION_QUERY_TRANSLATION_PHASE_1_MEASUREMENTS.md) confirms a 15-second translation limit with the model loaded. The separate confirmation run took 10.68 seconds including sequential searches. First-request latency after a fresh load is unverified, and timing the deployed endpoint belongs to Phase 4. Use the model selected by configuration, not the model ID observed in Phase 1.

1. [x] `PH3-AC-1` (from `P-AC-6`): 50 uncached labels of one type and language cause one completion request when all get usable terms and at most two otherwise. Model discovery is a separate request under the same deadline.
2. [x] `PH3-AC-2` (from `P-AC-7`): A new process with the same cache directory and model returns the same terms with no completion request. Changing any part of the cache key requires a new translation.
3. [x] `PH3-AC-3` (from `P-AC-10`): `default` selects the first listed model once per process. Requests and cache keys use that listed ID; a different completion model ID only causes a warning.
4. [x] `PH3-AC-4` (from `P-AC-5`): An unreachable server, server error, expired initial deadline, or empty or unreadable model list is reported as LLM unavailable.
5. [x] `PH3-AC-5` (from `P-AC-11`): After one retry, report each label that still has no terms, including when the retry itself fails or runs out of time. Return and cache usable terms from the batch.

## Repository Findings

**Repository basis:** Authority Service `feat/reconciliation-query-translation` at `3fda2dc`, inspected 2026-12-30. The worktree was clean before this plan.

| Source | Finding | Planning implication |
|---|---|---|
| `src/llm/translation/translation.py::TranslationService` and `src/llm/translation/__init__.py` | The exported prototype translates one string, reads the wrong prompt key and returns the original on failure. The prototype methods have no runtime callers. | Replace the prototype with a typed batch contract and update its tests. The batch takes a declared language and does not detect it. |
| `src/llm/translation/cache.py::TranslationCache` | The cache keeps one string in memory and in a JSON file keyed by label and target language. | Persist term lists under a new key format. The old entries lack the context needed for safe reuse. |
| `src/llm/providers/openai.py::OpenAIProvider` and `src/strategies/llm/llm_strategy.py::LLMReconciliationStrategy` | The strategy creates providers through `Providers`. The OpenAI client uses the configured model literally, returns text and leaves SDK retries and timeouts at their defaults. | Share lazy model discovery across OpenAI provider instances; preserve the fixed-model completion path used by existing strategies. The installed SDK supports `with_options(timeout=..., max_retries=...)`. |
| `src/scripts/measure_reconciliation_translation.py::_translate` and `_read_terms` | The benchmark builds a JSON payload keyed by query ID, optionally adds `sead_labels`, and tries only missing keys under one `asyncio.timeout_at` deadline. | Use the same prompt and payload conventions in production without importing the measurement CLI into the service or changing the benchmark. |
| `config/config.yml` and `config/prompts.yml::translation` | The runtime config includes the prompt file; the old translation prompt asks for line-by-line output. OpenAI settings use `OPENAI_MODEL` and non-streaming completions with temperature 0.1 and 4096 tokens. | Replace the unused prompt with the measured JSON format generalized for the declared languages and context. Keep the existing deployment and provider settings. |

## Scope

- **In scope:** The `openai` provider's model resolution, batch translation and its deadline, term caching, and focused offline tests.
- **Out of scope:** Changes to reconciliation endpoints, strategies, ranking, response models, or entity opt-in; production configuration rollout and cache volume mounting; live timing, Phase 2 evaluation, Ollama translation and Shape Shifter. Nothing calls the new translation component from the API in this phase.

## Work Breakdown

### Area 1: Resolve the OpenAI model and bound translation calls

**Objective:** Use the same model ID for discovery, completions and caching without changing fixed-model callers.

* [x] `T1.1` **Resolve `default` on first use.**
  * **Target:** `src/llm/providers/openai.py::OpenAIProvider`; shared unavailable error in `src/llm/providers/provider.py`; `tests/llm/providers/test_openai.py`.
  * **Implementation:** Add an async model resolver used by both normal and translation completions. A configured fixed ID bypasses the list. For `default`, cache the first usable listed ID in process memory for the configured endpoint and coordinate simultaneous first callers so only one successful list request runs. Validate the first entry itself; a bad first entry does not fall through to the next model. Report known SDK, timeout and invalid-list failures explicitly; do not cache an error. When a completion reports a different model ID, warn with both IDs and keep using the listed ID.
  * **Validation:** `V-1`.
* [x] `T1.2` **Bound translation-only transport calls.**
  * **Target:** `OpenAIProvider` and `tests/llm/providers/test_openai.py`.
  * **Implementation:** Add a typed translation completion method that takes the resolved ID, instructions, JSON payload, completion options and the caller's absolute monotonic deadline. When translation initiates model discovery or completion, use the SDK client with `max_retries=0` and a timeout no greater than the time remaining. Enforce the absolute deadline across lock waits and SDK calls with `asyncio.timeout_at`; do not launch a call after expiry. A successful response without text is an unusable answer, distinct from a transport failure. Preserve the existing `complete()` return type, option handling and SDK defaults for fixed-model callers; do not pass transport options into the chat payload. Keep credentials, raw labels and raw completions out of failure logs.
  * **Validation:** `V-1`, `V-3`.

**Completion evidence:** Concurrent callers share the listed ID, mismatched response IDs do not change it, and fixed-model requests keep their existing options without listing models.

### Area 2: Translate and cache one batch

**Objective:** Return usable terms and the labels that still need terms, within the caller's translation deadline.

**Dependencies:** Area 1's resolved model ID and translation transport. Cache work can start independently.

* [x] `T2.1` **Persist term lists under the full translation key.**
  * **Target:** `src/llm/translation/cache.py::TranslationCache` and `tests/llm/test_translation_cache.py`.
  * **Implementation:** Build a versioned key from an unambiguous serialization of the original label, source and target languages, entity type, rendered instructions (including context), resolved model ID, effective hint list (distinguish off from on), and the completion options that affect output. Use the same hint ordering for the request and key. Store only usable ordered term lists; update the in-memory entry after an atomic file write and allow a fresh process to load it. Treat legacy or invalid records as misses, logging malformed entries. Surface local write failures without reporting them as LLM failures. Keep the existing directory argument so tests and Phase 4 can choose the location independently.
  * **Validation:** `V-2`.
* [x] `T2.2` **Implement the batch input, prompt and result.**
  * **Target:** `src/llm/translation/translation.py::TranslationService`, `src/llm/translation/__init__.py`, `config/prompts.yml::translation`, and `tests/llm/test_translation_service.py`.
  * **Implementation:** Inject the cache and a typed provider interface for model resolution and translation completion. Add `translate_batch` for one entity type and source language, taking labels, type context, optional vocabulary hints and a caller-supplied absolute deadline. Resolve target language from `llm.translation_target_lang` (`en`) and use the non-streaming OpenAI completion settings. Return a typed result with target language, ordered terms by original label, and the original labels without usable terms. Deduplicate identical labels for work, preserve the original labels in the result, and skip completion entirely for an empty batch or a cache-only batch. Resolve `default` before cache reads when the batch is nonempty.
  * **Prompt:** Read `llm.prompts.translation`. Use Phase 1's instructions with the supplied languages and context; send the `labels` mapping and optional `sead_labels` as JSON data, not instructions. Assign stable request keys to uncached labels and keep those keys on retry. Only accept entries for requested keys. Trim and retain one to three nonblank string terms in order, as in the measurement script. Do not interpret IDs, extra JSON fields or invalid terms as matches. Replace the unused single-label and detection methods and their tests; do not change other prompt keys.
  * **Validation:** `V-2`, `V-3`.
* [x] `T2.3` **Share the deadline and separate initial failure from retry failure.**
  * **Target:** `TranslationService`, `config/config.yml::llm`, and `tests/llm/test_translation_service.py`.
  * **Implementation:** Add `llm.translation_timeout_seconds` with a positive finite default of 15, and expose a helper to create one deadline per reconciliation request. Phase 4 will start it before retrieving hints and pass it to every batch; this phase does not fetch hints or start a new budget per batch. If discovery or the first completion fails or exceeds the deadline, raise the typed LLM-unavailable error. After an answered first completion, cache usable terms and retry only labels with no usable output, at most once and only within the time remaining. Treat invalid JSON as an answered completion with no usable terms. If the retry fails, expires, or has invalid or absent entries, report those labels and keep the successes. Do not return original text in place of a translation, and let caller cancellation propagate.
  * **Validation:** `V-3`, `V-4`.

**Completion evidence:** One 50-label batch yields exactly one completion on full success. A partial batch retries only the missing keys and preserves its successful terms even if the retry fails. A new process reuses the saved terms.

## Acceptance-Criteria Coverage

| Phase criterion / proposal criterion | Task IDs | Validation | Expected result |
|---|---|---|---|
| `PH3-AC-1` / `P-AC-6` | `T1.2`, `T2.2`, `T2.3` | `V-1`, `V-3` (`VM-5`) | One or two completions for 50 distinct misses, and no completion for a warm cache. One deadline covers both attempts. |
| `PH3-AC-2` / `P-AC-7` | `T2.1`, `T2.2` | `V-2`, `V-3` (`VM-6`) | A fresh process reuses terms, and each key change causes a cache miss and a new completion. |
| `PH3-AC-3` / `P-AC-10` | `T1.1`, `T2.1`, `T2.2` | `V-1`, `V-2` (`VM-6`) | One discovery for concurrent default callers; first listed ID is used for both requests and cache lookup after restart. |
| `PH3-AC-4` / `P-AC-5` | `T1.1`, `T1.2`, `T2.3` | `V-1`, `V-3` (`VM-5`) | Discovery and initial server or timeout failures reach the caller as LLM unavailable. |
| `PH3-AC-5` / `P-AC-11` | `T2.1`–`T2.3` | `V-2`, `V-3` (`VM-5`) | The output identifies each unresolved label without discarding valid terms or caching a failed label. |

## Validation And Testing

Use the local `.venv` from the Authority Service root. Fake the SDK or provider and use `tmp_path` for cache directories. No live model or database is needed.

| ID | Check and target | Expected result | Baseline |
|---|---|---|---|
| `V-1` | `tests/llm/providers/test_openai.py`: fake SDK responses with two models, concurrent provider instances, differing completion ID, empty/malformed lists, SDK error and an exhausted deadline. Exercise fixed-model `complete` and the translation-only SDK options. | One list call for the concurrent default instances, first ID in completions, warning on mismatch, and classified discovery failures. No SDK call after deadline expiry. Fixed callers keep old options and skip model discovery. | Existing constructor test passed; new cases not run. |
| `V-2` | `tests/llm/test_translation_cache.py` and `tests/llm/test_translation_service.py`: write a batch in one Python process and read it in a second process using the same `tmp_path` and a fake that fails on any completion. Parameterize single-field key changes and include an invalid and a legacy cache record. | Same ordered terms with no completion after restart. Each changed component requires a new translation. The listed ID, not `default` or the differing response ID, controls reuse. Invalid and legacy entries cannot supply terms. | Existing file-cache tests passed; restart and new key cases not run. |
| `V-3` | `tests/llm/test_translation_service.py`: fake provider with 50 uncached labels, a mix of cache hits and duplicates, partial or invalid JSON, failed retry, an initial timeout and a retry timeout. Use a blocked fake await and a short absolute deadline to test expiry without a live model. | One completion if complete, at most two otherwise, only missing keys retried and one deadline shared. Initial failures raise the unavailable error. Retry failures preserve and cache successes; missing labels do not get cached. | Existing prototype tests passed; batch cases not run. |
| `V-4` | Run the regression and lint commands below. In `tests/llm/test_translation_service.py`, exercise the 15-second default, an explicit override and rejection of nonpositive or nonfinite settings. | Existing reconciliation, other LLM providers and the Phase 1 benchmark keep working; changed Python files pass lint and format checks. | 129 passed, 2 existing Ollama typed-response skips. Ruff and Black check passed. The new setting cases were not run. |

```bash
.venv/bin/python -B -m pytest -p no:cacheprovider tests/llm tests/strategies/llm tests/test_reconcile.py tests/test_measure_reconciliation_translation.py -m 'not integration and not manual and not debug'
.venv/bin/ruff check src/llm/providers/openai.py src/llm/providers/provider.py src/llm/translation tests/llm
.venv/bin/black --check src/llm/providers/openai.py src/llm/providers/provider.py src/llm/translation tests/llm
```

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| OpenAI model resolution and bounded translation calls | `src/llm/providers/openai.py`, `src/llm/providers/provider.py`, `tests/llm/providers/test_openai.py` | `T1.1`, `T1.2` | `V-1` passes with a fake SDK. |
| Replacement cache and batch component | `src/llm/translation/cache.py`, `src/llm/translation/translation.py`, `src/llm/translation/__init__.py`, `tests/llm/test_translation_cache.py`, `tests/llm/test_translation_service.py` | `T2.1`, `T2.2`, `T2.3` | `V-2` and `V-3` verify persistence, outcomes and request counts. |
| Runtime prompt and time limit, without endpoint activation | `config/prompts.yml`, `config/config.yml` | `T2.2`, `T2.3` | The batch uses the configured prompt and limit; no entity or deployment change. |
| Phase 4 handoff and validation results | This task plan | `T1.1`, `T1.2`, `T2.1`–`T2.3` | Record the implemented call and result types, error handling, cache directory argument and exact test results. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Resolve the OpenAI model and bound translation calls | Done | None | Fake SDK tests passed in `V-1`. |
| 2. Translate and cache one batch | Done | Area 1 for the batch; cache independent | `V-2` and `V-3` passed, including a two-process cache check. |

### Execution Results

- `V-1`–`V-3`: `.venv/bin/python -B -m pytest -p no:cacheprovider tests/llm/providers/test_openai.py tests/llm/test_translation_cache.py tests/llm/test_translation_service.py` — **84 passed**. The tests cover all five Phase 3 criteria, including one or two completions for 50 labels, each cache-key input, restart reuse, model discovery, deadline expiry and retry failures.
- `V-4`: `.venv/bin/python -B -m pytest -p no:cacheprovider tests/llm tests/strategies/llm tests/test_reconcile.py tests/test_measure_reconciliation_translation.py -m 'not integration and not manual and not debug'` — **162 passed, 2 skipped**. The two Ollama typed-response skips are unchanged from the 129-passed baseline; the count also reflects replacement of the prototype tests.
- `V-4`: `.venv/bin/ruff check src/llm/providers/openai.py src/llm/providers/provider.py src/llm/translation tests/llm` — **passed**.
- `V-4`: `.venv/bin/black --check src/llm/providers/openai.py src/llm/providers/provider.py src/llm/translation tests/llm` — **passed**.

### Phase 4 Handoff

- Create `TranslationService(provider, TranslationCache(cache_dir))` with an `OpenAIProvider`. Call `create_translation_deadline()` once before reading hints, and pass that same deadline to every `translate_batch(labels, entity_type=..., source_language=..., context=..., hints=..., deadline=...)` call for the request. Pass `None` for hints when they are off.
- `TranslationResult` returns `target_language`, `terms_by_label` and `missing_labels`. An initial LLM failure raises `LLMUnavailableError` from `src.llm.providers.provider`; after an answered first completion, retry failures leave only the missing labels in `missing_labels`. Local cache write errors remain local errors, and caller cancellation propagates.
- Choose a persistent writable cache directory in Phase 4. The 15-second default was measured only with the model loaded; first-request latency after a fresh load remains unverified. Time the deployed endpoint in Phase 4.

## Definition Of Done

* [x] All five phase criteria have results tied to `V-1` through `V-4`, including request counts, restart reuse and both failure outcomes.
* [x] Existing fixed-model callers and untranslated reconciliation pass the regression checks. No endpoints call the component and no entity opts in.
* [x] Record the Phase 4 handoff, including one shared deadline across batches and hint reads, the first-request timing limitation, and the distinction between an unavailable LLM and labels with no terms.
* [x] If the verified repository or proposal differs during implementation, stop and report the discrepancy rather than changing the agreed scope or failure behavior.
