# Reconciliation Query Translation, Phase 1: Measure the Deployment Model

## Phase Summary

**Readiness: Validated for execution.** The [approved proposal](RECONCILIATION_QUERY_TRANSLATION.md) and [Phase 1](RECONCILIATION_QUERY_TRANSLATION_PHASE_PLAN.md#phase-1-measure-the-deployment-model) call for a measurement, not a service change. Determine whether translating and searching for 50 Swedish `feature_type` labels fits inside Shape Shifter's 30-second timeout. Start with a 15-second translation budget, including model discovery, label hints and any retry.

**Approved scope change (2026-12-30):** This task plan accepts measurements with the deployment model already loaded. The model server is outside the requester's control, so the two first-request cases in the source proposal and phase plan are not required for this execution. Record first-request latency after a fresh load as **unverified**. Do not infer it from the warm results or apply the warm budget to it.

**Approved transport change (2026-12-30):** No protected route to the model server is available, so the Phase 1 measurement runs may use plain HTTP. Labels, SEAD label hints, model responses and the API key are then readable and changeable in transit. Use a placeholder API key if the server accepts one. This approval covers these runs only, not the deployed service or later phases.

**Execution prerequisites:** Authorized access to the intended locally hosted OpenAI-compatible model server (plain HTTP is allowed for these runs), a way to confirm that the model is already loaded, and a disposable SEAD database with representative `feature_type` data and the current Authority search function. No model reload is required. Manual Strucke decisions are not needed until Phase 2.

1. [x] `PH1-AC-1` (from `P-AC-6`, warm scope): Record translation and sequential search times for the same 50 labels, with and without SEAD label hints, with the model already loaded. Each completed run with hints must total less than 30 seconds. Report first-request latency as unverified, not as a pass or a failure.
2. [x] `PH1-AC-2` (from `P-AC-6`): Choose a translation time limit that leaves enough of the 30 seconds for the measured searches.
3. [x] `PH1-AC-3` (from `P-AC-10`): Record both the listed model ID and the model ID returned in completions, as sent by the server.

Pass the draft batch prompt to Phase 2 and the confirmed warm-model time limit and its limitation to Phases 3 and 4. Phase 2 still requires the separate manual-decision sample.

## Repository Findings

**Repository basis:** Authority Service `dev` at `51f09142b66862fc63efbf2bea7f015953ae63c2`, inspected 2026-12-30. Shape Shifter `dev` at `544149a3` supplied the client contract and local CSV. Neither worktree showed Git changes during inspection. The local CSV was read separately from Git-tracked source.

| Source | Finding | Planning implication |
|---|---|---|
| Shape Shifter `backend/app/clients/reconciliation_client.py::ReconciliationClient` and `backend/app/services/reconciliation/service.py::ReconciliationService.auto_reconcile_entity` | The default HTTP timeout is 30 seconds, with 50 queries per batch and three candidates per query. | Measure a batch of 50 with `limit=3` for each search. |
| [reconcile.py](../../../src/reconcile.py) (`reconcile_queries`), [strategy.py](../../../src/strategies/strategy.py) (`find_candidates`), [configured_classifier.py](../../../src/strategies/configured_classifier.py) (`_find_candidates`, `as_candidates`), and [query.py](../../../src/strategies/query.py) (`BaseRepository.find`, `fetch_all`) | The loop awaits one query at a time. The configured classifier calls the generated search and fetches rows through the SEAD pool with the configured thresholds. This path does not translate. | Time the existing round trips and candidate conversion outside the API; do not time batched SQL or a different search. |
| [entities.yml](../../../config/entities.yml) (`feature_type`) and [feature_type.sql](../../../schema/generated/feature_type.sql) | `feature_type` is an unscoped `simple` type without an alternate identity. `authority.feature_type` exposes its labels. `authority.fuzzy_feature_type(text, integer, double precision, double precision)` returns `label_ambiguous` with the ranked rows. | Read hints from the view and check that the deployed function matches the current contract before timing. Each original or translated term takes one call. |
| [openai.py](../../../src/llm/providers/openai.py) (`OpenAIProvider.complete`) and [config.yml](../../../config/config.yml) (`llm.openai`) | The provider submits the configured model as-is, uses the SDK's default retry and timeout settings, and returns text rather than the response model ID. The installed SDK supports `models.list()` and `max_retries=0`. `REPO_SCRIPTS_DEFAULT_*` is separate from the service settings; see [update_pr_descriptions.py](../../../scripts/workflow/update_pr_descriptions.py). | Use the SDK directly in the measurement script so it can observe both model IDs and impose one deadline. Leave the provider alone. |
| [setup.py](../../../src/configuration/setup.py) (`setup_config_store`, `get_connection`, `shutdown_connection_pool`) | The configuration helper can open just the SEAD pool with `identity_db_opts_path=None`. | Use a read-only SEAD role, close the pool after each run and do not start SIMS. |
| Local Shape Shifter `data/projects/Strucke_zenodo_v3_MS/StruckeC14_Sweden_zenodo_V3.csv`, `context_type` column | Reading UTF-8 and trimming whitespace leaves 961 distinct nonblank values; the 50 most frequent form a reproducible batch. | Use the same input file and ordering for all runs. Record the file checksum and selection rule instead of copying source rows into this repository. |

## Scope

- **In scope:** A standalone measurement script, a draft Swedish-to-English feature-type prompt, focused tests with fake dependencies, and a measurement record.
- **Out of scope:** Reloading the model or measuring first-request latency after a fresh load. Changes to the API, strategies, provider, translation cache, schemas, deployment configuration or Shape Shifter. Do not evaluate match quality, change ranking, parallelize searches, raise the client timeout or enable translation.

## Work Breakdown

### Area 1: Build the measurement command

**Objective:** Measure one batch with a repeatable input and report the time and work done by each step.

**Affected code:** `src/scripts/measure_reconciliation_translation.py` (**NEW**), `tests/test_measure_reconciliation_translation.py` (**NEW**), and `RECONCILIATION_QUERY_TRANSLATION_FEATURE_TYPE_PROMPT.txt` beside this plan (**NEW**). Existing configuration and strategy helpers are read-only dependencies.

**Dependencies:** Local Strucke CSV; no live services needed for the fake-dependency tests.

* [x] `T1.1` **Change:** Build the input batch and draft one prompt for both hint settings.
  * **Target:** `src/scripts/measure_reconciliation_translation.py` (**NEW**) and `docs/proposals/RECONCILIATION_QUERY_TRANSLATION/RECONCILIATION_QUERY_TRANSLATION_FEATURE_TYPE_PROMPT.txt` (**NEW**).
  * **Current → required:** The CSV has repeated labels and the service has no batch prompt for this type. Produce 50 distinct labels and one reusable prompt.
  * **Implementation:** Read `context_type` with `csv.DictReader` and `utf-8-sig`; trim, discard blanks, count exact values and sort by descending count, then by label. Use stable keys `q0` through `q49`. Describe archaeological features and excavation contexts and request a JSON object mapping keys to one to three English terms each. With hints on, read the current distinct, nonblank `authority.feature_type.label` values in a stable order and ask the model to reuse their wording where the meaning agrees. With hints off, omit the list. Keep the rest of the prompt unchanged.
  * **Constraints:** Send only the selected label strings and, when enabled, the lookup vocabulary to the intended local model. Do not ask for record IDs or use manual decisions.
  * **Validation:** `V-1`, `V-2`.
* [x] `T1.2` **Change:** Time model discovery, completion and sequential searches, and emit one structured result per run.
  * **Target:** Measurement script and its new test file.
  * **Current → required:** The endpoint has no translation timing; the script must measure the proposed workload without changing the endpoint.
  * **Implementation:** Provide `--csv`, `--prompt`, `--hints on|off`, `--model-state loaded|just-loaded`, `--translation-seconds` (default `15`) and `--output`. Initialize the SEAD pool and classifiers before timing. With the async OpenAI SDK and retries disabled, list models once per invocation and use the first returned ID for the batch and any retry. Preserve each completion's `model` separately. Use a monotonic clock and one wall-clock deadline starting before model discovery and hint retrieval and ending after term validation. If the returned JSON leaves keys without one to three usable terms, retry only those keys once under the same deadline. Count listed models, completions, translated labels and usable terms per run. Distinguish LLM, malformed output, timeout and database failures; do not count incomplete runs as passing.
  * **Implementation:** For each label, await the original search and then each of its usable term searches using the registered `feature_type` strategy and `limit=3`; run `as_candidates` on the results to check the contract. Do not deduplicate term searches across labels. Time these as separate original and term totals, including pool checkout and row conversion. Full runs have 50 original searches and 50–150 term searches. Report case, counts, lookup/hint/completion times, translation elapsed, both search times, their combined time, and exact listed/response model IDs. Use one JSON result file per invocation; do not write raw responses or credentials.
  * **Constraints:** Load settings from a private runtime environment: `LLM_PROVIDER=openai`, `OPENAI_MODEL=default`, explicit `OPENAI_BASE_URL`, `OPENAI_API_KEY`, and `SEAD_AUTHORITY_OPTIONS_DATABASE_*` for the disposable database. Do not fall back to a public endpoint, use ambient HTTP proxies or follow redirects. Fail explicitly on an empty model list or an unusable first ID; a differing response ID does not change the requested model. No application translation cache, SQL writes, server reloads from the script or concurrent searches.
  * **Validation:** `V-2`, `V-3`.

**Completion evidence:** An offline test of 50 inputs returning three terms each reports exactly 200 sequential searches and one completion. An incomplete first response requests only its missing keys once without extending the deadline.

### Area 2: Run the timing matrix and select the budget

**Objective:** Record warm timings with and without hints and give later phases a measured limit or a reason to stop.

**Affected code:** Area 1 measurement script. Record results in `docs/proposals/RECONCILIATION_QUERY_TRANSLATION/RECONCILIATION_QUERY_TRANSLATION_PHASE_1_MEASUREMENTS.md` (**NEW**).

**Dependencies:** Area 1; working disposable SEAD database; authorized access to the intended server and confirmation that its model is loaded.

* [x] `T2.1` **Change:** Measure both warm cases and record the exact model IDs.
  * **Target:** Phase 1 measurement record (**NEW**).
  * **Current → required:** No model IDs or live timings are recorded. Measure `loaded × hints off` and `loaded × hints on`. Mark both `just-loaded` cases as not run and first-request latency as unverified.
  * **Implementation:** Use the same model, source labels, prompt, client options and DB for both cases. Run each hint setting three times with the model loaded to capture variation. Use a finite 60-second translation deadline for the timing matrix so a result slower than 15 seconds can still inform the budget; this is a probe limit, not a proposed service setting. Record how the warm state was established, run location relative to the service/DB, configured thresholds and all timing rows and counts. Keep failed or incomplete rows visible and do not use them to demonstrate a pass. If listed or response IDs differ, record them as returned; if the server actually changes models during the matrix, rerun it on a stable model.
  * **Constraints:** Use the deployment model on the intended local server, not a stand-in. Do not reload it. Use a disposable DB, not a staging or production DB.
  * **Validation:** `V-3`, `V-4`.
* [x] `T2.2` **Change:** Choose and confirm the translation deadline or stop the phase.
  * **Target:** Phase 1 measurement record (**NEW**).
  * **Current → required:** The proposal's 15-second starting value has not been measured. Show the choice, the search time reserved and the remaining time before 30 seconds.
  * **Implementation:** For the complete loaded runs with hints, calculate the slowest observed translation time `T` and the slowest observed original-plus-term search time `S`, using unrounded values. Keep 15 seconds if `T < 15` and `15 + S < 30`; otherwise choose a limit strictly between `T` and `30 - S`. Report the remaining time for unmeasured HTTP and merge work. Confirm with a separate run while the model is still loaded, with hints on and the chosen limit. Record its actual translation, search and combined times. The confirmed budget applies only to warm requests.
  * **Constraints:** If loaded runs with hints cannot complete all 50 translations, any such completed run takes 30 seconds or more, there is no positive budget margin, or confirmation fails, record the result and return to the proposal. Do not change the search concurrency, client timeout or pass condition. The later API timing remains necessary.
  * **Validation:** `V-3`, `V-4`.

**Completion evidence:** The record contains both warm cases, model IDs and completion/search counts, plus the confirmed warm budget or the failed gate that prevents handoff. It states that first-request latency is unverified.

## Acceptance-Criteria Coverage

| Criterion | Tasks | Validation | Expected result |
|---|---|---|---|
| `PH1-AC-1` / `P-AC-6` | `T1.1`, `T1.2`, `T2.1` | `V-1`, `V-2`, `V-3` (`VM-1`) | Identical 50-label input in both warm cases; actual call counts and timings; loaded runs with hints total less than 30 seconds. First-request latency is unverified. |
| `PH1-AC-2` / `P-AC-6` | `T1.2`, `T2.2` | `V-3`, `V-4` (`VM-1`) | The selected limit covers translation under one deadline, reserves the measured search time and passes a confirmation run. |
| `PH1-AC-3` / `P-AC-10` | `T1.2`, `T2.1` | `V-2`, `V-4` (`VM-2`) | The exact ID from the model list and the IDs from the completion responses are recorded separately. |

## Validation And Testing

Run commands from the Authority Service root. The live procedure uses the CLI verified in Area 1.

| ID | Check | Command or method | Expected result | Baseline |
|---|---|---|---|---|
| `V-1` | Input selection and existing search contracts | `.venv/bin/python -B -m pytest -p no:cacheprovider tests/test_reconcile.py tests/strategies/test_configured_classifier.py tests/test_generate_entity_schema.py -m 'not integration and not manual and not debug'`; read the local CSV with the selection rule in `T1.1`. | Current classifier and query tests pass; the CSV supplies 50 distinct nonblank inputs. | Pass: 81 tests; 961 distinct nonblank CSV values and a 50-label selection. |
| `V-2` | Measurement script, offline | `.venv/bin/python -B -m pytest -p no:cacheprovider tests/test_measure_reconciliation_translation.py` | With a temporary CSV containing blanks, repeats, tied frequencies and Swedish characters, select exactly 50 consistently. Fake the SDK and strategy: 50 labels with three terms produce one list call, one completion and 200 non-overlapping searches; missing terms retry only the affected keys within the original deadline; a timeout or empty list cannot yield a pass; a differing response ID is recorded without changing the requested ID. | Not run: new test file; SDK timeout/retry controls verified locally. |
| `V-3` | Live warm timing matrix and confirmation | Follow the procedure below. | Three complete loaded runs per hint setting, with all loaded runs with hints strictly below 30 seconds. Confirmation with the selected deadline remains below 30 seconds. | Not run: requires the authorized server and disposable SEAD data. |
| `V-4` | Check report and handoff | Compare the two warm cases and confirmation row to the individual JSON results. Recompute `T`, `S` and the budget margin from unrounded readings. Check the exact model IDs against the result files. | Counts, model IDs, budget decision and pass/stop result agree with the runs. First-request latency is explicitly unverified. | Not run: depends on `V-3`. |

1. Prepare a loopback-only disposable SEAD database with an approved snapshot and current Authority schema using the setup procedure in [DEVELOPMENT.md](../../DEVELOPMENT.md#disposable-database-for-integration-tests). SIMS bootstrap is not needed. With the benchmark's read-only role, confirm `authority.feature_type` has labels and run `SELECT * FROM authority.fuzzy_feature_type('hearth'::text, 3, 0.30::double precision, 0.50::double precision);` against it. Check the `label_ambiguous` result column. Export the connection and local model settings from a private environment file; do not use or print the helper's credentials in the report.
2. Set `TOPIC=docs/proposals/RECONCILIATION_QUERY_TRANSLATION`, `CSV=../sead_shape_shifter/data/projects/Strucke_zenodo_v3_MS/StruckeC14_Sweden_zenodo_V3.csv`, and `RUNS=$(mktemp -d)`. Confirm the model is loaded before timing. If there is no confirmation, use an authorized, untimed warm-up completion on the same deployment model before measuring. Do not use the warm-up to report first-request latency. Run the first measured hints-on case:

   ```bash
   CONFIG_FILE=config/config.yml .venv/bin/python -B -m src.scripts.measure_reconciliation_translation \
     --csv "$CSV" --prompt "$TOPIC/RECONCILIATION_QUERY_TRANSLATION_FEATURE_TYPE_PROMPT.txt" \
     --hints on --model-state loaded --translation-seconds 60 \
     --output "$RUNS/loaded-on-1.json"
   ```

3. Run three measured invocations per hint setting, all with `--model-state loaded`. Use a separate result filename for each invocation. For confirmation, use `--hints on --model-state loaded` and replace `60` with the selected budget. Enter the warm results and the unverified first-request status in the measurement record, then remove the private run files and clean up any test database and temporary credentials created for these runs.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Standalone command | `src/scripts/measure_reconciliation_translation.py` (**NEW**) | `T1.1`, `T1.2` | Same batch across runs; timings, counts and both model IDs available outside the API. |
| Draft batch prompt | `docs/proposals/RECONCILIATION_QUERY_TRANSLATION/RECONCILIATION_QUERY_TRANSLATION_FEATURE_TYPE_PROMPT.txt` (**NEW**) | `T1.1` | One prompt for both hint settings; returns term lists, not record IDs. |
| Offline checks | `tests/test_measure_reconciliation_translation.py` (**NEW**) | `T1.2` | Input selection, sequential search count, retry deadline and distinct model IDs verified without live services. |
| Measurement record | `docs/proposals/RECONCILIATION_QUERY_TRANSLATION/RECONCILIATION_QUERY_TRANSLATION_PHASE_1_MEASUREMENTS.md` (**NEW**) | `T2.1`, `T2.2` | Both warm cases, both model IDs, and the warm budget with confirmation or the failed gate. First-request latency remains unverified. |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Build the measurement command | Done | Strucke CSV | Prompt, command and offline tests verified. |
| 2. Run the timing matrix and select the budget | Done | Area 1; model and SEAD access | Both warm cases measured. The 15-second limit is confirmed for a loaded model. See the [measurement record](RECONCILIATION_QUERY_TRANSLATION_PHASE_1_MEASUREMENTS.md). First-request latency is unverified. |

### Execution evidence

- `V-1` and `V-2` passed together: `.venv/bin/python -B -m pytest -p no:cacheprovider tests/test_reconcile.py tests/strategies/test_configured_classifier.py tests/test_generate_entity_schema.py tests/test_measure_reconciliation_translation.py -m 'not integration and not manual and not debug'` reported 92 passed (81 existing tests, matching the baseline, and 11 new tests).
- The command selected 50 distinct nonblank labels from 961 distinct trimmed values in the local CSV. Selection uses descending frequency and then label order. CSV SHA-256: `7adeb020151b8a5f139a72a7a6a783691dede904aa3766845d049bf833fa3cc1`.
- The offline run with three terms per label verified one model-list call, one completion and 200 sequential searches including candidate conversion. The retry preserved the first listed model ID, requested only missing keys and shared the original deadline. A CLI check verified that a non-loopback database produces a failure JSON file without model calls or searches.
- On the subsequent execution attempt, the combined `V-1` and `V-2` command above again reported 92 passed. The configured model URL uses non-loopback HTTP, and the user confirmed that no protected route is available. A valid local snapshot and the required container image are present; the user authorized use of the snapshot in a new disposable container.
- `V-3` and `V-4` were not run in those two attempts. No model or database requests were made, no model was reloaded, and no disposable container was created. The three phase criteria still lacked live results.
- After plain HTTP was approved, `V-3` passed on 2026-12-30: three complete runs per hint setting. The runs with hints took 10.35 to 10.95 seconds in total. The confirmation run with the 15-second limit took 10.68 seconds. The server listed the model as `loaded` before and after the runs, so no warm-up was needed.
- `V-4` passed: a script compared every row, count and model ID in the measurement record with the seven result files and recalculated `T` (10.722 seconds), `S` (0.231 seconds) and the remaining time (14.769 seconds).
- Deviation: the documented database setup failed because the snapshot's 57 trigram indexes need the `authority` schema, which is installed after the restore. The container was rebuilt without those indexes and `schema/authority_schema.sql` was then loaded. The SIMS schema was not installed because these runs do not use it. The setup script was not changed and still needs a fix for this snapshot.
- The API key in the runs was a placeholder. The disposable container, result files and temporary credentials were removed after the check.

## Definition Of Done

* [x] `PH1-AC-1` through `PH1-AC-3` have results tied to `V-1` through `V-4` for the approved warm scope. The measurement record marks first-request latency as unverified.
* [x] The standalone prompt, command, tests and measurement record are complete. Existing reconciliation behavior and configuration are unchanged.
* [x] The measurement record contains a confirmed budget and prompt handoff, or explicitly stops the phase and names the failed gate.
* [x] The record contains no credentials, raw completion payloads or copied dataset rows; temporary resources are cleaned up.

## Risks And Open Questions

- If the warm state cannot be confirmed or representative SEAD data is unavailable, report the missing prerequisite rather than counting an unknown model state or substituting a small fixture.
- The first request after a fresh load may exceed the selected warm budget. This plan does not test or estimate that latency; measuring it separately requires the model server operator.
- Plain HTTP does not protect the API key or the exchanged text. If the server requires the real key, replace that key after the runs if it is also used elsewhere. Decide the transport for the deployed service separately before Phase 4.
- The measurement omits reconciliation HTTP transport, merging and serialization. Report the remaining margin, not an end-to-end pass. Phase 4 measures the deployed endpoint again.
- If repository behavior differs from this plan during execution, stop and report the discrepancy rather than changing the design or scope.
