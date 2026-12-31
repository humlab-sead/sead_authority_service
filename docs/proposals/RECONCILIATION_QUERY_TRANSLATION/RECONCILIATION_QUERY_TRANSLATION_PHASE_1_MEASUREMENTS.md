# Reconciliation Query Translation, Phase 1: Measurements

Measured 2026-12-30 following the [Phase 1 task plan](RECONCILIATION_QUERY_TRANSLATION_PHASE_1_TASK_PLAN.md).

## Result

**Keep the translation time limit at 15 seconds.** With the model loaded and SEAD label hints on, translating 50 labels and running their searches took 10.35 to 10.95 seconds in three runs. A separate run with the 15-second limit took 10.68 seconds. Shape Shifter's timeout is 30 seconds.

This limit applies only when the model is already loaded. **First-request latency after a fresh load is unverified**: neither `just-loaded` case was run.

| Criterion | Result |
|---|---|
| `PH1-AC-1` (warm scope) | Met. Both warm cases were recorded, and every run with hints took less than 30 seconds. |
| `PH1-AC-2` | Met. The 15-second limit leaves 15 seconds, and the slowest searches took 0.23 seconds. |
| `PH1-AC-3` | Met. The listed and returned model IDs are recorded below. |

## Model IDs

| Source | ID as sent by the server |
|---|---|
| Model list (one model listed) | `Mistral-5-Nano-Preview` |
| All seven completion responses | `Mistral-5-Nano-Preview` |

## Timings

Times are in seconds, rounded to three decimals. Every run was complete: one model-list call, one completion, 50 translated labels and 50 original searches. No run needed a retry.

| Run | Hints | Limit | Terms and term searches | Model list | Read hints | Completion | Translation total | Original searches | Term searches | Combined |
|---|---|---|---|---|---|---|---|---|---|---|
| `loaded-on-1` | on | 60 | 100 | 0.197 | 0.002 | 10.522 | 10.722 | 0.084 | 0.147 | 10.953 |
| `loaded-on-2` | on | 60 | 71 | 0.071 | 0.002 | 10.157 | 10.229 | 0.049 | 0.075 | 10.353 |
| `loaded-on-3` | on | 60 | 79 | 0.082 | 0.002 | 10.384 | 10.468 | 0.059 | 0.098 | 10.625 |
| `loaded-off-1` | off | 60 | 74 | 0.077 | 0.000 | 10.021 | 10.098 | 0.052 | 0.078 | 10.228 |
| `loaded-off-2` | off | 60 | 77 | 0.074 | 0.000 | 9.961 | 10.035 | 0.048 | 0.073 | 10.155 |
| `loaded-off-3` | off | 60 | 76 | 0.074 | 0.000 | 7.782 | 7.856 | 0.047 | 0.073 | 7.976 |
| `confirm-on-15` | on | 15 | 95 | 0.073 | 0.002 | 10.455 | 10.530 | 0.050 | 0.103 | 10.682 |

The `just-loaded` cases, with hints on and off, were not run. The 60-second limit was used only for measuring.

## Choice Of Time Limit

The calculation uses the three `loaded-on` runs and unrounded values:

- Slowest translation, `T`: 10.722 seconds.
- Slowest original and term searches together, `S`: 0.231 seconds.
- The plan keeps 15 seconds if `T < 15` and `15 + S < 30`. Both hold: 15 + 0.231 = 15.231.
- If translation uses all 15 seconds, 14.769 seconds remain for HTTP transport, merging and serialization, which were not measured.

## How It Was Measured

- **Input:** the 50 most frequent `context_type` labels, ties ordered by label, from 961 distinct values in the Strucke CSV. SHA-256: `7adeb020151b8a5f139a72a7a6a783691dede904aa3766845d049bf833fa3cc1`.
- **Prompt:** [draft batch prompt](RECONCILIATION_QUERY_TRANSLATION_FEATURE_TYPE_PROMPT.txt), the same file for all runs. SHA-256: `6c26a2fecbdb27fd37d0a43cd967a95e749ab0ecdb83c329f81ab128354350c1`. Hints added 155 SEAD labels.
- **Model options:** temperature 0.1 and at most 4096 output tokens, from `config/config.yml`. SDK retries were off.
- **Loaded state:** the server's model list reported the model as `loaded` before the first run and after the last. No warm-up request was sent and no model was reloaded.
- **Order:** one run at a time: on, off, on, off, on, off, then the confirmation run.
- **Location:** the script and database ran on the same development machine. The model server is a separate machine, reached over plain HTTP as approved in the task plan. The configured API key was not sent.
- **Database:** a disposable PostgreSQL 18 container with a local SEAD snapshot (file dated 2026-11-19), 156 feature types and the current `authority` schema. Searches used a read-only role and three candidates per search.
- **Thresholds:** `label_threshold` 0.30, `description_threshold` 0.50 and `auto_accept_threshold` 0.90.

The documented database setup failed on this snapshot. The snapshot contains 57 indexes that call a function in the `authority` schema, which the setup installs only after the restore. For this container, those indexes were left out of the restore and `schema/authority_schema.sql` was loaded afterwards. That file creates the `feature_type` search index. The setup script was not changed.

## Limits Of These Results

- The timings do not show how long a retry takes. After a first completion of about 10.5 seconds, a retry would have about 4.5 seconds left within the limit.
- The runs used 71 to 100 term searches. The maximum is 150, or 200 searches in all. Searches took about 1.5 milliseconds each in the slowest run, so the maximum would still take well under one second on this setup.
- Both the database and the script ran on one machine. A deployed service with a remote database will have slower searches.
- Repeated prompts may benefit from caching on the model server. This was not checked.
- Six runs and one confirmation show typical times, not the slowest possible. Other work on the model server could make translation slower.
- Translation quality was not assessed. That is Phase 2.

## Handoff

- **Phase 2:** use the draft batch prompt. Repeat these measurements if the model changes.
- **Phases 3 and 4:** start with a 15-second translation limit that covers the model list, label hints and any retry. It is confirmed only for a loaded model. Phase 4 must time the deployed endpoint.
