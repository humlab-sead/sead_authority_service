# Translate Query Labels Before Reconciliation Matching

## Status

- Approved feature / change request (approved 2026-12-26); not implemented
- Scope: batch reconciliation (`POST /reconcile`), `ReconciliationStrategy`, `src/llm/translation/`, entity configuration, and candidate display in Shape Shifter
- Goal: find English SEAD records for labels written in Swedish or German

## Summary

Add optional query translation to the Authority Service. When a query declares a source language other than English, the service asks an LLM for one to three English search terms. It then runs the type's existing exact and fuzzy search with the original label and with each term, and merges the results.

The LLM only writes search terms. The SEAD queries still find and score the records. A record found only through translation is a suggestion, never an automatic match. Translation is enabled per entity type, starting with `feature_type`.

The goal is a service feature that any client or project can use. The Strucke dataset is the test case, not the purpose.

## Problem

SEAD classifier labels are English. Some incoming datasets use Swedish or German. Exact and trigram matching compare characters, so they usually miss the right record when the label is in another language. An estimate that mimics `pg_trgm` similarity gives:

| Source label | SEAD label | Similarity |
|---|---|---|
| härd | Hearth | 0.09 |
| stensättning | Stone setting | 0.18 |
| grop | Pit | 0.00 |
| brunn | Well | 0.00 |

All are below the configured `label_threshold` of 0.30. A run of the current service on 2026-12-26 agrees: `härd` returns only `Hoard`, which is wrong, `stolphål` and `grop` return nothing, and `lager` finds `Layer` with a score of 33.

The test case is `context_type` in the Strucke radiocarbon data (`data/projects/Strucke_zenodo_v3_MS/StruckeC14_Sweden_zenodo_V3.csv` in Shape Shifter):

- 961 distinct Swedish values, of which 453 occur once
- the 100 most frequent values cover 91% of the rows that have a value
- the values include spelling errors (`rööjningsröse`), qualifiers (`stensättning, rund`) and double readings (`härd/ässja`)
- SEAD has 156 feature types with 155 distinct names, in English (counted 2026-12-26)

For a value with no candidate, the reviewer has to search by hand. A missed record can also lead to a duplicate feature type.

## Current Behavior

- `reconcile_queries` reads `query`, `type`, `properties` and `limit`. `ReconQuery` also declares a `lang` field ("language code for labels") that nothing reads.
- `feature_type` uses `ConfiguredClassifierStrategy`. It sets `match: true` on an exact normalized label, or on a label similarity of at least `auto_accept_threshold`.
- [`TranslationService`](../../../src/llm/translation/translation.py) and [`TranslationCache`](../../../src/llm/translation/cache.py) have unit tests, but no other code calls them. `llm.enable_translation` and `llm.translation_target_lang` are not read.

The early translation code cannot be used as it is:

- `translate()` reads `llm.translation_prompt`, but the prompt is configured at `llm.prompts.translation`. It therefore always uses a built-in prompt about site names.
- The cache key holds only the text and the target language. The same word in Swedish and German shares one entry.
- `detect_language()` treats plain ASCII text as English. That includes `grop`, `lager` and `ugn`.
- A failed translation returns the original text, so the caller cannot tell that it failed.
- `OllamaProvider.complete()` returns the whole chat message as JSON instead of its content.
- The `openai` provider sets no timeout. The installed client library waits up to 600 seconds for a response and retries twice.

Shape Shifter affects the design in three ways:

- It asks for three candidates per value (`max_candidates = 3`), and no caller changes this.
- It saves candidates only after all batches have succeeded. A query missing from the response becomes an error on that row, and the other rows are saved.
- It reads a fixed set of candidate fields. An added field such as `matched_term` is dropped, and accepting a candidate stores its score as the confidence.

## Scope

- an optional source language on a reconciliation query
- translation of the query label into English search terms, for entity types that enable it
- merge, score and match rules for translated results
- batching, caching, time limit and failure behavior
- `default` as a model name for the `openai` provider
- an evaluation on `feature_type` in Swedish; German uses the same path
- showing the matched term and the search terms in Shape Shifter, which is required before reviewers use translated results

## Non-Goals

- translating SEAD records or storing translations in SEAD
- detecting the source language
- translating property values such as `context`
- translating proper names (sites, places, people, reference titles)
- translation in the record selection and suggest endpoints
- deciding which source values mean the same new feature type; the reviewer does this with Shape Shifter grouping

## Proposed Design

### Request

A query may carry a `source_language` property with an ISO 639-1 code:

```json
{"q0": {"query": "härd", "type": "feature_type",
        "properties": [{"pid": "source_language", "v": "sv"}]}}
```

Without the property, or with `en`, behavior is unchanged and no LLM is called.

The service publishes the property for translation-enabled types only. This is required by Shape Shifter, which rejects property mappings that the service does not publish. Shape Shifter can then send the property without code changes, by mapping it to a column that holds the language code, such as a constant extra column. A setting per target field in Shape Shifter would avoid the extra column and is an optional follow-up.

### Configuration

Each entity type opts in through `config/entities.yml`:

```yaml
feature_type:
  translation:
    source_languages: [sv, de]
    context: "names of archaeological features and excavation contexts"
    label_hints: true
```

The target language is `llm.translation_target_lang` (`en`).

### Translation

Before searching, the service collects the distinct labels in the request that are not cached. It sends one LLM request per entity type and source language. The prompt states the type's context and asks for JSON with one to three terms per label, for example `härd` → `hearth`, `fireplace`.

With `label_hints: true`, the prompt also lists the type's current SEAD labels and asks the model to reuse that wording when the meaning is the same. This suits small vocabularies such as feature types. The model returns terms only, never record IDs.

Rewrite `TranslationService` around this batch request.

All translation work for one reconciliation request shares one time limit, including the model list and any retry. The limit is a setting that starts at 15 seconds. This leaves half of Shape Shifter's 30-second timeout for the database searches, which run one after another: up to 200 for 50 labels with three terms each. Step 1 of the delivery order measures both parts and adjusts the limit. The client library's own retries are turned off for translation.

The deployed service uses the existing `openai` provider with a locally hosted, OpenAI-compatible server that serves one model at a time. The service needs `LLM_PROVIDER`, `OPENAI_BASE_URL`, `OPENAI_MODEL` and `OPENAI_API_KEY`. The `REPO_SCRIPTS_DEFAULT_*` settings that describe this server today are read only by repository scripts. Using Ollama for translation also requires its provider to return the message content.

### Default Model

The `openai` provider accepts `default` as the value of `OPENAI_MODEL`. It then reads the server's model list (`GET /models`) and uses the first model in it. The deployment sets `OPENAI_MODEL=default`.

The current server answers to any model name. A fixed name can therefore go out of date unnoticed, and cached translations would be stored under the wrong model.

- The list is read the first time the name is needed, and the name is kept in memory until the service restarts. It is kept for the whole service process, because a new provider object is created for each request.
- The listed name is the only name used in requests and in the cache key. The key never holds the word `default`.
- If a completion response names another model, the service logs a warning with both names and changes nothing else. A server may list a model under one name and answer with another. Storing translations under the response name would then make the cache miss after each restart.
- Restart the service after replacing the model on the server.
- If the list is empty or cannot be read, the LLM counts as unavailable.
- `default` is meant for a server with one model. With several models, the first listed one is used.

The provider resolves the name, so this also applies to other LLM features that use it.

### Matching

Add one method to `ReconciliationStrategy`, called by `reconcile_queries`. It runs the strategy's `find_candidates` once with the original label and once with each term, then merges the rows by record ID. `find_candidates` itself does not change, so strategies that override it keep their own logic. This proposal covers translation for configured `simple` and `lookup` types only.

- The score of a term search is reduced so that it stays below `auto_accept_threshold`: term score × (threshold − 0.05). With the current threshold of 0.90, a term that equals its label scores 85 instead of 100. The order among translated candidates does not change.
- `score` is the higher of the original score and the best reduced term score.
- `match` is decided from the original label alone. A record found only through a term has `match: false`, even when the term equals its label.
- A candidate whose `score` comes from a term carries that term in `matched_term`.
- The merged list is sorted by score and cut to `limit`. A record that matches on the original label scores at least the threshold, so a translated candidate cannot rank above it or push it out of the list. This also holds in OpenRefine, which sorts by score again and matches automatically only when the first candidate has `match: true`.

### Response

A translated query result reports what was searched, also when there are no candidates:

```json
{"result": [],
 "translation": {"source_language": "sv", "target_language": "en", "terms": ["hearth", "fireplace"]}}
```

The terms give the reviewer a draft English name when the value is a new feature type. `translation` and `matched_term` are optional additions; clients that ignore them keep working.

The reduced score keeps a translated candidate from looking like a certain match, but it does not say why the score is lower. Shape Shifter must therefore show `matched_term` before reviewers use translated results.

### Cache And Failures

- Store each translation in `TranslationCache`. The key covers everything that affects the answer: label, both languages, entity type, prompt, model and label hints.
- The cache directory must be a writable volume. The container currently mounts only the config and log directories.
- A source language that the type does not list returns `422`.

When translation is requested, untranslated results are never returned in its place. They would look like "SEAD has no such record" and invite duplicates. There are two failure cases:

- **The LLM is unavailable.** The server cannot be reached, returns an error, or does not answer within the time limit. The request fails with `503` and a message that names translation.
- **The LLM answers, but some labels have no usable terms.** The label is missing from the answer, or its terms are empty or invalid. The service caches the usable translations and asks once more for the remaining labels. Queries whose labels still have no terms, or whose retry fails, are left out of the response and logged. The other queries are returned as usual.

Both clients report a query that is left out as an error on that value and keep the other results. Shape Shifter shows "Matching service omitted query result". OpenRefine marks the cell with a reconciliation error (`StandardReconConfig.batchRecon`, source read 2026-12-26). One difficult label therefore does not block the other values.

## Alternatives Considered

- **Translate in the Shape Shifter project.** A translated column for this dataset needs no service change and can be reviewed. It solves one project at a time: each project would repeat the work, and OpenRefine users gain nothing. It therefore does not meet the goal. A single project can still use such a column, with terms that a person has corrected, until the service feature is available.
- **Let the LLM pick the SEAD record** (`LLMReconciliationStrategy`). It sends the whole lookup list for each query and returns IDs that must be checked. It does not suit large tables.
- **Multilingual embeddings.** They can match across languages without translation, but need an embedding model and index that the classifier search does not use. Deferred.
- **Store Swedish and German aliases in SEAD.** Deterministic and reviewed, but needs schema changes and curation. Accepted decisions could later supply the aliases. Deferred.
- **Use the `lang` field instead of a property.** Its description refers to labels, and clients already send per-row data as properties.

## Risks And Tradeoffs

- Single words can be ambiguous (`hög` means both mound and high). The type context, several terms and reviewer approval limit the harm.
- Model output varies. The cache keeps results stable until the model, prompt or SEAD labels change. If the model on the local server is replaced without a service restart, new translations are stored under the old model's name. The logged warning shows this only when the response names the new model.
- Source labels are sent to the configured LLM provider. Enable translation only for vocabulary types.
- A query with a source language depends on the LLM being available. With `default`, the first translation after a restart needs the server even when the label is cached.
- Extra terms can add irrelevant candidates.
- The score of a translated candidate is not the plain text similarity, so it cannot be compared directly with the score of an untranslated one. `matched_term` shows which scores are reduced.
- A source word can be spelled like an English label but mean something else. It keeps `match: true`, as today, although the query declares another language. The evaluation counts these cases.
- The first request after the server loads a model may exceed the time limit and return `503`. Running the search again resolves this once the model is loaded.
- The LLM load is small. Shape Shifter sends 50 queries per request, so the 961 test values need at most 20 LLM requests.

## Testing And Validation

- Unit tests with a fake LLM provider: request handling, merging, match rules, `default` model resolution, cache key and failures.
- A database test against the generated `feature_type` search function.
- An evaluation with the deployment model, described below.
- Before enabling German, repeat the evaluation on a sample from a German dataset.

### Evaluation

The expected answers come from the manual reconciliation of the Strucke feature types that Mattias S is doing: the SEAD feature type chosen for a value, or that the value is new. This work is not finished. The evaluation can run before all values are decided, once the sample is large enough. Count each distinct value once. At least 100 of them must have an existing feature type, and at least 30 of those must be outside the 100 most frequent values.

A hit means that the expected feature type is among the first three candidates, which is what a Shape Shifter reviewer sees. Compare three runs: without translation, with translation, and with translation and label hints. The last one is the proposed `feature_type` configuration. Compare its results against these benchmarks:

- the hit rate is at least 70% over all values that have an existing feature type
- the hit rate is at least 50% for those outside the 100 most frequent values
- the overall hit rate is at least 20 percentage points above the run without translation

Record whether each benchmark is met. The results can guide tuning, but do not determine whether the service feature is built.

Also report:

- the hit rate among the first five candidates, to show whether Shape Shifter should ask for more
- how many values marked as new get a candidate through a term that equals its label, since these could lead a reviewer to the wrong record
- how many values get `match: true` on a record that the manual decision did not choose
- the model name that the server lists and the name in its responses, since the result holds for that model

## Acceptance Criteria

- `P-AC-1` A query without `source_language`, or with `en`, gives the same result as today and makes no LLM request.
- `P-AC-2` With `source_language: sv` on an enabled type, a record reached only through an English term is returned with `matched_term` and `match: false`.
- `P-AC-3` A record returned with `match: true` without translation is also returned with `match: true` with translation, for the same `limit`.
- `P-AC-4` Every translated query result lists its source language, target language and terms.
- `P-AC-5` When the LLM is unavailable or exceeds the time limit, a request that needs it fails with `503` and returns no candidates.
- `P-AC-6` A request with 50 uncached labels of one type and language makes one LLM request when every label gets usable terms, and at most two otherwise. With the model loaded, it completes within Shape Shifter's 30-second timeout.
- `P-AC-7` After a service restart, with the same model on the server, a repeated request returns the same terms without a new completion request.
- `P-AC-8` Another `simple` or `lookup` type can be enabled by configuration alone.
- `P-AC-9` The `feature_type` evaluation meets the sample size under Evaluation and reports the results with translation and label hints against all three benchmarks.
- `P-AC-10` With `OPENAI_MODEL=default`, the service reads the model list once between restarts and uses the first listed name in requests and in the cache key. A response that names another model causes a logged warning and does not change either.
- `P-AC-11` When some labels still have no usable terms after one retry, only their queries are left out of the response. The other queries return their candidates, and their translations are cached.
- `P-AC-12` In Shape Shifter, a reviewer can see which candidates were found through a translated term, and which term.
- `P-AC-13` A candidate whose score comes from a term always scores below `auto_accept_threshold`, and never ranks above a candidate with `match: true`.

## Planning Handoff

- Decisions that constrain implementation: the LLM writes search terms only; the source language is declared, not detected; translation is enabled per type; a record found only through translation never matches automatically; scores from translated terms stay below `auto_accept_threshold`, so original matches rank first; untranslated results never replace translated ones; one label without terms does not fail the request; `default` resolves to the first listed model, which is kept in memory and used in the cache key.
- Behavior to preserve: results without `source_language`, and the `label_ambiguous` and `context_match` rules. `ConfiguredClassifierStrategy.as_candidates` treats a type with any published property as scoped, so publishing `source_language` must not change how unscoped types behave.
- Expected validation: unit and database tests, and the evaluation report with results against the benchmarks under Evaluation. The evaluation does not gate service implementation.
- Release constraint: reviewers do not use translated results until Shape Shifter shows the matched term (`P-AC-12`).
- The open question and its deadline are listed below.

## Recommended Delivery Order

1. Check the deployment model, which does not need the manual decisions: time the translation and the searches for 50 labels, both with the model loaded and just after it loads, and check which model names the server returns.
2. Evaluate, once enough manual decisions exist: translate the decided values, run the existing search function on the terms, and apply the merge rules. Use the results to guide changes to the prompt, label hints or model, and repeat the comparison when useful.
3. Authority Service: translation, matching, response fields, cache and time limit. This work can proceed without waiting for the evaluation and regardless of its results.
4. Shape Shifter: show the matched term and the search terms. After this, reviewers can use translated results.
5. Optional Shape Shifter follow-up: a source language setting per target field.

## Open Questions

- When will the manual feature type decisions reach the sample size, and how are they exported as source value and SEAD feature type ID or "new"? The manual reconciliation is not finished (2026-12-26). Answer before step 2.

## Final Recommendation

Add translation as an optional step in the shared strategy class, not as a new strategy per entity type. Measure timing and evaluate candidate quality on `feature_type`; the quality evaluation does not block the API changes.
