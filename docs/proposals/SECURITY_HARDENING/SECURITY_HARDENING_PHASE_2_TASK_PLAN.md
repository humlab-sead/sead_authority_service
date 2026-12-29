# SEAD Authority Service Security Hardening: Phase 2 Task Plan

## Phase Summary

**Phase:** 2, Complete Private Access Paths

**Goal:** Contain staging, give approved operator clients a private path, and keep containment through rollout and rollback.

**Readiness:** Validated, 2026-12-28. The staging setup, release rollback, and registration check were tried in disposable local containers during planning. The deployment accounts were read during planning, but nothing was changed on them. All tasks and checks are complete, 2026-12-29.

**Sources:** [approved proposal](./SECURITY_HARDENING.md) (`P-AC-1`, `P-AC-8`), [phase plan](./SECURITY_HARDENING_PHASE_PLAN.md) (Phase 2, `VM-2`), and the completed [Phase 0](./SECURITY_HARDENING_PHASE_0_TASK_PLAN.md) and [Phase 1](./SECURITY_HARDENING_PHASE_1_TASK_PLAN.md) task plans.

**Needed to carry it out:**

- An operator on the deployment host who has `sudo`, including access to the staging and Shape Shifter deployment accounts. `sync-to-deploy` needs `sudo` to the staging account without a password prompt.
- The two test locations from Phase 0: a host on the organization network, and a device outside it without VPN.
- An SSH login to the deployment host, for the tunnel.

**Constraints:**

- Keep the production firewall rules, port, and Shape Shifter address unchanged. Do not reload, restart, or stop `nftables.service`; this could remove Docker's rules.
- The staging instance is disposable. It must never use the shared identity database and must not start at boot.
- Send identity writes only to staging. `POST /identity/*` is not a production-safe check.
- This repository is public. Record results without port numbers, IP addresses, or credentials.
- Do not enable OpenRefine access.

**Acceptance criteria:**

1. [x] `PH2-AC-1` (from `P-AC-1`, `P-AC-8`) Staging has no public API path and approved backend and SIMS operator connections work on documented private paths. After production cutover and each routing-changing rollback, recorded checks show the public hostname and published host port are unreachable from outside the trusted network, including applicable IPv4, IPv6, and alternate proxy paths; approved clients complete non-destructive operations.
2. [x] `PH2-AC-2` (from `P-AC-1`, `P-AC-8`) The rollout and rollback procedure does not restore public access or bypass the existing contract-registration check. Missing client access or test locations block completion of the applicable cutover validation.

## Repository Findings

**Repository basis:** branch `security-hardening-december-2026`, commit `dce4b31`, 2026-12-28, no uncommitted changes. The staging account and the production and test accounts of both services were read on the same day, without changes. Firewall and outside-access facts come from the Phase 0 and Phase 1 results.

| Evidence | Finding | Planning implication |
|---|---|---|
| Phase 1, `V-3` | The firewall drops incoming traffic by default and accepts neither the service port nor the database ports from other hosts. | A staging port is also blocked unless a rule accepts it. Check the chosen port (`V-3`). |
| Phase 1, Client inventory | Production Shape Shifter works on its internal path. | Production needs no routing change. The production cutover in this phase is the first recorded use of the operator script, with the full set of checks (`T4.3`). |
| Staging account, `/etc/subuid`, linger list | `~/container` and the user's systemd units do not exist. The account has a subordinate user ID range but does not linger, so it has no runtime directory for rootless Podman. | Enable lingering while the instance is needed (`T2.1`). |
| `deployment/scripts/sync-to-deploy` | Creates `.env` and `config/` on first use and installs the systemd unit without enabling it. | Use it for staging. Do not run `make service-enable`. |
| `deployment/container/podman-compose.yml` | Publishes the port on all interfaces. Compose uses the network `container_default` and keeps one that already exists. | Create the network first and put the disposable database on it. The service then finds the database by container name, and the database needs no published port. |
| `src/configuration/setup.py` | The service does not start without a reachable identity database. | Start the database first. |
| `schema/build_identity_sql.sh` | Writes one SQL file that installs `sead_identity` and grants access to the role `sead_authority`, if that role exists. | Create the role before running it. |
| Production account; `git diff v2.4.0..HEAD` | Production runs `v2.4.0`. Its `config/`, compose file, and Makefile are identical to this checkout, and `config/` is unchanged since `v2.4.0`. | Staging set up from this checkout matches production. |
| `deployment/container/.env.example` | It sets a host port that is already in use on the deployment host. With that port, staging cannot start, but requests to it reach the other service. | Choose another port, and send test writes only after `staging_runs` succeeds (`T2.2`, `T2.3`). |
| `src/identity/contracts.py::ContractRegistrationPolicy.authorize` | With no caller or no configured token, registration is refused. | A failed or partial configuration keeps registration closed. Check it with a wrong token, in staging only (`V-5`). |
| `src/api/identity_router.py` | `GET /identity/capabilities`, `/identity/scopes`, and `/identity/binding-sets/{uuid}` read only. | These are the operator script's three operations (`D-5`). |
| `docs/OPERATIONS.md`, `docs/RELEASE_CHECKLIST.md` | Both tell operators to terminate TLS at a reverse proxy. Neither mentions the firewall. No proxy route exists. | Following them would create the proxy path that this work excludes. Correct both (`T3.1`, `T3.2`). |
| `tests/test_create_change_pr.py` | Loads a script from `scripts/` by file path. | Use the same pattern for the new test. |
| Shape Shifter `docs/OPERATIONS.md`, "Set Up the SIMS Integration" | Settings are in `~/config/backend.env` and are read only when the container is created. In the test account, both addresses name a port where nothing listens, in the file and in the running container. | Restart test Shape Shifter after changing its addresses. |

**Trial during planning:** with `v2.4.0` and a disposable PostgreSQL 18, the service started and answered the three read operations. The registration check returned 403 on `v2.4.0`, after a rollback to `v2.3.0`, and with the token removed. `make down` left the database and network in place. The trial used one database for both settings and did not test the firewall, the Shape Shifter container, or the staging account.

## Scope

**In scope:** the operator script and its tests; the disposable staging instance; the test Shape Shifter service address; network access, rollout, and rollback documentation; containment and client checks in staging and production.

**Out of scope:** caller authentication, including token support in the script (Phase 3); request limits (Phase 4); firewall or NGINX changes; Shape Shifter code; OpenRefine.

**Affected:** operators get a read-only script. Test Shape Shifter gets a working service address while staging runs, and is restarted when that address changes. API contracts, database schemas, and production settings do not change.

### Decision

| ID | Decision | Reason |
|---|---|---|
| `D-7` | When the disposable instance is stopped or removed, test Shape Shifter goes back to its earlier address, where nothing listens. It does not use the production service. | Change request runs from the test system would otherwise allocate permanent IDs in the shared identity database. This keeps today's behavior. The maintainer can replace this decision without affecting the other tasks, because only the two address settings in `T2.4` would change. |

## Work Breakdown

Areas 1–3 can be done in any order. Area 4 needs all three. Stop and report if a result conflicts with this plan.

Changes under `scripts/` and `tests/` must reach `dev` through a pull request.

### Area 1: Build the temporary operator script

**Objective:** An operator can read SIMS data through the private path, and the script can do nothing else.

**Affected code:** `scripts/sims_operator.py` `NEW`, `tests/test_sims_operator.py` `NEW`.

**Dependencies:** None.

* [x] `T1.1` **Change:** Add the read-only script.
  * **Target:** `scripts/sims_operator.py` `NEW`.
  * **Current → required:** No operator tool exists → one script with three read commands.
  * **Implementation:**
    * Usage: `python3 scripts/sims_operator.py --port PORT capabilities | scopes | binding-set UUID`. `--port` is required.
    * Connect with `http.client.HTTPConnection("127.0.0.1", port, timeout=10)`. This module ignores proxy settings and does not follow redirects, so requests stay on the local machine or in the tunnel.
    * Send only `GET`, to `/identity/capabilities`, `/identity/scopes`, or `/identity/binding-sets/{uuid}`. Parse the argument with `uuid.UUID`, so that it cannot change the path.
    * On status 200, print the JSON indented to standard output and exit 0. On any other status, print the status and the response's `detail` to standard error and exit 1. On a connection error, timeout, or invalid JSON, print one line to standard error and exit 1. `argparse` exits 2 for wrong arguments.
    * State in the module docstring that the script is temporary, reads only, and is retired when the SIMS Client is verified.
  * **Constraints:** Use only the standard library, so that operators can copy the single file to their own computer. Do not add an option for another host, a write operation, or the reconciliation API. Do not add token support; Phase 3 adds it, and it must not be a command argument.
  * **Validation:** `V-1`, `V-2`.

* [x] `T1.2` **Change:** Test the script.
  * **Target:** `tests/test_sims_operator.py` `NEW`.
  * **Implementation:** Load the script by file path. Run it against an `http.server` stub on a free `127.0.0.1` port that records each request's method and path. Cover:

    | Case | Expected |
    |---|---|
    | Each of the three commands | One `GET` to the exact path, JSON on standard output, exit 0 |
    | 404 with a `detail` | Status and detail on standard error, nothing on standard output, exit 1 |
    | 200 with a body that is not JSON | One error line, exit 1 |
    | 302 to another path | Exit 1, and no second request |
    | Port where nothing listens | One error line without a traceback, exit 1 |
    | `binding-set ../scopes`, missing `--port`, unknown command | Exit 2, and no request |
    | `http_proxy` set to an unused address | The request still reaches the stub |

  * **Validation:** `V-1`.

**Completion evidence:** `V-1` and `V-2` pass.

### Area 2: Start the disposable staging instance

**Objective:** A staging service with its own identity database runs on the deployment host, and test Shape Shifter can call it.

**Affected code:** None. This area changes only the staging account and two test Shape Shifter settings.

**Dependencies:** None.

Run the commands in one shell on the deployment host, from the root of this repository:

```bash
STAGING_USER=test-authority-service.sead.se
as_staging() { (cd / && sudo -u "$STAGING_USER" -H bash -c "cd ~; export XDG_RUNTIME_DIR=/run/user/\$(id -u); $1"); }
# Succeeds only if the running staging container publishes $STAGING_PORT.
staging_runs() { [ -n "$STAGING_PORT" ] && as_staging "podman ps --filter name=sead-authority-service --format '{{.Ports}}'" | grep -q ":$STAGING_PORT->"; }
```

After each change to `SEAD_AUTHORITY_PORT`, set `STAGING_PORT` again with the command in `T2.3`.

* [x] `T2.1` **Change:** Prepare the staging account.
  * **Target:** `~/container` of the staging account.
  * **Current → required:** Not installed → runtime files, `.env`, and `config/` in place.
  * **Implementation:**

    ```bash
    sudo loginctl enable-linger "$STAGING_USER"
    deployment/scripts/sync-to-deploy "$STAGING_USER"
    as_staging 'podman info --format "{{.Host.Security.Rootless}}"'    # must print true
    ```

  * **Constraints:** Stop if `~/container` already exists; Phase 1 found none. If a container fails with `mount proc ... Operation not permitted`, run `podman system migrate` as the staging account. This stops that account's containers.
  * **Validation:** `V-4`.

* [x] `T2.2` **Change:** Create the identity database and the settings.
  * **Target:** Containers and `~/container/.env` of the staging account.
  * **Current → required:** No database and example settings → an empty `sead_identity` schema and complete settings.
  * **Implementation:**

    ```bash
    as_staging 'bash -s' <<'SH'
    set -eu; umask 077
    printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 16)" > identity-test.env
    . ./identity-test.env
    podman network create container_default
    podman run -d --name identity-test-db --network container_default --env-file identity-test.env docker.io/library/postgres:18
    until podman exec identity-test-db pg_isready -q -h 127.0.0.1 -U postgres; do sleep 1; done
    podman exec -i identity-test-db psql -X -q -U postgres -v ON_ERROR_STOP=1 <<SQL
    create role sead_authority login password '$POSTGRES_PASSWORD';
    create database sead_identity_test;
    SQL
    set_env() { sed -i "s|^$1=.*|$1=$2|" container/.env; grep -q "^$1=" container/.env || echo "$1=$2" >> container/.env; }
    set_env SEAD_AUTHORITY_ENVIRONMENT staging
    set_env SEAD_AUTHORITY_IMAGE_TAG v2.4.0
    set_env SEAD_AUTHORITY_CONTAINER_UID "$(id -u)"
    set_env SEAD_AUTHORITY_CONTAINER_GID "$(id -g)"
    P=SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE
    set_env ${P}_HOST identity-test-db
    set_env ${P}_PORT 5432
    set_env ${P}_DBNAME sead_identity_test
    set_env ${P}_USER sead_authority
    set_env ${P}_PASSWORD "$POSTGRES_PASSWORD"
    set_env SIMS_CONTRACT_REGISTRATION_TOKEN "$(openssl rand -hex 32)"
    SH
    schema/build_identity_sql.sh | as_staging 'podman exec -i identity-test-db psql -X -q -U postgres -d sead_identity_test'
    echo "insert into sead_identity.internal_id_allocators (entity_type, next_internal_id) values ('site', 1000)" \
      | as_staging 'podman exec -i identity-test-db psql -X -q -U postgres -d sead_identity_test'
    ```

    Remove the four leading spaces if you copy from the Markdown source; the `SQL` and `SH` end markers must start the line. Then edit `~/container/.env` as the staging account:
    * `SEAD_AUTHORITY_PORT`: a free host port. Replace the example value, which is already in use. `ss -ltn` lists the ports in use.
    * `SEAD_AUTHORITY_OPTIONS_DATABASE_*`: the same SEAD database and service role as production. Phase 1 (`V-7`) confirmed that this role cannot write there.
    * Leave the LLM and GeoNames placeholders, so that staging makes no calls to those services.

  * **Constraints:** Do not give `identity-test-db` a published port. Do not copy the production registration token or any production identity setting.
  * **Validation:** `V-4`.

* [x] `T2.3` **Change:** Start the service and create one test binding set.
  * **Target:** Staging service.
  * **Implementation:**

    ```bash
    STAGING_PORT=$(as_staging "sed -n 's/^SEAD_AUTHORITY_PORT=//p' container/.env")
    ss -ltnH "sport = :$STAGING_PORT"    # must print nothing; otherwise choose another port
    as_staging 'cd container && make pull && make up'
    as_staging 'cd container && make healthcheck && make status'    # repeat until the health check passes
    staging_runs && BINDING_SET=$(curl -fsS "http://127.0.0.1:$STAGING_PORT/identity/resolve" -H 'Content-Type: application/json' -d '{
      "scope_name": "sead://admin", "run_id": "phase-2-check", "submission_name": "phase 2 check",
      "requests": [{"entity_type": "site", "primary_signal": {"identity_type": "business_key", "identity_value": "site_name=Phase 2 check"}}]
    }' | python3 -c 'import json, sys; print(json.load(sys.stdin)["binding_set"]["binding_set_uuid"])')
    ```

  * **Constraints:** Run `V-4` before the `curl` command, which writes identity data. Do not remove the `staging_runs` condition: a passing health check does not prove that staging answered, because another service may use the port. Do not run `make service-enable`.
  * **Validation:** `V-4`, `V-5`.

* [x] `T2.4` **Change:** Point test Shape Shifter at staging.
  * **Target:** `~/config/backend.env` of the test Shape Shifter account, `SHAPE_SHIFTER_RECONCILIATION_SERVICE_URL` and `SHAPE_SHIFTER_SIMS_SERVICE_URL`.
  * **Current → required:** Both name a port where nothing listens → both are `http://host.docker.internal:<staging port>`.
  * **Implementation:** As that account, save the two current lines with `grep -E '^SHAPE_SHIFTER_(SIMS|RECONCILIATION)_SERVICE_URL=' ~/config/backend.env > ~/authority-urls.before`. Edit both values, then run `cd ~/container && make restart`.
  * **Constraints:** First confirm that nobody is using test Shape Shifter, because the restart interrupts it. Do not change the production Shape Shifter.
  * **Validation:** `V-6`.

**Completion evidence:** `V-4`, `V-5`, and `V-6` pass in staging.

### Area 3: Document network access, rollout, and rollback

**Objective:** An operator who follows the documentation keeps the service private.

**Affected code:** `docs/OPERATIONS.md`, `docs/RELEASE_CHECKLIST.md`, `deployment/container/README.md`.

**Dependencies:** None. Correct the text if Area 4 shows that a step is wrong.

* [x] `T3.1` **Change:** Document network access and containment-preserving rollback.
  * **Target:** `docs/OPERATIONS.md`: a new section "Network Access" after "Operational Assumptions and Invariants", the TLS item in that section, and "Rollback".
  * **Current → required:** The guide recommends a reverse proxy and does not mention the firewall → it describes the private paths and the checks that protect them.
  * **Implementation:** "Network Access" states:
    * The service publishes its port on all interfaces, and the host firewall is the only network barrier. Stopping `nftables.service`, or accepting the port or all traffic from a network, exposes the service.
    * The port cannot be bound to loopback, because the Shape Shifter container cannot reach it there.
    * The approved paths: Shape Shifter through `host.docker.internal`; operators through `ssh -N -L 18024:localhost:<port> <user>@<host>` and `scripts/sims_operator.py --port 18024`, or the script on the host itself. No proxy route is approved.
    * A routing change is any change to the port, published address, firewall, NGINX, DNS names, or the host. After a deployment that includes one, and after every rollback of one, run and record the outside test from both locations, the Shape Shifter test, and the operator script. A deployment is not complete while a location or client is unavailable. A 401 or 403 response from outside is a failure, because the service was reached.
    * The commands for the outside and Shape Shifter tests, copied from this plan and the Phase 0 plan.

    Replace the TLS item: the service serves plain HTTP; traffic leaves the host only inside the SSH tunnel. In "Rollback", add: use a release that was tested in staging with the current configuration; keep the port, firewall, and `SIMS_CONTRACT_REGISTRATION_TOKEN` settings; if containment fails, run `make down` first and investigate afterwards.
  * **Constraints:** Use placeholders for addresses and ports. The guide is already longer than its target length, so keep the section short.
  * **Validation:** `V-9`.

* [x] `T3.2` **Change:** Update the checklist and the staging instructions.
  * **Target:** `docs/RELEASE_CHECKLIST.md` sections 2, 8, and 9; `deployment/container/README.md`, "Separate staging instance on the same host".
  * **Current → required:** The checklist requires TLS at a proxy, and the README describes a permanent staging instance → both match the approved arrangement.
  * **Implementation:**
    * Checklist: replace the TLS item with "No proxy route or firewall rule exposes the service". In sections 8 and 9, add the routing-change checks with a link to "Network Access".
    * README: state that staging is disposable, uses its own identity database, and is not enabled at boot. Include the `T2.1`–`T2.3` setup and the removal commands below.
  * **Validation:** `V-9`.

**Completion evidence:** `V-9` passes.

### Area 4: Validate containment and access

**Objective:** Recorded checks show that both environments are private and that approved clients work, including after a rollback.

**Affected code:** Results in this document; readiness entries in the phase plan.

**Dependencies:** Areas 1–3.

* [x] `T4.1` **Change:** Test the running staging instance.
  * **Target:** Staging service.
  * **Implementation:** Run `V-3`, `V-6`, `V-7`, and `V-8` with the staging port.
  * **Constraints:** If an outside test reaches the service, run `make down` as the staging account at once and report it. Do not change the firewall to make a test pass.
  * **Validation:** `V-3`, `V-6`, `V-7`, `V-8`.

* [x] `T4.2` **Change:** Exercise a rollout and rollback that change routing.
  * **Target:** Staging service, `SEAD_AUTHORITY_PORT` and `SEAD_AUTHORITY_IMAGE_TAG`.
  * **Implementation:** Follow the new "Network Access" and "Rollback" text:
    1. **Rollout:** set another free port, run `make restart`, and update test Shape Shifter as in `T2.4`. Do not overwrite `~/authority-urls.before`. Run `V-3`, `V-5`, `V-6`, `V-7`, and `V-8` with the new port.
    2. **Rollback:** restore the first port and set the image tag to `v2.3.0`. Run `make pull` and `make restart`, restore the Shape Shifter address, and repeat the same checks. Run `V-7` for both ports.
    3. Set the image tag back to `v2.4.0`, restart, and run `V-5`.
  * **Constraints:** Staging only. Correct the documentation if a step is missing or wrong.
  * **Validation:** `V-3`, `V-5`, `V-6`, `V-7`, `V-8`.

* [x] `T4.3` **Change:** Record the production cutover checks.
  * **Target:** Production service.
  * **Current → required:** Checked in Phases 0 and 1 without an operator tool → all approved clients checked on the same day.
  * **Implementation:** Run `V-3`, `V-6`, `V-7`, and `V-8` with the production port. Do not restart or reconfigure production. For `V-8`, omit `binding-set` if no production binding set UUID is known.
  * **Constraints:** Use only the read requests in the checks. If a test location or client is unavailable, leave this task and `PH2-AC-1` open. No production rollback is planned; if one that changes routing happens during this phase, repeat this task afterwards.
  * **Validation:** `V-3`, `V-6`, `V-7`, `V-8`.

* [x] `T4.4` **Change:** Stop staging and record the results.
  * **Target:** Staging account, test Shape Shifter, this document, and the Phase 2 and Phase 3 readiness entries in the phase plan.
  * **Implementation:** Run `make down` in staging. Restore the two lines saved in `T2.4` and restart test Shape Shifter (`D-7`). Fill in the results and checklists. Phases 3–5 start the same instance again with `podman start identity-test-db` and `make up`, and repeat `T2.4`.
  * **Validation:** `V-10`.

**Completion evidence:** Every row in Results has a date and outcome.

**Removal after Phase 5.** Not a task in this phase. These commands delete the disposable identity data and the staging settings:

```bash
as_staging 'cd container && make down; podman rm -fv identity-test-db; podman network rm container_default; rm -rf ~/container ~/identity-test.env; rm -f ~/.config/systemd/user/sead-authority-service.service'
sudo loginctl disable-linger "$STAGING_USER"
```

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH2-AC-1` | `T1.1`, `T1.2`, `T2.1`–`T2.4`, `T4.1`–`T4.4` | `V-1`–`V-4`, `V-6`, `V-7`, `V-8`, `V-10` | No outside access to staging or production; both clients work in both environments, and in staging after the rollback |
| `PH2-AC-2` | `T3.1`, `T3.2`, `T4.2`, `T4.3` | `V-3`, `V-5`, `V-7`, `V-9` | The documented rollback was exercised; the port stayed blocked and registration still returned 403 |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline, 2026-12-28 |
|---|---|---|---|---|---|
| `V-1` | Script tests | `uv run pytest tests/test_sims_operator.py -v` | `PH2-AC-1` | All cases in `T1.2` pass | Not run: file is new. A similar script test, `tests/test_create_change_pr.py`, passes |
| `V-2` | Code quality and regression | `uv run ruff check scripts/sims_operator.py tests/test_sims_operator.py`; `uv run black --check` and `uv run pylint` on the same files; `make test` | Existing behavior | No findings in the new files; no new test failures | `make lint` does not cover `scripts/`, and `ruff check scripts` reports 16 existing findings. API and script tests pass; the full suite was not run |
| `V-3` | Firewall rules | `sudo nft list table inet filter`, and the boot files `/etc/nftables/inet-filter` and `/etc/nftables.d/*.nft` | `PH2-AC-1`, `PH2-AC-2` | Default drop; no rule accepts the tested port from another host, including through a port range | Pass for production (Phase 1). Staging port not chosen |
| `V-4` | Staging is isolated | Commands below | `PH2-AC-1` | Identity host is `identity-test-db`; the database has no published port; mode `600`; unit not enabled | Not run: staging is not installed |
| `V-5` | Contract registration, staging only | Command below | `PH2-AC-2` | 403 with `supplied an invalid registration token` | Pass in the local trial, on `v2.4.0` and `v2.3.0` |
| `V-6` | Both APIs from Shape Shifter | [Phase 0 container test](./SECURITY_HARDENING_PHASE_0_TASK_PLAN.md#validation-and-testing) (`V-2` there), in the test or production Shape Shifter container | `PH2-AC-1` | Four lines starting with `200`; readiness contains `"ready":true` | Pass for production (Phase 0). Test: connection refused (Phase 1) |
| `V-7` | Outside access | Commands below, from both locations | `PH2-AC-1`, `PH2-AC-2` | Service port `000`; proxy ports answer, but never with the service's response | Pass for production (Phase 1). Staging: not installed |
| `V-8` | Operator access | Commands below | `PH2-AC-1` | JSON and exit 0 for each command | SSH tunnel passed (Phase 0). Script is new |
| `V-9` | Documentation | Compare with `T3.1` and `T3.2`; `grep -niE 'tls\|proxy' docs/OPERATIONS.md docs/RELEASE_CHECKLIST.md`; follow the text during `T4.2` | `PH2-AC-2` | No instruction adds a proxy route; `T4.2` needed no undocumented step | Fail: both files recommend a proxy |
| `V-10` | State at the end of the phase | `as_staging 'podman ps'`; the two address settings in test Shape Shifter; read Results | `PH2-AC-1` | No staging service container runs; addresses restored; no empty rows, addresses, or ports recorded | Not run |

**Isolation (`V-4`)**

```bash
as_staging "grep -E '^SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_(HOST|DBNAME)=' container/.env"
as_staging "podman port identity-test-db; stat -c '%a %n' container/.env identity-test.env"    # podman port prints nothing
as_staging 'systemctl --user is-enabled sead-authority-service'                                # must not print enabled
```

**Contract registration (`V-5`).** The token is wrong and no caller may write this scope, so the request changes nothing. No output means that staging is not running on that port.

```bash
staging_runs && curl -sS -w ' %{http_code}\n' -X POST "http://127.0.0.1:$STAGING_PORT/identity/scope-contracts" \
  -H 'Content-Type: application/json' -H 'X-SIMS-Caller: shape-shifter' -H 'X-SIMS-Caller-Token: settings-check' \
  -d '{"scope_name":"sead://settings-check","entities":[{"entity_type":"check","business_keys":["none"]}]}'
```

**Outside test (`V-7`).** Run from each location. `PORT` is the published port being tested.

```bash
for name in authority-service test-authority-service sims; do
  host="$name.sead.se"
  echo "== $host, IPv6 addresses: $(dig +short AAAA "$host" | wc -l)"
  curl -4 -sS -m 10 -o /dev/null -w 'service port %{http_code}\n' "http://$host:$PORT/is_alive"
  for base in "http://$host" "https://$host"; do
    curl -4 -sSk -m 10 -w '\n%{http_code}\n' "$base/is_alive" | tail -c 200
  done
done
```

`000` on the service port means that it is not reachable. Any HTTP status there, or `{"status":"alive"}` from any request, means that the service is exposed. If the proxy ports do not answer, the location proves nothing about that name; use another one. If a name has an IPv6 address, repeat with `curl -6`; otherwise record IPv6 as not applicable. From the organization network, also test the host's internal name on the service port, with `nc -vz -w 10 <internal name> 22` as the control.

**Operator access (`V-8`).** On the operator's computer. Repeat the script once on the deployment host with the published port.

```bash
ssh -N -L 18024:localhost:<port> <user>@<host>      # in another terminal
python3 sims_operator.py --port 18024 capabilities
python3 sims_operator.py --port 18024 scopes
python3 sims_operator.py --port 18024 binding-set <uuid>    # staging: the value of $BINDING_SET
```

### Results

| Check | Staging (`T4.1`) | After rollout (`T4.2`) | After rollback (`T4.2`) | Production (`T4.3`) |
|---|---|---|---|---|
| `V-3` | Pass, 2026-12-28 | Pass, 2026-12-29, against the rules read on 2026-12-28 | Pass, 2026-12-29, against the rules read on 2026-12-28 | Pass, 2026-12-28 |
| `V-4` | Pass, 2026-12-28 | Not needed | Not needed | Not applicable |
| `V-5` | Pass, 2026-12-28: 403 | Pass, 2026-12-29: 403 | Pass, 2026-12-29: 403, and again after the return to `v2.4.0` | Not applicable: staging only |
| `V-6` | Pass, 2026-12-28 | Pass, 2026-12-29 | Pass, 2026-12-29 | Pass, 2026-12-29 |
| `V-7`, organization network | Pass, 2026-12-28, including the internal name | Pass, 2026-12-29, including the internal name | Pass, 2026-12-29, both ports, including the internal name | Pass, 2026-12-28, including the internal name |
| `V-7`, outside network | Pass, 2026-12-28 | Pass, 2026-12-29 | Pass, 2026-12-29, both ports | Pass, 2026-12-28 |
| `V-7`, IPv6 | Not applicable, 2026-12-28: no IPv6 addresses | Not applicable, 2026-12-29: no IPv6 addresses | Not applicable, 2026-12-29: no IPv6 addresses | Not applicable, 2026-12-28: no IPv6 addresses |
| `V-8` | Pass, 2026-12-29 | Pass, 2026-12-29 | Pass, 2026-12-29 | Pass, 2026-12-29, without `binding-set` |

| Check | Date | Outcome |
|---|---|---|
| `V-1` | 2026-12-28 | Pass: 12 tests |
| `V-2` | 2026-12-28 | Pass: no `ruff`, `black` or `pylint` findings in the new files; `make test` gave 1718 passed, 126 skipped |
| `V-9` | 2026-12-29 | Pass after one correction: the rollout showed that `docs/OPERATIONS.md` did not say to update the Shape Shifter addresses after a port change. The step was added, and the rollback then needed no undocumented step. No instruction adds a proxy route |
| `V-10` | 2026-12-29 | Pass: no staging service container runs, test Shape Shifter has its earlier addresses, and no result is missing. The disposable database container is still running, without a published port |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Operator script | `scripts/sims_operator.py` `NEW` | `T1.1` | `V-8` passes in both environments |
| Script tests | `tests/test_sims_operator.py` `NEW` | `T1.2` | `V-1` passes |
| Disposable staging instance | Staging account | `T2.1`–`T2.3` | `V-4`, `V-5` pass |
| Network access and rollback procedure | `docs/OPERATIONS.md` | `T3.1` | `V-9` passes |
| Checklist and staging instructions | `docs/RELEASE_CHECKLIST.md`, `deployment/container/README.md` | `T3.2` | `V-9` passes |
| Record of checks | This document, Results | `T4.1`–`T4.4` | All rows filled in |
| Updated readiness | `SECURITY_HARDENING_PHASE_PLAN.md` | `T4.4` | Phase 2 and Phase 3 entries match the results |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | None | Changes are not committed; they must reach `dev` through a pull request |
| Area 2 | Done | None | The staging account also holds an older, stopped container, `shifter-phase2-disposable`, which is not part of this work |
| Area 3 | Done | None | Corrected once during `T4.2`; see `V-9` |
| Area 4 | Done | Areas 1–3 | |

## Definition Of Done

- [x] Both acceptance criteria have recorded results.
- [x] `V-1`–`V-10` have been run, with date and outcome recorded.
- [x] Shape Shifter and the operator script work in staging and production, and neither environment answers from outside.
- [x] The documented rollback was exercised in staging without exposing the service or opening contract registration.
- [x] The staging service is stopped, and test Shape Shifter has its earlier address.
- [x] The phase plan's Phase 2 and Phase 3 entries reflect the results.
- [x] No addresses, chosen port numbers, or credentials are recorded.

## Risks And Open Questions

- **The host firewall remains the only network barrier (`R-2`).** This phase documents and tests it but adds no second barrier. Phase 3 adds caller authentication.
- **The tunnel gives an operator the whole API, not only the script's three reads.** Until Phase 3, SIMS-only and read-only access is a property of the script, not enforced by the service (`R-1`).
- **Staging reads the same SEAD database as production.** The service role cannot write there, but heavy requests could slow it. Decide on the database before the Phase 4 load tests.
- **`v2.3.0` works as the rollback target only while the configuration matches both releases.** After Phase 3, a release without caller authentication is no longer an acceptable target. Phase 3 must update the rollback text.
