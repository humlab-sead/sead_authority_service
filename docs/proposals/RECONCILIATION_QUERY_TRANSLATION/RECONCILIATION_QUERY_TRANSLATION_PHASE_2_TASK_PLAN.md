# Reconciliation Query Translation, Phase 2: Evaluate Translation on `feature_type`

## Phase Summary

**Readiness: Blocked.** The [approved proposal](RECONCILIATION_QUERY_TRANSLATION.md) and [Phase 2](RECONCILIATION_QUERY_TRANSLATION_PHASE_PLAN.md#phase-2-evaluate-translation-on-feature_type) require manual Strucke decisions. Confirm when enough decisions will be available and how to export each source value with its SEAD feature type ID or an explicit `new` decision. The local project mapping has no entries for this field and does not establish whether decisions exist elsewhere.

The evaluation also needs [Phase 1's handoff](RECONCILIATION_QUERY_TRANSLATION_PHASE_1_TASK_PLAN.md): the draft prompt, deployment model and confirmed timings. Use the results to guide tuning of translated search terms. The service feature will be built regardless of the evaluation results and does not wait for the evaluation.

1. [ ] `PH2-AC-1` (from `P-AC-9`): Count each distinct value once. At least 100 values must have an existing feature type, and at least 30 of those must be outside the 100 most frequent source values.
2. [ ] `PH2-AC-2` (from `P-AC-9`): Report the top-three hit rate with translation and label hints against the benchmarks of 70% overall, 50% outside the 100 most frequent values, and an overall gain of 20 percentage points over the run without translation.
3. [ ] `PH2-AC-3` (from `P-AC-9`): Report top-five hit rates, values marked `new` that get a candidate through a term equal to its label, values with `match: true` on a record the manual decision did not choose, and the listed and returned model names.

## Repository Findings

**Repository basis:** Authority Service `dev` at `51f0914`, inspected 2026-12-30. The untracked Phase 1 task plan was consulted for the intended handoff, not as evidence of completion. The Strucke inputs were checked in the local Shape Shifter checkout.

| Source | Finding | Planning implication |
|---|---|---|
| Local Shape Shifter `data/projects/Strucke_zenodo_v3_MS/StruckeC14_Sweden_zenodo_V3.csv`, `context_type` | The UTF-8 CSV contains 961 distinct nonblank values after trimming whitespace. The 100th value occurs 20 times and the 101st occurs 19 times. | Compute the top 100 from the full CSV, not from the exported subset. There is no tie at the cutoff in this copy. |
| Local Shape Shifter `data/projects/Strucke_zenodo_v3_MS/shapeshifter.reconciliation.yml`, `feature_type` → `feature_type_name` | The `mapping` list is empty. | Obtain the export from the manual reconciliation workflow. Do not treat the incomplete local mapping as the reference set. |
| [Phase 1 measurements](RECONCILIATION_QUERY_TRANSLATION_PHASE_1_MEASUREMENTS.md) and [draft prompt](RECONCILIATION_QUERY_TRANSLATION_FEATURE_TYPE_PROMPT.txt) | The prompt and model timings are recorded. The 15-second limit is confirmed only for a loaded model; first-request latency is unverified. | Use the measured handoff for the live comparison and retain its timing limitation. |
| [Generated feature-type SQL](../../../schema/generated/feature_type.sql) and [proposal matching rules](RECONCILIATION_QUERY_TRANSLATION.md#matching) | The generated SQL defines `authority.feature_type` and `authority.fuzzy_feature_type`. The proposal specifies how to combine searches outside the API for this evaluation. | Use the existing vocabulary and search. Do not substitute text similarity calculated outside SEAD or test an API feature that has not been built. |

## Scope

- **In scope:** Qualify the manual reference sample, run the three comparisons outside the API, and record repeatable results against fixed benchmarks.
- **Out of scope:** Changes to the Authority Service, Shape Shifter, deployment or SEAD data; German evaluation; and reviewer rollout.

## Work Breakdown

### Area 1: Obtain and qualify the reference sample

**Objective:** Produce one verified manual outcome per decided source value and count the two qualifying groups.

**Dependencies:** An agreed export method and an actual export from the manual reconciliation.

* [ ] `T1.1` **Change:** Obtain an export that distinguishes an existing SEAD ID, an explicit `new` decision, and an undecided value.
  * **Target:** Manual decision export for Strucke `context_type`; source location and export format are not yet confirmed.
  * **Implementation:** Confirm the export location, expected availability, ID field and how `new` is recorded. Match each decision to its source value using the same trimmed text as the CSV. Count identical repeats once. Resolve conflicting or unmatched decisions before freezing the sample. Do not infer `new` from a blank, unresolved, or omitted row.
  * **Validation:** `V-1`.
* [ ] `T1.2` **Change:** Verify the sample sizes before any translation run.
  * **Target:** Local Strucke CSV and the sample section of the Phase 2 evaluation report (**NEW**).
  * **Implementation:** Count source frequencies in the full CSV, using descending frequency then label as in Phase 1. Count distinct decided values with an existing ID overall and outside the top 100. Keep explicit `new` decisions for diagnostics only. Stop if either minimum is unmet.
  * **Validation:** `V-1` (`VM-3`).

**Completion evidence:** The frozen sample passes both size checks and can be reconstructed from the recorded CSV and export versions.

### Area 2: Compare search results and record the results

**Objective:** Measure the candidate ranking on the same decided values in all three modes.

**Dependencies:** Area 1; Phase 1's draft prompt and passing timing record; access to the intended local model and disposable SEAD data.

* [ ] `T2.1` **Change:** Run the comparison using existing SEAD searches.
  * **Target:** `authority.feature_type` and `authority.fuzzy_feature_type` from [feature_type.sql](../../../schema/generated/feature_type.sql); the Phase 1 prompt and model handoff.
  * **Implementation:** Run (1) original labels only, (2) original labels plus translated terms without hints, and (3) original labels plus translated terms with hints from the SEAD vocabulary. Keep the sample, database snapshot and search thresholds fixed. Use the same model and prompt for both translation runs apart from the hints. Apply the proposal's merge by record ID, score reduction and original-label-only `match` rule before evaluating candidate ranks. Collect ranks through five for the diagnostic, and verify the actual three-candidate result for comparison with the benchmarks. Log missing terms or failed requests; do not silently substitute an original-only result or exclude a failed label from the denominator.
  * **Constraints:** The model supplies terms, not IDs, and does not receive the manual decisions. Do not write to SEAD or change `POST /reconcile`.
  * **Validation:** `V-2`.
* [ ] `T2.2` **Change:** Publish the evaluation result and the exact settings behind it.
  * **Target:** Phase 2 evaluation report (**NEW**).
  * **Implementation:** For each run, report the top-three hit counts and denominators overall and outside the top 100, and report top-five hit rates separately. Compute the overall top-three change against the untranslated run in percentage points before rounding. Report the two diagnostic counts and retain the affected values for review. Record the model name from the model list and the names returned in completions as distinct fields. Record the sample versions, prompt, hint setting, model, search settings and repeat command or procedure. If results fall below a benchmark, record them and consider adjusting the prompt, label hints or model and repeating all comparisons. Repeat Phase 1 measurements if the model changes.
  * **Validation:** `V-3` (`VM-4`). Share the results and settings with Phase 3 regardless of the benchmark comparison.

**Completion evidence:** The report shows a reproducible comparison with the benchmarks without changing the sample after seeing results.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected result |
|---|---|---|---|
| `PH2-AC-1` / `P-AC-9` | `T1.1`, `T1.2` | `V-1` (`VM-3`) | At least 100 distinct existing-ID decisions, including at least 30 outside the top 100. |
| `PH2-AC-2` / `P-AC-9` | `T2.1`, `T2.2` | `V-2`, `V-3` (`VM-4`) | Hints-on top-three rates are reported against 70% overall and 50% outside the top 100, with the overall gain reported against 20 percentage points. |
| `PH2-AC-3` / `P-AC-9` | `T2.1`, `T2.2` | `V-2`, `V-3` (`VM-4`) | The report includes top-five rates, both diagnostics and both sources of model names. |

## Validation And Testing

| ID | Check and method | Expected result | Baseline |
|---|---|---|---|
| `V-1` | Read `context_type` with `csv.DictReader` and `utf-8-sig`; trim, discard blanks and rank by frequency, breaking ties by label. Join the export to distinct values, check for conflicts and verify the existing IDs against the evaluation database. Count eligible IDs' source values overall and outside the top 100. | Both sample minima hold; repeated values, undecided values and `new` decisions do not inflate either count. | CSV check passed: 961 distinct values, 861 outside the top 100. Decision-sample check not run: no export verified. |
| `V-2` | Verify each mode's recorded input set and search settings against the frozen sample. Check a term-only hit, an original match also found via a term, and a missing-term result against the proposal's rules before using the rankings. | The same values are compared across runs. Term-only candidates are not automatic matches; original matches are preserved; an incomplete run is reported as incomplete. | Not run: needs the sample. |
| `V-3` | Recompute hit counts and benchmark comparisons from candidate IDs and their ranks. Compare the diagnostic counts and model names with the run records. | All results and benchmark comparisons can be reproduced without rounding into a met benchmark. | Not run: needs the three comparison runs. |

Record the export-specific command or procedure once the format is verified. No service tests or live evaluation were run for this blocked plan.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Frozen reference sample | Manual Strucke decision export; location and format to be confirmed in `T1.1` | `T1.1`, `T1.2` | The report identifies the input versions and records both sample counts. |
| Evaluation report and repeat procedure | `docs/proposals/RECONCILIATION_QUERY_TRANSLATION/RECONCILIATION_QUERY_TRANSLATION_PHASE_2_EVALUATION.md` (**NEW**) | `T1.2`, `T2.1`, `T2.2` | Three comparable runs, benchmark comparisons, diagnostics and the prompt, hint setting and model used. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Obtain and qualify the reference sample | Blocked | Manual decision availability and export | The source CSV is available, but the decision export has not been verified. |
| 2. Compare search results and record the results | Blocked | Area 1 and Phase 1 handoff | No comparison runs completed. |

## Definition Of Done

* [ ] Confirm the export method and passing sample counts; verify the Phase 1 handoff and update this plan's readiness before execution.
* [ ] Record all three comparisons, the additional figures and the settings needed to repeat them. Link validation results to `PH2-AC-1` through `PH2-AC-3`.
* [ ] Share the results and settings with Phase 3 regardless of the benchmark comparison. If the repository no longer matches the plan, stop the evaluation and report the discrepancy rather than changing the benchmarks or scope.
