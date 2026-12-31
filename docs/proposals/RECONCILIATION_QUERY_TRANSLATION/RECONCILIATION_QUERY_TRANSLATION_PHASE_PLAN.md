# Translate Query Labels Before Reconciliation Matching: Phase Plan

Source: [Translate Query Labels Before Reconciliation Matching](RECONCILIATION_QUERY_TRANSLATION.md), approved 2026-12-26.

## Summary

Deliver query translation in five phases: measure the deployment model, evaluate translation on `feature_type`, build the translation service, connect it to `POST /reconcile`, and show translated results in Shape Shifter.

Phase 1 measured the loaded model. Phase 2 waits for the manual feature type decisions. Phases 3 to 5 can proceed without waiting for the evaluation and regardless of its results.

## Problem

Swedish and German labels rarely match SEAD's English labels, and the existing translation code is unused and unsuitable as written. The evaluation can identify suggestions that need improvement. Turning the feature on before Shape Shifter shows where a candidate came from would hide the reason for its lower score.

## Scope

This plan covers the work in the proposal's delivery steps 1 to 4: measurement, evaluation, the Authority Service changes, and the Shape Shifter display. Phase 5 changes the `sead_shape_shifter` repository; the other phases change this one.

It does not cover:

- the source language setting per target field in Shape Shifter (step 5, optional follow-up)
- enabling German, which first needs its own evaluation on a German dataset
- translation through the Ollama provider, which first needs a fix to what that provider returns
- the proposal's Non-Goals

## Current Position

Checked in source on 2026-12-26:

- `reconcile_queries` handles one query at a time and calls no translation code. Response models have no translation fields.
- `TranslationService` and `TranslationCache` exist with the defects listed in the proposal.
- The `openai` provider uses the configured model name as it is and sets no timeout.
- `feature_type` is a `simple` type without published properties. Startup validation rejects a `simple` or `lookup` type that declares `properties`.
- The container mounts only the config and log directories, so cached translations would not survive replacing the container.
- Shape Shifter keeps a fixed set of candidate fields in its API model, domain model, candidate cache and frontend type. The cache stores one row per candidate, so a value without candidates has no row that could hold its search terms.
- The Strucke project's reconciliation file (`data/projects/Strucke_zenodo_v3_MS/` in the local Shape Shifter checkout) has no `feature_type` decisions. Decisions may exist elsewhere.

Phase 1 confirmed a 15-second translation limit with the model loaded and recorded the model names. First-request latency after a fresh load remains unverified. It is not yet known when or in what format the manual decisions will arrive.

On 2026-12-30, Phase 4's implementation and validation record were committed on the feature branch. Its disposable test deployment was removed after validation and must be recreated for `VM-11`; translation remains off in the checked-in runtime entity configuration.

## Phase Plan

### Phase 1: Measure the Deployment Model

**Goal**

Find out whether translation and searches for 50 labels fit within Shape Shifter's 30-second timeout.

**Focus**

- Time one translation request for 50 distinct Swedish labels, with and without SEAD label hints, both with the model loaded and just after it loads.
- Time the original and term searches for the same labels, up to 200 searches run one after another.
- Compare the model name in the server's model list with the name in its responses.
- Set the starting time limit for translation from these results.

**Depends On**

- Access to the deployment model server, including a way to load the model afresh, and to a SEAD database with the generated `feature_type` search function.

**Outputs**

- Recorded timings and model names.
- A confirmed or adjusted translation time limit, used in Phases 3 and 4.
- A draft batch prompt, used in Phase 2.

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-6`) Translation and search times for 50 labels are recorded for every case under Focus. With the model loaded, their sum is below 30 seconds with label hints.
- `PH1-AC-2` (from `P-AC-6`) A translation time limit is chosen that leaves enough of the 30 seconds for the measured searches.
- `PH1-AC-3` (from `P-AC-10`) The listed model name and the response model name are recorded.

**Validation Milestones**

- `VM-1` The measurement record contains all timings, the number of terms and searches, and the resulting time limit (`PH1-AC-1`, `PH1-AC-2`).
- `VM-2` The measurement record contains both model names as the server returned them (`PH1-AC-3`).

**Task-Plan Handoff**

- Use the proposal's Translation, Default Model and Delivery Order sections. The time limit starts at 15 seconds and includes the model list and any retry.
- Measure only; do not change the service's reconciliation behavior.
- If the total does not fit in 30 seconds, stop and return to the proposal. The options, such as running searches in parallel or raising the client timeout, are not decided there.

**Readiness**

Ready for a task plan.

### Phase 2: Evaluate Translation on `feature_type`

**Goal**

Measure how often translated search terms find the right feature type and use the results to guide tuning.

**Focus**

- Obtain the manual Strucke decisions as source value and SEAD feature type ID, or "new".
- Run the three comparisons from the proposal: without translation, with translation, and with translation and label hints.
- Use the existing search function and the proposal's merge and score rules, outside the service API.
- If results fall below a benchmark, record them and consider changes to the prompt, label hints or model.

**Depends On**

- Phase 1's draft prompt and confirmed timings.
- Enough manual decisions: at least 100 distinct values with an existing feature type, of which at least 30 are outside the 100 most frequent values.

**Outputs**

- An evaluation report comparing the results with the benchmarks and reporting the additional figures the proposal asks for.
- The prompt, label hint setting and model used, plus any suggested changes for Phase 3.
- A repeatable evaluation that can later be run on a German sample.

**Acceptance Criteria**

- `PH2-AC-1` (from `P-AC-9`) The sample meets both minimum sizes, counting each distinct value once.
- `PH2-AC-2` (from `P-AC-9`) Report the hit rate among the first three candidates with translation and label hints against the benchmarks: 70% overall, 50% outside the 100 most frequent values, and an overall gain of 20 percentage points over the run without translation.
- `PH2-AC-3` (from `P-AC-9`) The report also gives the hit rate among the first five candidates, the values marked as new that get a candidate through a term equal to its label, the values with `match: true` on a record the manual decision did not choose, and both model names.

**Validation Milestones**

- `VM-3` The sample counts are checked against the exported decisions (`PH2-AC-1`).
- `VM-4` The report shows all three runs on the same sample, the results against each benchmark and the additional figures (`PH2-AC-2`, `PH2-AC-3`).

**Task-Plan Handoff**

- Use `P-AC-9` and the proposal's Evaluation and Matching sections. The benchmarks are fixed and are not adjusted to fit the result; they do not gate service implementation.
- Blocking question: when will the manual decisions reach the sample size, and how are they exported?
- If the model changes, repeat the Phase 1 measurements for the new model.

**Readiness**

Requires the answer to the blocking question about the manual decisions.

### Phase 3: Build the Translation Service

**Goal**

Turn a batch of labels into cached English search terms, with clear results for each kind of failure.

**Focus**

- Rewrite `TranslationService` around one batch request per entity type and source language, starting with the Phase 1 prompt and label hints.
- Ask once more for labels without usable terms, within one shared time limit and with the client library's own retries turned off.
- Report "LLM unavailable" and "no usable terms for this label" as separate outcomes.
- Resolve the model name `default` in the `openai` provider and keep the name for the whole service process.
- Extend the cache key as the proposal specifies.

**Depends On**

- Phase 1's draft prompt and time limit.

**Outputs**

- A translation component that Phase 4 can call, not yet used by any endpoint.

**Acceptance Criteria**

- `PH3-AC-1` (from `P-AC-6`) 50 uncached labels of one type and language cause one LLM request when all get usable terms, and at most two otherwise.
- `PH3-AC-2` (from `P-AC-7`) A new service process with the same cache directory and model returns the same terms without a completion request. A change to any part of the cache key causes a new translation.
- `PH3-AC-3` (from `P-AC-10`) `default` resolves to the first listed model, is read once per process, and is never used in requests or cache keys. A response that names another model only causes a logged warning.
- `PH3-AC-4` (from `P-AC-5`) An unreachable server, a server error, an exceeded time limit, or an empty or unreadable model list is reported as "LLM unavailable".
- `PH3-AC-5` (from `P-AC-11`) Labels without usable terms after the retry, or whose retry fails, are reported by label. Usable translations from the same batch are returned and cached.

**Validation Milestones**

- `VM-5` Unit tests with a fake LLM provider confirm request counts, retry, time limit and both failure outcomes (`PH3-AC-1`, `PH3-AC-4`, `PH3-AC-5`).
- `VM-6` Unit tests confirm cache reuse in a new process, cache key changes and model name resolution (`PH3-AC-2`, `PH3-AC-3`).

**Task-Plan Handoff**

- Use the proposal's Translation, Default Model, and Cache And Failures sections.
- The provider change also reaches the other LLM features that use the `openai` provider. Their behavior with a fixed model name must not change, and only translation turns off client retries.
- The LLM returns search terms only, never record IDs.

**Readiness**

Ready for a task plan using Phase 1's draft prompt and confirmed warm-model time limit. Phase 2 results can guide later tuning.

### Phase 4: Add Translation to Reconciliation

**Goal**

Return translated suggestions from `POST /reconcile` for types that enable translation, without changing any other result.

**Focus**

- Read the per-type translation settings, publish `source_language` for enabled types only, and validate the settings at startup.
- Collect the labels of a request before searching, then search with the original label and each term, and merge by record ID.
- Apply the score reduction, match rules and result limit from the proposal.
- Add `translation` and `matched_term` to the response, and map failures to `422`, `503` or an omitted query.
- Provide a writable cache volume and the LLM settings in the container deployment, and document them.

**Depends On**

- Phase 3's translation component.

**Outputs**

- A tested API with translation for Swedish `feature_type` labels, available in a test environment for Phase 5.
- Deployment settings and documentation, with translation still off for reviewers.

**Acceptance Criteria**

- `PH4-AC-1` (from `P-AC-1`) Queries without `source_language`, or with `en`, give the same results as before and make no LLM request.
- `PH4-AC-2` (from `P-AC-2`, `P-AC-3`, `P-AC-13`) A record found only through a term has `matched_term` and `match: false`. Every match found without translation is still returned as a match for the same `limit`. A score that comes from a term is below `auto_accept_threshold`, and no such candidate ranks above a match.
- `PH4-AC-3` (from `P-AC-4`) Every translated query result lists source language, target language and terms, also when it has no candidates.
- `PH4-AC-4` (from `P-AC-5`, `P-AC-11`) An unavailable LLM gives `503` without candidates when the request needs it. Labels without usable terms remove only their own queries from the response. A source language that the type does not list gives `422`.
- `PH4-AC-5` (from `P-AC-6`) With the deployment model loaded, a request with 50 uncached labels completes within 30 seconds.
- `PH4-AC-6` (from `P-AC-7`) In the container deployment, cached terms are reused after the container is replaced.
- `PH4-AC-7` (from `P-AC-8`) A second `simple` or `lookup` type is enabled in a test by configuration alone.

**Validation Milestones**

- `VM-7` Existing reconciliation tests pass, and unit tests confirm the merge, score, match, response and failure rules (`PH4-AC-1` to `PH4-AC-4`, `PH4-AC-7`).
- `VM-8` A database test confirms translated matching against the generated `feature_type` search function (`PH4-AC-2`).
- `VM-9` A timed request against the deployment model and a container replacement confirm the time and cache results (`PH4-AC-5`, `PH4-AC-6`).

**Task-Plan Handoff**

- Use the proposal's Request, Configuration, Matching, Response, and Cache And Failures sections.
- Keep `find_candidates` and the `label_ambiguous` and `context_match` rules unchanged.
- `ConfiguredClassifierStrategy.as_candidates` treats a type with any published property as scoped, and startup validation rejects declared `properties`. Publishing `source_language` must work with both without changing unscoped types.
- Support the source-language codes `sv` and `de`. Do not enable German before its separate evaluation.
- List only `sv` for `feature_type`. The proposal's configuration example also lists `de`, but its validation section requires a German evaluation first.

**Readiness**

Phase 4 is complete. Its [task plan](RECONCILIATION_QUERY_TRANSLATION_PHASE_4_TASK_PLAN.md#execution-evidence) records the implementation and validation results.

### Phase 5: Show Translated Results in Shape Shifter

**Goal**

Let reviewers see which candidates came from a translated term, then turn translation on for them.

**Focus**

- Keep `matched_term` from the service response through the candidate cache to the review page.
- Show the search terms for each translated value, also when it has no candidates.
- Confirm that a project can send the source language by mapping `source_language` to a column.
- Enable translation for `feature_type` in the deployed service after the Shape Shifter release is in place.

**Depends On**

- Phase 4's response fields and test environment.

**Outputs**

- A Shape Shifter release that shows translated results.
- Translation in use for Swedish `feature_type` labels.

**Acceptance Criteria**

- `PH5-AC-1` (from `P-AC-12`) A reviewer can see which candidates were found through a translated term, and which term, both after a search and after reopening the project.
- `PH5-AC-2` (from `P-AC-4`, `P-AC-12`) A reviewer can see the search terms of a translated value that has no candidates.
- `PH5-AC-3` (from `P-AC-11`) A query left out by the service appears as an error on its row, and the other rows keep their candidates.
- `PH5-AC-4` (from `P-AC-1`, `P-AC-12`) Projects without a `source_language` mapping behave as before. Translation is enabled in the deployed service only after the release that meets `PH5-AC-1`.

**Validation Milestones**

- `VM-10` Backend and frontend tests confirm that the term and search terms are kept, reloaded and shown, and that untranslated results are unchanged (`PH5-AC-1`, `PH5-AC-2`, `PH5-AC-4`).
- `VM-11` A search with Swedish labels from a test project, against the Phase 4 service, shows translated candidates, a value without candidates and an omitted query correctly (`PH5-AC-1` to `PH5-AC-3`).
- `VM-12` The deployment record shows the Shape Shifter release before translation is enabled (`PH5-AC-4`).

**Task-Plan Handoff**

- Use `P-AC-12`, the proposal's Response section and its release constraint. Follow the `sead_shape_shifter` repository's instructions.
- The task plan must choose where to store search terms for values without candidates, because the candidate cache has no row for them. Cache files written before the change must not cause errors.
- The task plan describes Phase 4 as uncommitted at planning time; that work is now in feature-branch commit `de5f2d7`.
- Fallback: remove the type's translation setting. Projects that map `source_language` must then remove the mapping, because Shape Shifter rejects properties that the service does not publish.

**Readiness**

Ready for a task plan. Phase 4's response fields and test deployment have been validated; recreate the disposable test environment before `VM-11`. The [Phase 5 task plan](RECONCILIATION_QUERY_TRANSLATION_PHASE_5_TASK_PLAN.md) is available.

## Cross-Phase Rules

- Service implementation does not wait for Phase 2 or depend on its results.
- Do not let reviewers use translated results before Phase 5 is released.
- Never return untranslated results in place of a failed translation.
- Repeat the evaluation when the model, prompt or label hint setting changes after Phase 2.
- Merge the service changes with translation off by default for every type. Queries without `source_language` must behave as they do today at every step.

## Validation Strategy

| Level | Phases | Expected result |
|---|---|---|
| Measurement on the deployment model | 1, 4 | 50 labels complete within 30 seconds with the model loaded |
| Evaluation against manual decisions | 2 | Results are compared with all three benchmarks on a large enough sample |
| Unit tests with a fake LLM provider | 3, 4 | Request counts, cache, merge rules and failures follow the proposal |
| Database test | 4 | Translated terms find records through the generated search function |
| Shape Shifter tests and a search against the test service | 5 | Reviewers see the matched term and search terms |

Every proposal criterion is covered: `P-AC-1` in Phases 4 and 5; `P-AC-2`, `P-AC-3`, `P-AC-8` and `P-AC-13` in Phase 4; `P-AC-4` in Phases 4 and 5; `P-AC-5` and `P-AC-7` in Phases 3 and 4; `P-AC-6` in Phases 1, 3 and 4; `P-AC-9` in Phase 2; `P-AC-10` in Phases 1 and 3; `P-AC-11` in Phases 3 to 5; `P-AC-12` in Phase 5.

## Final Recommendation

Implement the Phase 5 task plan and release its review display before enabling translation. In parallel, agree with Mattias S on when the manual decisions will be large enough for Phase 2 and how they are exported.
