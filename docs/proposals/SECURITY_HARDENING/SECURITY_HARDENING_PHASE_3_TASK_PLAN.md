# SEAD Authority Service Security Hardening: Phase 3 Task Plan

## Phase Summary

**Phase:** 3, Authenticate and Authorize Callers

**Goal:** Require caller credentials and operation grants without changing SIMS or reconciliation contracts.

**Readiness:** Validated, 2026-12-29. The maintainer approved the [decisions](#decisions) on caller grants, health-check exceptions, and secret handling the same day. The enforcement design was tried against the application during planning. Implementation started 2026-12-29: Areas 1–3, `T4.1` and the staging validation (`T4.2`) are done. Shape Shifter 2.19.0 sends the token. Authority Service v2.5.0 contains the enforcement and runs in production since the same day. The production check (`T4.3`) passed the same day. The final records (`T4.4`) are done, so the phase is complete.

**Sources:** [approved proposal](./SECURITY_HARDENING.md) (`P-AC-2`, `P-AC-3`, `P-AC-6`, `P-AC-9`, `P-AC-10`), [phase plan](./SECURITY_HARDENING_PHASE_PLAN.md) (Phase 3, `VM-3`, `VM-4`), and the completed [Phase 1](./SECURITY_HARDENING_PHASE_1_TASK_PLAN.md) and [Phase 2](./SECURITY_HARDENING_PHASE_2_TASK_PLAN.md) task plans.

**Needed to carry it out:**

- Pull requests and releases in two repositories: this one and `sead_shape_shifter`.
- An operator on the deployment host with `sudo` to the Authority Service, staging, and Shape Shifter accounts.
- The disposable staging instance and its identity database from Phase 2.
- The operator, to receive a token and test the script. There is one operator for now; see the decision in `T4.3`.

**Constraints:**

- Clients must send credentials before the service requires them. Never use anonymous access as a fallback.
- Keep the contract-registration token and scope-prefix check. A caller token does not replace it.
- Do not change request or response contracts, identity batch behavior, or the firewall, port, and routing.
- Send identity writes only to a disposable database. Production checks are reads.
- This repository is public. Record no tokens, hashes, addresses, ports, or operator names. Use neutral caller names.
- Do not enable OpenRefine access.

**Acceptance criteria:**

1. [x] `PH3-AC-1` (from `P-AC-2`, `P-AC-6`) All API routes, including interactive documentation, require caller authentication and authorization except documented non-sensitive health checks. Missing configuration, missing or invalid credentials, revoked credentials, and insufficient grants fail closed. Distinct caller secrets can be provisioned, rotated, and revoked and are protected in transit across untrusted networks.
2. [x] `PH3-AC-2` (from `P-AC-3`, `P-AC-9`, `P-AC-10`) Shape Shifter has its required grants for both APIs; the operator CLI and proposed SIMS Client receive SIMS grants only. Each documented SIMS operation grant applies across scopes, including binding sets without a submission and tracked identities. Contract registration still requires its separate token and permitted prefix; provider-contract rules, batch atomicity, idempotency, shared-identity behavior, and reconciliation contracts are preserved. A reconciliation-only caller can be configured without application code changes and cannot access SIMS.
3. [x] `PH3-AC-3` (from `P-AC-6`) Authentication failures and operational errors are recorded without credentials or unnecessary request data. Logs omit bearer and registration tokens, including for missing names, missing prefixes, and malformed non-mapping contract-registration entries, while retaining useful warnings.

### Decisions

| ID | Question | Decision | Reason | Used in | Approved by, date |
|---|---|---|---|---|---|
| `D-8` | Which grants does each caller get? | The [grant matrix](#caller-grants) below, with one caller per operator | Shape Shifter gets only what its code calls. Separate operator callers can be revoked separately, and the log shows which one was used | Configuration in `T1.3`; the Shape Shifter check in `T4.1` | Maintainer, 2026-12-29 |
| `D-9` | Which routes work without a token? | Only `GET /is_alive` | The container health check calls it, and it returns only a fixed status. Every other route shows configuration or data | `T1.2` | Maintainer, 2026-12-29 |
| `D-10` | How are tokens stored, distributed, and rotated? | The service stores SHA-256 hashes in `.env`; clients hold the tokens. Each caller has a current and a next slot | A leaked service `.env` contains no usable caller token. Two slots allow the service and client to restart at different times | `T1.1`; the procedure in `T4.1` | Maintainer, 2026-12-29 |

With `D-9`, `/docs`, `/redoc`, and `/openapi.json` no longer open directly in a browser, because a browser cannot add the token. They remain available to an HTTP client whose caller has the `service_info` grant. A local OpenRefine can no longer use the service either (see [Risks](#risks-and-open-questions)).

#### Caller grants

| Grant | Operations | Shape Shifter | Operator (one caller each) |
|---|---|---|---|
| `reconciliation` | All routes under `/reconcile`, `/records`, `/suggest`, `/flyout` | Yes | No |
| `sims.resolve` | `POST /identity/resolve` | Yes | No |
| `sims.binding_sets.read` | `GET /identity/binding-sets/{uuid}` | Yes | Yes |
| `sims.binding_sets.confirm` | `POST .../confirm` | Yes | No |
| `sims.binding_sets.reject` | `POST .../reject` | Yes | No |
| `sims.binding_sets.associate` | `POST .../change-request` | Yes | No |
| `sims.detect_change` | `POST /identity/detect-change` | No: not called | No |
| `sims.contracts.register` | `POST /identity/scope-contracts` | Yes | No |
| `sims.contracts.read` | `GET /identity/scope-contracts` | No: not called | No |
| `sims.capabilities.read` | `GET /identity/capabilities` | Yes | Yes |
| `sims.scopes.read` | `GET /identity/scopes` | No: only the deployment check uses it | Yes |
| `service_info` | `/docs`, `/docs/oauth2-redirect`, `/redoc`, `/openapi.json`, `/whoami` | No | No |

The SIMS Client gets its own caller and `sims.*` grants when it is deployed. That needs configuration only.

## Repository Findings

**Repository basis:** branch `security-hardening-december-2026`, commit `a31cc98`, 2026-12-29, no uncommitted changes. Shape Shifter was read on branch `dev`, commit `ceee008a`; its one uncommitted change is an unrelated document. Deployed settings were not read again.

| Evidence | Finding | Planning implication |
|---|---|---|
| `main.py` | No authentication. FastAPI adds the documentation routes itself, outside both routers. | Router dependencies would miss them. Enforce in one place in front of the whole application. |
| Trial during planning | One ASGI middleware (code that runs before the application handles a request) gave 401 or 403 before the body was read, and covered `/docs`. A route missing from its table gave 403. | Use this design (`T1.2`). |
| `app.openapi()` | 26 operations, plus four documentation routes. | Every one needs an entry in the route table; a test compares the two. |
| `deployment/container/Containerfile`, `Makefile` | The image health check and `make healthcheck` call `GET /is_alive` without credentials. | Basis for `D-9`. |
| `src/configuration/config.py`, `src/utility.py::replace_env_vars` | Variables starting with `SEAD_AUTHORITY_` are merged into the configuration. `${NAME}` becomes an empty string when unset, and is replaced only when it is the whole value. | Name token variables without that prefix. Treat an empty hash as an empty slot. |
| `src/identity/contracts.py::_to_callers` | Two warnings write the whole invalid entry, including its token (`R-5`). A `scope_prefixes` value that is a string is split into characters, so `"provider://"` would allow any scope starting with `p`. | Fix both in `T2.1`. |
| `src/utility.py::configure_logging`, `config/config.yml` | `diagnose: true` writes variable values into tracebacks (`R-6`). Deployed `config.yml` files are not updated automatically. | Turn it off in code, whatever the file says. |
| `src/reconcile.py::reconcile_queries`, `src/api/router.py::reconcile` | Each query is logged in full, and validation errors are logged with their input. | Log identifiers and error types only. |
| `scripts/sims_operator.py` | Sends no credentials. | Add token support (`T3.3`). |
| Shape Shifter `sims_client.py`, `reconciliation_client.py` | Each creates one `httpx.AsyncClient` in `_get_client`. All requests go through it. | Add the header there. |
| Shape Shifter `ingester_runtime.py`, `ingesters/sead_change_request/` | Application code calls resolve, read, confirm, reject, associate, capabilities, and contract registration. Nothing calls `detect_change` or `list_scopes`. | Basis for `D-8`. |
| Shape Shifter `scripts/project/auto_reconcile.py` | Accepts another service address as an option. | Send the token only to the configured address. |
| Shape Shifter `change_request_dry_run.py`, `logging_config.py` | Dry runs never record headers, and `diagnose` is already off. | No change needed. |
| `docs/OPERATIONS.md`, `docs/RELEASE_CHECKLIST.md`, `deployment/container/README.md` | Checks and staging commands call the API without credentials. | Update them (`T4.1`). |
| Trial during planning | Starting the application from this checkout loads the local `.env`, which can name the shared identity database. The trial opened a connection there; its only identity request was malformed and rejected, so nothing was written. | Tests must override the configuration dependencies or use the disposable database. |

## Scope

**In scope:** caller authentication and grants; log fixes for `R-5` and `R-6`; credential support in Shape Shifter and the operator script; staging validation; production rollout; the related documentation.

**Out of scope:** request and batch limits (Phase 4); CORS settings (Phase 5); user accounts; the SIMS Client; OpenRefine; repairing `/whoami`, which already fails with 500.

**Affected:** every HTTP client of the service. Requests gain an `Authorization` header, and responses can be 401 or 403. Successful responses and database schemas do not change.

## Work Breakdown

Areas 1 and 2 can run in parallel. Area 3 needs the header format from `T1.2`, but its client changes are harmless with the current service, which ignores the header. Area 4 needs Areas 1–3. Stop and report if a result conflicts with this plan.

### Area 1: Enforce authentication and grants

**Objective:** Every request except the health check needs a known token and the grant for its operation.

**Affected code:** `src/api/caller_auth.py` `NEW`, `main.py`, `config/config.yml`, `deployment/container/.env.example`, tests.

**Dependencies:** None.

* [x] `T1.1` **Change:** Load callers from configuration.
  * **Target:** `src/api/caller_auth.py` `NEW`: `Grant`, `ApiCaller`, `CallerPolicy`.
  * **Current → required:** No caller configuration → a list of callers, each with a name, grants, and token hashes.
  * **Implementation:**
    * `Grant` is a `StrEnum` with the values in the grant matrix.
    * `CallerPolicy.from_config()` reads `api_access:callers`. Each entry has `name`, `grants`, and `token_sha256`, a list of at most two values. Empty values are unused slots.
    * `CallerPolicy.authenticate(token: bytes)` hashes the token with SHA-256, compares it with every configured hash using `hmac.compare_digest`, and returns the caller or `None`.
    * Ignore an entry completely when it is not a mapping, has no name, has an unknown grant, has a list field that is not a list, or has a hash that is not 64 hexadecimal characters. Ignore all entries that share a name or a hash. Log one warning with the entry's position, its name if valid, and the reason. Never log values.
    * A caller without a hash is disabled. Missing or unreadable configuration gives an empty policy, which refuses everyone.
  * **Constraints:** The client list is configuration only, so that a reconciliation-only caller needs no code change.
  * **Validation:** `V-1`.

* [x] `T1.2` **Change:** Check every request before the application sees it.
  * **Target:** `src/api/caller_auth.py::CallerAuthMiddleware` and `ROUTE_GRANTS` `NEW`; `main.py`.
  * **Current → required:** Open routes → 401 without a valid token, 403 without the grant.
  * **Implementation:**
    * `ROUTE_GRANTS` maps each method and path template to one grant. Match with `starlette.routing.compile_path`. Treat `HEAD` as `GET`.
    * Let `GET /is_alive` through on an exact match. Let `lifespan` events through and close websocket connections.
    * Require exactly one `Authorization: Bearer <token>` header. Otherwise answer 401 with `WWW-Authenticate: Bearer` and a fixed `detail`.
    * Answer 403 when the caller lacks the grant, or when the method and path are not in the table.
    * Log each refusal as a warning with the reason, caller name if known, method, path template (or `unlisted path`), and client address. Do not log headers, query strings, or raw paths.
    * In `main.py`, load the policy in `lifespan` after `setup_config_store()` and store it in `app.state.caller_policy`. The middleware refuses everything while it is missing. Add the middleware after `CORSMiddleware`, so that it runs first.
  * **Constraints:** Do not read the request body. Leave the `X-SIMS-Caller` and `X-SIMS-Caller-Token` check in `register_scope_contracts` unchanged; both checks must pass. Browser preflight requests get 401, because no browser client is approved.
  * **Validation:** `V-1`, `V-2`.

* [x] `T1.3` **Change:** Add the callers to the configuration.
  * **Target:** `config/config.yml`, new `api_access` block; `deployment/container/.env.example`.
  * **Implementation:** Add `shape-shifter`, `sims-operator-1`, and `sims-operator-2` with the grants in `D-8`. For example:

    ```yaml
    api_access:
      callers:
        - name: "shape-shifter"
          grants: ["reconciliation", "sims.resolve", "..."]
          token_sha256:
            - "${API_TOKEN_SHA256_SHAPE_SHIFTER}"
            - "${API_TOKEN_SHA256_SHAPE_SHIFTER_NEXT}"
    ```

    Write out the full grant list. Add the six variables to `.env.example` with empty values.
  * **Constraints:** Empty values must disable a caller, so that a copied example never opens access.
  * **Validation:** `V-1`.

* [x] `T1.4` **Change:** Test enforcement and adapt the existing tests.
  * **Target:** `tests/api/test_caller_auth.py` `NEW`; `tests/conftest.py`; `tests/identity/test_api.py`, `test_scope_contracts_api.py`, `test_capabilities.py`, `test_reconciliation_contract_integration.py`, which use the application from `main.py`.
  * **Implementation:** Add a fixture that installs a policy with a test caller and restores the earlier state, and send its token in the existing tests. New cases:

    | Case | Expected |
    |---|---|
    | Every operation in `app.openapi()` and every documentation route | Has an entry in `ROUTE_GRANTS`, except `/is_alive` |
    | Each route without a token, with a wrong token, with two `Authorization` headers, with another scheme, or with a token in the URL | 401; the service mock is not called |
    | Each SIMS operation with only its own grant, and with every grant except its own | Allowed; 403 without a service call |
    | Malformed JSON without a token | 401, not 422 |
    | No policy, empty policy, or caller with empty hashes | 401 |
    | Current and next token; then the current one removed | Both work; then only the next one works |
    | Reconciliation-only caller added in configuration | All reconciliation routes allowed; every SIMS route 403 |
    | Operator caller | Its three reads allowed; everything else 403 |
    | Contract registration with the grant and a wrong registration token or prefix; with a valid registration token and no grant | 403 in each case |
    | Unlisted path, `/is_alive/`, `//is_alive`, `OPTIONS` | Refused |
    | Each kind of invalid entry in `T1.1` | Caller refused; warning without values |

  * **Constraints:** Do not weaken the middleware for tests. Override the configuration dependencies, so that no test loads the local `.env`.
  * **Validation:** `V-1`, `V-2`, `V-3`.

**Completion evidence:** `V-1` and `V-2` pass.

### Area 2: Keep secrets and request data out of the logs

**Objective:** Logs help with troubleshooting but contain no tokens and no full request data.

**Affected code:** `src/identity/contracts.py`, `src/utility.py`, `src/reconcile.py`, `src/api/router.py`, `config/config.yml`, tests.

**Dependencies:** None.

* [x] `T2.1` **Change:** Report invalid registration entries without their contents.
  * **Target:** `src/identity/contracts.py::_to_callers`, `ContractRegistrationPolicy.from_config`; `src/api/identity_router.py::register_scope_contracts`.
  * **Implementation:** Log the entry's position and the reason: not a mapping, no name, or no valid scope prefixes. Include the name only when the entry is a mapping and has one. Accept `scope_prefixes` only as a list, and accept the caller collection only as a list. When the configuration cannot be read, log the exception type only. Log a warning for each refused registration with the reason, and the caller name only when it is a configured one.
  * **Constraints:** Keep the current 403 responses and `detail` texts, which the operations guides quote.
  * **Validation:** `V-4`.

* [x] `T2.2` **Change:** Stop logging variable values and full queries.
  * **Target:** `src/utility.py::configure_logging`; `config/config.yml`, `logging`; `src/reconcile.py::reconcile_queries`; `src/api/router.py::reconcile` and `flyout_entity`.
  * **Implementation:** Set `diagnose` to `False` for every handler, even when the configuration says `true`. Keep `backtrace`. Change the configuration file to match. Log the query ID, type, and limit instead of the query. For invalid queries, log the query ID and exception type.
  * **Constraints:** Do not change response bodies. Update the assertions in `tests/test_utility.py::TestConfigureLogging`.
  * **Validation:** `V-4`, `V-3`.

* [x] `T2.3` **Change:** Test log contents.
  * **Target:** `tests/test_log_redaction.py` `NEW`; `tests/identity/test_contracts.py`.
  * **Implementation:** Capture Loguru output with recognizable test tokens. Cover registration entries with a missing name, missing prefixes, string prefixes, a plain string, and a list; an invalid `api_access` entry; a refused bearer token and a refused registration token; and an exception raised in a function that has a token in a local variable, with `diagnose: true` in the configuration. Assert that no token or query text appears and that the expected warning does.
  * **Validation:** `V-4`.

**Completion evidence:** `V-4` passes.

### Area 3: Add credentials to the clients

**Objective:** Shape Shifter and the operator script send their tokens.

**Affected code:** `sead_shape_shifter` backend, script, and documentation; `scripts/sims_operator.py` here.

**Dependencies:** The header format in `T1.2`.

* [x] `T3.1` **Change:** Send the token from Shape Shifter.
  * **Target:** In `sead_shape_shifter`: `backend/app/core/config.py` (new `AUTHORITY_SERVICE_TOKEN: SecretStr | None`), `backend/app/clients/sims_client.py`, `backend/app/clients/reconciliation_client.py`, `backend/app/services/ingester_runtime.py::_build_sims_adapter`, `backend/app/api/v1/endpoints/reconciliation.py::get_reconciliation_service`, `scripts/project/auto_reconcile.py`.
  * **Implementation:** Give both clients an optional `api_token` and set the `Authorization` header when `_get_client` creates the HTTP client. In `auto_reconcile.py`, pass the token only when the address equals `RECONCILIATION_SERVICE_URL`. An unset or empty token sends no header.
  * **Constraints:** Keep the registration headers. Do not follow redirects, so the token cannot be forwarded. Do not log the token.
  * **Validation:** `V-5`.

* [x] `T3.2` **Change:** Test and document the Shape Shifter setting.
  * **Target:** In `sead_shape_shifter`: `backend/tests/test_sims_client.py`, `backend/tests/test_reconciliation_client.py`, `.env.example`, `deployment/container/resources/backend.env.example`, `docs/OPERATIONS.md` ("Set Up the SIMS Integration").
  * **Implementation:** Test that both clients send the header on GET and POST, that registration sends all three headers, that no header is sent without a token, and that the token is absent from logs. Document `SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN`, and add the header to the settings check in step 6.
  * **Validation:** `V-5`.

* [x] `T3.3` **Change:** Send the token from the operator script.
  * **Target:** `scripts/sims_operator.py`, `tests/test_sims_operator.py`.
  * **Implementation:** Read the token from `~/.config/sead/sims-operator-token`, or from the file named by `--token-file`. Exit 1 with one line on standard error, before connecting, when the file is missing, empty, readable by group or others, or contains more than one line. Send the token in the `Authorization` header. Test these cases, the header, and that the token never appears in the output.
  * **Constraints:** Standard library only. Do not accept the token as an argument value. Keep the three read commands and the fixed address.
  * **Validation:** `V-6`.

**Completion evidence:** `V-5` and `V-6` pass, and a Shape Shifter release contains `T3.1`.

### Area 4: Document, validate, and roll out

**Objective:** Enforcement runs in production, approved clients work, and operators can rotate and revoke tokens.

**Affected code:** `docs/OPERATIONS.md`, `docs/RELEASE_CHECKLIST.md`, `docs/DESIGN.md`, `docs/SIMS/OPERATIONS.md`, `docs/DEVELOPMENT.md`, `README.md`, `deployment/container/README.md`; results in this document; readiness entries in the phase plan.

**Dependencies:** Areas 1–3.

* [x] `T4.1` **Change:** Update the documentation.
  * **Target:** The files listed above.
  * **Implementation:**
    * `docs/OPERATIONS.md`: a "Caller Access" section with the grant matrix, the health-check exception, and these procedures:
      * **Provision:** the person who will hold the token generates it with `openssl rand -hex 32`, stores it in a file or setting with mode `600`, and gives only the output of `printf %s "$TOKEN" | sha256sum` to the service operator.
      * **Rotate:** put the new hash in the `_NEXT` variable and restart the service; change the client's token and restart it; move the new hash to the first variable, empty `_NEXT`, and restart the service.
      * **Revoke:** empty both variables, restart, and confirm 401.
    * Tokens travel only on the deployment host or inside the SSH tunnel.
    * Change the Shape Shifter check so that it sends the token and reads `/identity/capabilities` only for SIMS. Add credentials to the other documented requests and to the staging setup.
    * Rollback: a release without caller authentication must not be used. Until a second release with authentication exists, run `make down` and fix the problem in a new release.
    * `docs/DESIGN.md`: replace the two statements that the service has no authentication.
    * `README.md` and `docs/DEVELOPMENT.md`: state that OpenRefine cannot connect, because it does not send a token.
  * **Validation:** `V-9`.

* [x] `T4.2` **Change:** Validate in staging.
  * **Target:** The disposable staging instance.
  * **Implementation:** Start it as described in the Phase 2 task plan, with a pre-release image tag that contains Areas 1 and 2, the new `config.yml`, and tokens used only in staging. Point test Shape Shifter at it, with a version that contains `T3.1`. Run `V-7` and `V-8`, and try the rotation and revocation procedures as written.
  * **Constraints:** Use the disposable identity database only. Afterwards stop the instance and restore the test Shape Shifter addresses (`D-7`).
  * **Validation:** `V-7`, `V-8`.
  * **Result, 2026-12-29:** Passed with the `staging` image of `9e63908` and Shape Shifter 2.19.0; see [Results](#results). Afterwards staging was stopped and test Shape Shifter got its earlier addresses back. It keeps a read-only connection to SEAD for change request dry runs.

* [x] `T4.3` **Change:** Roll out to production.
  * **Target:** Production Shape Shifter and Authority Service.
  * **Implementation:** In this order:
    1. Deploy the Shape Shifter release with its token set. Confirm that it still works; the current service ignores the header.
    2. Give the operators the new script and collect their token hashes.
    3. Add the hashes to the service `.env`, and the `api_access` block and logging change to the mounted `config.yml`. The current release ignores them.
    4. Deploy the enforcing release and run `V-10`.
  * **Constraints:** Do not start step 4 while any client in the matrix is untested. If a client fails afterwards, correct its token or configuration; do not deploy an older release.
  * **Validation:** `V-10`.
  * **Progress, 2026-12-29:** Shape Shifter 2.19.0 with its token, and then Authority Service v2.5.0 with the `api_access` block, run in production. One operator has a token. `V-10` has passed; see [Production results](#production-results). The outside test passed from both locations the same day, and `binding-set` returned the first binding set in production.
  * **Decision, 2026-12-29:** The maintainer decided that there is only one operator for now, so `V-10` does not need a second one. The entry `sims-operator-2` stays in `config.yml` without a hash, so the service refuses that caller. Before a second operator starts, issue a token as "Caller Access" in `docs/OPERATIONS.md` describes, and run the operator commands with it.

* [x] `T4.4` **Change:** Record the results.
  * **Target:** This document; Phase 3 and Phase 4 readiness in the phase plan; `R-1`, `R-5`, and `R-6` in the Phase 1 risk record.
  * **Constraints:** Do not close `R-6` when `V-4` and `V-8` pass. They do not cover the query text that is still logged (see [Results](#results)). `R-6` stays open until the maintainer decides to remove that logging or accepts it, with a date. If it is removed in this phase, add a staging check that sends a distinctive query text and searches the application and access logs for it.
  * **Validation:** `V-9`.
  * **Decision, 2026-12-29:** The maintainer accepts `R-6` as it is: the query text listed under [Results](#results) stays in the logs, as an exception to "unnecessary request data" in `PH3-AC-3`. The logs contain no tokens. No further staging check is needed, because nothing is removed.
  * **Result, 2026-12-29:** `R-1` and `R-5` are closed, and `R-6` is accepted. Phase 3 is complete, and Phase 4 is not ready.

**Completion evidence:** `V-7`–`V-10` have a recorded date and outcome.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH3-AC-1` | `T1.1`–`T1.4`, `T3.1`–`T3.3`, `T4.1`–`T4.3` | `V-1`, `V-5`, `V-6`, `V-8`, `V-9`, `V-10` | Every route refused without a valid token and grant; rotation and revocation tried in staging |
| `PH3-AC-2` | `T1.1`–`T1.4`, `T3.1`, `T3.3`, `T4.2`, `T4.3` | `V-1`, `V-2`, `V-3`, `V-7`, `V-8`, `V-10` | Each grant allows only its operation, in two scopes; SIMS and reconciliation regressions pass |
| `PH3-AC-3` | `T1.2`, `T2.1`–`T2.3`, `T4.2`, `T4.4` | `V-4`, `V-8` | No token in test, container, or file logs; warnings present |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline, 2026-12-29 |
|---|---|---|---|---|---|
| `V-1` | Enforcement | `uv run pytest tests/api/test_caller_auth.py -v` | `PH3-AC-1`, `PH3-AC-2` | All cases in `T1.4` pass | Not run: file is new |
| `V-2` | API regression | `uv run pytest tests/identity/test_api.py tests/identity/test_scope_contracts_api.py tests/identity/test_capabilities.py tests/api tests/test_suggest.py` | `PH3-AC-2` | Pass, with the same responses for an authorized caller | Pass; one existing skip, for `/whoami` |
| `V-3` | Full suite and code quality | `make test`; `uv run ruff check src tests main.py`; `uv run black --check src tests main.py`; `uv run pylint src tests main.py` | Existing behavior | No new failures or findings | Not run today. Phase 2 recorded 1718 passed, 126 skipped |
| `V-4` | Log contents | `uv run pytest tests/test_log_redaction.py tests/identity/test_contracts.py tests/test_utility.py -v` | `PH3-AC-3` | No tokens or query text; warnings present | Existing two files pass; the new file does not exist |
| `V-5` | Shape Shifter clients | In `sead_shape_shifter`: `uv run pytest backend/tests/test_sims_client.py backend/tests/test_reconciliation_client.py -v`, then `make lint` | `PH3-AC-1` | Pass, including the new header cases | Tests pass; `make lint` not run |
| `V-6` | Operator script | `uv run pytest tests/test_sims_operator.py -v` | `PH3-AC-1` | Pass, including the token-file cases | Pass, without token cases |
| `V-7` | Identity regression on a disposable database | Set up the database as in [DEVELOPMENT.md](../../DEVELOPMENT.md#disposable-database-for-integration-tests), then `SIMS_INTEGRATION_DB=1 uv run pytest -o addopts='' -q tests/identity/test_reconciliation_contract_integration.py tests/identity/test_service_integration.py` | `PH3-AC-2` | Atomicity, idempotency, shared-identity, and reconciliation cases pass | Not run: needs the disposable database |
| `V-8` | Combined staging check (`VM-3`, `VM-4`) | Method below | `PH3-AC-1`, `PH3-AC-2`, `PH3-AC-3` | As stated below | Not run: staging is stopped |
| `V-9` | Documentation | Compare with `T4.1`; `grep -rnE 'curl\|httpx' docs/OPERATIONS.md docs/RELEASE_CHECKLIST.md deployment/container/README.md` | `PH3-AC-1` | Every request except `/is_alive` and the outside test sends a token; no secrets or names | Fail: no request sends a token |
| `V-10` | Production, reads only | Method below | `PH3-AC-1`, `PH3-AC-2` | As stated below | Not run |

**Staging check (`V-8`).** Use separate staging callers and record each result.

1. For each of the ten SIMS operations, send a valid request with a caller that has only that grant, and with one that has all other SIMS grants. The first succeeds and the second gets 403. Send the refused request first, while the valid request would still change data. Before and after each refused request, compare the row counts of all identity tables, which show inserts, and the full contents of the rows that the request would change, which show updates: `lifecycle_state`, `confirmed_at`, and `change_request_name` in `binding_sets`; `lifecycle_state` and `content_hash` in `tracked_identities`; and `next_internal_id` in `internal_id_allocators`. Nothing may differ.
2. Repeat the resolve, binding-set, and change-detection requests in two scopes: `sead://admin`, and a provider scope with a registered contract. Include one binding set without a submission, inserted directly into the disposable database if the API cannot create it.
3. Register a contract with a wrong registration token and with a scope outside the permitted prefix. Both get 403, even with the grant.
4. Add a reconciliation-only caller in `config.yml` and restart. `GET /reconcile` works, and every SIMS operation gets 403. Remove the caller afterwards.
5. From test Shape Shifter, run a reconciliation and a change request run. Run the three operator commands through the tunnel.
6. Rotate and revoke one token with the documented procedure.
7. Remove the `api_access` block and restart. Everything except `/is_alive` gets 401. Restore the block.
8. Add one invalid entry of each kind to both caller lists and restart. Then search the container output and log files for every token, for example with `grep -rFf <file with the tokens> ~/container/logs`. There must be no match, and one warning per invalid entry.

**Production check (`V-10`).** Without a token, `GET /is_alive` gives 200, and `/docs`, `/openapi.json`, `/reconcile`, and `/identity/capabilities` give 401. The updated Shape Shifter check and the three operator commands succeed. An operator token gets 403 from `/reconcile`. Also run the outside test in the [checks after a routing change](../../OPERATIONS.md#checks-after-a-routing-change) from both outside locations, even though the rollout does not change routing: `P-AC-1` requires it after production cutover. Record its result together with the Shape Shifter and operator results. The rollout is not complete while any of them is missing.

### Results

Released in Authority Service v2.5.0 and Shape Shifter 2.19.0. Most checks ran in the working trees before the changes were committed, on top of `32850bb` here and `ceee008a` in `sead_shape_shifter`. `V-8` and the last run of `V-7` used the committed code of `9e63908`, and `V-10` used the production service with v2.5.0.

| ID | Date | Outcome |
|---|---|---|
| `V-1` | 2026-12-29 | Pass: 58 passed |
| `V-2` | 2026-12-29 | Pass: 426 passed; one existing skip, for `/whoami` |
| `V-3` | 2026-12-29 | Pass: 1804 passed, 126 skipped. No findings from `ruff`, `black`, or `pylint` |
| `V-4` | 2026-12-29 | Pass: 129 passed |
| `V-5` | 2026-12-29 | Pass, and `make lint` has no findings. The whole backend suite also passes: 3984 passed, 72 skipped |
| `V-6` | 2026-12-29 | Pass: 23 passed |
| `V-7` | 2026-12-29 | Pass: 48 passed, none skipped, twice in a row on one disposable database with the current identity policy. An earlier run the same day failed and hung, with and without this phase's changes. The service tests expected automatic confirmation, which `46384e9` turned off, and used the connection pool from another event loop. They now confirm binding sets explicitly and share the pool's event loop. The database was set up with a temporary copy of the helper script, because of the `setup` problem listed below. Repeated the same day on the files of `9e63908`: 48 passed, none skipped |
| `V-8` | 2026-12-29 | Pass, all eight items; see [Staging results](#staging-results) |
| `V-9` | 2026-12-29 | Pass. Requests without a token are `/is_alive`, the outside test, and the release checklist's check that such requests get 401 |
| `V-10` | 2026-12-29 | Pass; see [Production results](#production-results) |

The service was also run locally on a loopback port with the disposable database. Requests without a token got 401, and an operator token got 403 from `/reconcile`. The operator script read the capabilities and scopes, and Shape Shifter's clients read the capabilities and reconciled a site. The logs contained no token and no query text. This does not replace `V-8`.

Found during implementation, and not changed because they are outside the named deliverables:

- `src/scripts/check_identity_policy.py --url` sent no token, so it could not check a service that enforces authentication. Fixed by [#185](https://github.com/humlab-sead/sead_authority_service/pull/185), which added `--token-file`; v2.5.0 contains it.
- `make fetch-openrefine-manifest` and `make fetch-openrefine-manifest-types` send no token, so they get 401.
- `src/suggest.py` logs the search text of suggest requests. The LLM, RAG, and translation code also logs query text. The access log of the web server contains query strings. `T2.2` covers only `/reconcile` and `/flyout/entity`, so this part of `R-6` remained. The maintainer accepted it on 2026-12-29 (`T4.4`).
- The staging setup in `deployment/container/README.md` creates an ID allocator only for `site`, so a change request run with other entity types cannot get IDs there.
- `scripts/verify_sims_identity_candidates.sh setup` stops when the archive has indexes that use the `authority` schema.

#### Staging results

`V-8` ran on 2026-12-29 with the `staging` image of `9e63908`, the disposable identity database, and Shape Shifter 2.19.0 on the test instance.

| Item | Outcome |
|---|---|
| 1–4, 7, 8 | Pass. A script made 138 checks, and none failed. It compared the full contents of all identity tables before and after each refused request. |
| 5, Shape Shifter | Pass. A search for three sites gave candidates for each. A change request run with made-up data registered two contracts, created one submission and three feature types, and confirmed its binding set. No request was refused. |
| 5, operator commands | Pass. All three worked through an SSH tunnel from another computer, and the service log shows the requests. |
| 6 | Pass. During the overlap both tokens worked. After the move only the new one did, and after the revocation both got 401. |
| 8, repeated at the end | Pass. None of the five tokens used in items 5 and 6 was in the logs of the service or of Shape Shifter. |

#### Production results

`V-10` ran on 2026-12-29, with reads only. Everything except the outside test ran on the deployment host. The service ran v2.5.0, and its `config.yml` equals the file of that release.

| Part | Outcome |
|---|---|
| Requests without a token | Pass. `/is_alive` gives 200. `/docs`, `/openapi.json`, `/reconcile`, `/identity/capabilities`, and `/identity/scopes` give 401. |
| Shape Shifter check | Pass. All three requests give 200 with Shape Shifter's own token, and reconciliation is ready. |
| Operator commands, first operator | Pass. `capabilities` and `scopes` work. `binding-set` gave 404 for a UUID that does not exist, and later returned the first binding set in production, which the identity cutover in `sead_shape_shifter` (phase 7, `T5.1`) created the same day. |
| Operator token on other paths | Pass. `/reconcile`, `/docs`, and `/identity/scope-contracts` give 403. |
| Log | The startup log has no warning about a caller. Each refusal is logged with its reason. The operator token is not in the log. |
| Operator commands, second operator | Not needed: there is one operator for now (`T4.3`). The caller `sims-operator-2` has no token hash and is disabled. |
| Outside test, organization network | Pass, 2026-12-29, with the [outside test runbook](../../OUTSIDE_TEST.md). The service port gave no response on the three public names and on the internal name. Ports 80 and 443 answered 404 on the public names, not the service, and the SSH control on the internal name answered. |
| Outside test, outside that network without VPN | Pass, 2026-12-29, with the same runbook. The service port gave no response on the three public names. Ports 80 and 443 answered 404, not the service. |

Limits of the change request run:

- The disposable database had no ID allocators except the one for `site`. Allocators for the other types were added by hand, with IDs far above those in SEAD. The package must not be deployed.
- The run did not use `sims.binding_sets.associate`, because the Dispatch form has no field for a change request name. Item 1 covers that operation.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Authentication and grants | `src/api/caller_auth.py` `NEW`, `main.py` | `T1.1`, `T1.2` | `V-1` passes |
| Caller configuration | `config/config.yml`, `deployment/container/.env.example` | `T1.3` | `V-1`, `V-8` pass |
| Enforcement tests | `tests/api/test_caller_auth.py` `NEW`, `tests/conftest.py`, existing API tests | `T1.4` | `V-1`, `V-2` pass |
| Log fixes and tests | `src/identity/contracts.py`, `src/api/identity_router.py`, `src/utility.py`, `src/reconcile.py`, `src/api/router.py`, `config/config.yml`, `tests/test_log_redaction.py` `NEW`, `tests/identity/test_contracts.py`, `tests/test_utility.py` | `T2.1`–`T2.3` | `V-4` passes |
| Shape Shifter credential support | Files in `T3.1` and `T3.2`, in `sead_shape_shifter` | `T3.1`, `T3.2` | `V-5` passes; released |
| Operator script with token | `scripts/sims_operator.py`, `tests/test_sims_operator.py` | `T3.3` | `V-6` passes |
| Access, secret, and rollback procedures | Documentation files in Area 4 | `T4.1` | `V-9` passes |
| Validation record | This document, the phase plan, and the Phase 1 risk record | `T4.2`–`T4.4` | `V-7`–`V-10` recorded |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done, released in v2.5.0 | None | `V-1`, `V-2` pass |
| Area 2 | Done, released in v2.5.0 | None | `V-4` passes |
| Area 3 | Done | Header format from `T1.2` | `V-5`, `V-6` pass; Shape Shifter 2.19.0 contains `T3.1` |
| Area 4 | Done | Areas 1–3 | `T4.1`–`T4.3` are done: v2.5.0 runs in production and `V-10` has passed. `T4.4` is done |

## Definition Of Done

- [x] `D-8`–`D-10` have an approver and a date.
- [x] All three acceptance criteria have recorded results.
- [x] `V-1`–`V-10` have been run, with date and outcome recorded.
- [x] SIMS and reconciliation regressions pass for authorized callers.
- [x] Rotation and revocation have been tried in staging with the documented procedure.
- [x] Production Shape Shifter and the operator work with their own tokens.
- [x] The rollback text excludes releases without caller authentication.
- [x] The staging instance is stopped, and test Shape Shifter has its earlier addresses.
- [x] Documentation, the phase plan, and the risk record match the results.
- [x] No tokens, hashes, addresses, or operator names are recorded.

## Risks And Open Questions

No open question affects the implementation.

- **The first enforcing release has no acceptable earlier release to return to.** A serious fault means stopping the service until it is fixed. Complete staging first, and deploy when a short interruption of Shape Shifter reconciliation and change requests is acceptable.
- **Local OpenRefine use stops.** `README.md` and `make dev-serve` support OpenRefine against a local service, and OpenRefine does not send this token. The proposal forbids an anonymous bypass, so this plan adds none, not even for development. The proposal describes a [future path for OpenRefine](./SECURITY_HARDENING.md#future-path-for-openrefine); it needs its own approval.
- **A mounted `config.yml` is not updated automatically.** Without the `api_access` block, the new release refuses every caller. This is safe but interrupts clients, so `T4.3` changes the configuration first.
- **Caller tokens do not identify Shape Shifter users.** The service sees one Shape Shifter caller. Which of its users may write to SIMS remains Shape Shifter's own check.
- **Two tokens are needed for contract registration.** An operator can mix them up. The variable names and the setup guide must keep them apart.
