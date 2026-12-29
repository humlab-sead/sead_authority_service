# SEAD Authority Service Security Hardening: Phase 1 Task Plan

## Phase Summary

**Phase:** 1, Verify Deployment and Select Private Paths

**Goal:** Establish how the service and its clients communicate, and select the private paths that Phase 0 does not already settle.

**Readiness:** Validated, 2026-12-28. All tasks and checks are complete.

**Sources:** [approved proposal](./SECURITY_HARDENING.md) (`P-AC-1`, `P-AC-7`, `P-AC-8`), [phase plan](./SECURITY_HARDENING_PHASE_PLAN.md) (Phase 1, `VM-1`), and the completed [Phase 0 task plan](./SECURITY_HARDENING_PHASE_0_TASK_PLAN.md).

**Needed to carry it out:**

- An operator with `sudo` on the deployment host, who can also run commands as the Authority Service and Shape Shifter deployment accounts.
- The two test locations from Phase 0: a host on the organization network, and a device outside it without VPN.
- The maintainer, to approve the paths and the operator tool (`T2.1`, `T2.2`) and the risk ranking (`T3.4`).

**Constraints:**

- This phase reads and records. Do not change code, settings, firewall rules, or deployments, except to contain a confirmed critical risk that the maintainer has approved acting on.
- This repository is public. Keep port numbers, IP addresses, credentials, and firewall rules out of this document. Do not describe how to exploit an unfixed critical or high finding here; see `T3.4`.
- Do not send identity writes to production. `POST /identity/*` is not a production-safe check.

**Acceptance criteria:**

1. [x] `PH1-AC-1` (from `P-AC-1`, `P-AC-8`) The inventory records the applicable host, container, proxy, IPv4, and IPv6 paths, approved clients, external test location, and production-safe checks; a private access approach is selected.
2. [x] `PH1-AC-2` (from `P-AC-7`) The assessment records and ranks findings identified so far across deployment access, API authorization, resource exhaustion, secrets, database permissions, and dependencies.

## Repository Findings

**Repository basis:** branch `security-hardening-december-2026`, commit `c10de7f`, 2026-12-28, no uncommitted changes. Host facts come from read-only checks on the deployment host the same day.

### Deployment and clients

| Evidence | Finding | Planning implication |
|---|---|---|
| Running containers and the Phase 0 results | Production runs as its own account and publishes its port on all IPv4 and IPv6 interfaces. The host firewall blocks other hosts. | Production containment is settled. Record it; do not repeat Phase 0. |
| `/etc/nginx/sites-enabled/`; local requests using each name | No enabled site forwards to the service. Requests for `authority-service.sead.se`, `test-authority-service.sead.se`, and `sims.sead.se` through the local NGINX return 404, over HTTP and HTTPS. | Confirm from outside, because something upstream of the host also forwards traffic (`T1.2`). |
| DNS | All three names have an IPv4 address and no IPv6 address. | Test all three names. External IPv6 tests do not apply unless this changes. |
| Account `test-authority-service.sead.se` | The staging account exists but has no `~/container` directory. Staging is not installed. | Select the staging path now; Phase 2 installs and tests it. |
| Settings of both Shape Shifter containers | Production Shape Shifter uses the service's internal address on the host. Test Shape Shifter is set to a port on which nothing listens. | Production needs no change. Phase 2 must correct the test setting. |
| Shape Shifter `backend/app/clients/reconciliation_client.py`, `sims_client.py` | Only the Shape Shifter backend calls the service. Its frontend calls its own backend. | No browser access is needed for Shape Shifter. |
| `sead_change_control`: `docs/proposals/SIMS_MANUAL_ALLOCATION_TOOLS/`, [#509](https://github.com/humlab-sead/sead_change_control/issues/509) | The SIMS Client is approved but not implemented, and it waits for this hardening work. No other operator CLI for the API was found. | Phase 2 needs a temporary tool (`T2.2`). |
| `README.md`, `Makefile` | OpenRefine is documented for local use only. | Ask whether anyone uses it with the deployed service (`T1.3`). |

### First risk candidates

The proposal already lists missing caller authentication, missing request limits, open CORS, and token logging. Planning found or confirmed the following:

| Evidence | Finding | Planning implication |
|---|---|---|
| `src/reconcile.py::reconcile_queries` | A query type needs only to be registered. `modification_type` (LLM), `geonames` (external service), and `taxon` are marked `support="excluded"` but can still be requested. | Include them when assessing resource exhaustion. |
| `config/config.yml`, `logging`; deployed copy | `diagnose: true` makes Loguru write variable values into error tracebacks. `reconcile_queries` also logs each query in full. | Logs can contain request data and possibly credentials. |
| `src/identity/contracts.py::_to_callers` | Invalid caller entries are logged in full, including any token. | Confirmed in code; Phase 3 fixes it. |
| `src/api/router.py::reconcile` | Error responses include the exception text. | Assess what this can reveal. |
| `deployment/container/Containerfile`, `uv.lock` | The image installs the newest allowed packages and does not use `uv.lock`. The two sets differ. | Audit both. Rebuilding the same release can give different packages. |
| `pip-audit`, 2026-12-28 | Deployed packages: no known vulnerabilities. `uv.lock`: known vulnerabilities in `anyio`, `certifi`, `python-dotenv`, and `python-multipart`. | Tests and development use the affected versions; production does not. |
| `.github/workflows/`; repository settings | No workflow scans dependencies, and Dependabot alerts are disabled. | Record as a finding. |
| `schema/sql/identity/013_service_grants.sql`, `schema/sql/grants.sql` | The service role is meant to have no `DELETE` on identity tables. Every database role can read the `authority` schema. | Compare with the privileges the role actually has (`T3.2`). |
| `src/api/router.py::whoami` | `GET /whoami` returns 500 in production, because it reads `request.host`, which does not exist. | A defect, not a risk by itself. Do not use it as a check. |

## Scope

**In scope:** read-only checks of production, staging readiness, and clients; selection of private paths and the operator tool; the first ranked risk record.

**Out of scope:** installing staging, building the operator tool, and changing Shape Shifter settings (Phase 2); fixing findings (Phases 2–5, or sooner by severity); enabling OpenRefine.

**Affected:** this document only. No client, contract, data, or test changes.

## Work Breakdown

Areas 1 and 3 can run in parallel. Report a confirmed critical or high finding at once; do not wait for the end of the phase. Stop and report if a result conflicts with this plan.

### Area 1: Complete the access inventory

**Objective:** Every path to the service and every client is recorded.

**Affected code:** None. Results go in [Access inventory](#access-inventory).

**Dependencies:** None.

* [x] `T1.1` **Change:** Record the host, container, and firewall paths.
  * **Target:** Access inventory, rows 1–5.
  * **Current → required:** Known from planning, except for the database ports → confirmed on the day of execution.
  * **Implementation:** Run `V-1` and `V-3`. For the two database ports that the service uses, record whether the firewall accepts connections from other hosts, and which kind of network. A host that can reach the identity database directly bypasses the API's controls, although it still needs database credentials.
  * **Constraints:** Do not reload, restart, or stop `nftables.service`; this could remove Docker's rules.
  * **Validation:** `V-1`, `V-3`.

* [x] `T1.2` **Change:** Test all public names from outside the host.
  * **Target:** Access inventory, row 6.
  * **Current → required:** Phase 0 tested the service port on one name → the service port and the proxy ports tested on all three names.
  * **Implementation:** Run `V-2` from both test locations.
  * **Constraints:** A request from the deployment host to its own address is not an outside test. Do not use a public port-scanning site.
  * **Validation:** `V-2`. If any name returns the service's response, treat it as a confirmed exposure and report it at once.

* [x] `T1.3` **Change:** Confirm the clients.
  * **Target:** Client inventory.
  * **Current → required:** Shape Shifter confirmed; other use unknown → every client is approved, retired, or recorded as absent.
  * **Implementation:** Run `V-4`. Ask the maintainer whether anyone uses OpenRefine, a browser, scripts, or an SSH tunnel with the deployed service, and who needs SIMS operator access.
  * **Constraints:** The container log shows requested paths but not who sent them, so it cannot prove that a client is absent. Record who answered and when. No remote client can connect directly, because the firewall blocks the port.
  * **Validation:** `V-4`.

**Completion evidence:** Both inventory tables have no "To confirm" entries.

### Area 2: Select the private paths and operator tool

**Objective:** Phase 2 can start without another access decision.

**Affected code:** None. Results go in [Decisions](#decisions).

**Dependencies:** `T1.1`–`T1.3`.

* [x] `T2.1` **Change:** Select a private path for each approved client.
  * **Target:** Decisions `D-1`–`D-4`.
  * **Current → required:** Only the production Shape Shifter path is settled → each client and environment has one approved path.
  * **Implementation:** Check each recommendation against the Area 1 results, then have the maintainer approve or replace it.
  * **Constraints:** Do not bind the port to loopback only; the Shape Shifter container cannot reach it there. Do not open an OpenRefine route.
  * **Validation:** `V-5`.

* [x] `T2.2` **Change:** Decide how the temporary SIMS-only operator tool will be provided.
  * **Target:** Decision `D-5`.
  * **Current → required:** No tool exists → its location, owner, permitted operations, and approver are recorded.
  * **Implementation:** Have the maintainer approve or replace the recommendation. Do not build the tool in this phase.
  * **Constraints:** The tool must not call the reconciliation API. It must be able to send a bearer token by Phase 3, without taking it as a command argument.
  * **Validation:** `V-5`.

* [x] `T2.3` **Change:** Confirm the production-safe checks and test locations for later phases.
  * **Target:** [Production-safe checks](#production-safe-checks).
  * **Current → required:** Proposed list → confirmed list with both test locations available for the Phase 2 cutover.
  * **Validation:** `V-2`, `V-5`.

**Completion evidence:** Every decision has an approver and a date.

### Area 3: Start the security assessment

**Objective:** Confirmed findings in all six areas are ranked and assigned.

**Affected code:** None. Results go in [Risk record](#risk-record).

**Dependencies:** None for `T3.1`–`T3.3`. `T3.4` needs those tasks and Area 1.

* [x] `T3.1` **Change:** Confirm the API authorization and resource exhaustion findings.
  * **Target:** `R-1`, `R-3`, `R-4`, `R-9`, `R-10`.
  * **Current → required:** Read from code during planning → confirmed against the deployed release.
  * **Implementation:** Run `V-4` to confirm that the deployed routes match the inventory. For `R-4`, confirm in the source of the deployed release that excluded types are still callable, and whether its LLM and GeoNames settings are filled in.
  * **Constraints:** Confirm `R-3` and `R-4` by reading code. Do not send oversized or LLM requests to production.
  * **Validation:** `V-4`.

* [x] `T3.2` **Change:** Check secrets, logs, and database permissions.
  * **Target:** `R-5`, `R-6`, `R-8`.
  * **Current → required:** Deployed state unverified → recorded result for each.
  * **Implementation:** Run `V-6` and `V-7`. For `R-6`, confirm the two logging settings in the mounted `config.yml` and check who can read the log directory. Compare the `V-7` result with the two grant files.
  * **Constraints:** `V-7` uses the service's own credentials in a read-only session. Never print secret values. If a secret is found where it should not be, record only that it was found, tell the maintainer, and replace the secret.
  * **Validation:** `V-6`, `V-7`.

* [x] `T3.3` **Change:** Audit dependencies.
  * **Target:** `R-7`.
  * **Current → required:** Python packages audited on 2026-12-28; operating system packages in the image not checked → current result, with the unchecked part recorded.
  * **Implementation:** Run `V-8`. Record the image creation date and that operating system packages were not scanned.
  * **Validation:** `V-8`.

* [x] `T3.4` **Change:** Rank and assign the findings.
  * **Target:** Risk record.
  * **Current → required:** Proposed ranks → approved ranks, each with a phase or a dated risk acceptance.
  * **Implementation:** Use this scale:

    | Rank | Meaning | Response |
    |---|---|---|
    | Critical | Someone without approved access can change or expose identity data or secrets now | Tell the maintainer the same day; contain it before other work |
    | High | The same harm is likely after one plausible failure, or from a location that should not be trusted | Fix before lower-ranked work, or record a time-limited acceptance and mitigation |
    | Medium | Limited harm, or several conditions are needed | Fix in the planned phase |
    | Low | Little harm, or good practice | Fix in the planned phase or accept |

    Add any new finding from Area 1. If a critical or high finding needs work sooner than its planned phase, propose the new order to the maintainer.
  * **Constraints:** For an unfixed critical or high finding not already described in the public proposal, write only its ID, area, rank, and status here. Put the details in a draft security advisory on the GitHub repository, which only maintainers can read.
  * **Validation:** `V-5`.

**Completion evidence:** All six areas have at least one recorded result, and no rank is marked "proposed".

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH1-AC-1` | `T1.1`, `T1.2`, `T1.3`, `T2.1`, `T2.2`, `T2.3` | `V-1`, `V-2`, `V-3`, `V-4`, `V-5` | Completed inventories, approved decisions, and confirmed checks |
| `PH1-AC-2` | `T3.1`, `T3.2`, `T3.3`, `T3.4` | `V-3`, `V-4`, `V-5`, `V-6`, `V-7`, `V-8` | Ranked risk record covering all six areas |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline, 2026-12-28 |
|---|---|---|---|---|---|
| `V-1` | Host, container, and proxy paths | Commands below | `PH1-AC-1` | One production container; no NGINX site forwards to its port | Pass |
| `V-2` | Reachability of all public names | Commands below, from both locations | `PH1-AC-1` | No response on the service port; proxy ports never return the service's response | Not run for all names: needs the outside locations. Phase 0 passed for one name |
| `V-3` | Firewall rules | `sudo nft list table inet filter`, compared with `/etc/nftables/inet-filter` and `/etc/nftables.d/*.nft` | `PH1-AC-1`, `PH1-AC-2` | Default drop; no rule accepts the service port from another host; database port access recorded | Pass for the service port (Phase 0). Not run for the database ports: needs the operator's `sudo` password |
| `V-4` | Deployed routes and client use | Commands below | `PH1-AC-1`, `PH1-AC-2` | 26 documented operations; no unexplained paths in the log | Pass: 26 operations, the same as in the repository |
| `V-5` | Completeness of this document | Read the Results section with the maintainer | `PH1-AC-1`, `PH1-AC-2` | No "To confirm", "Proposed", or empty entries; no addresses, ports, or credentials | Not run: results are not complete |
| `V-6` | Secrets in Git and on the host | Commands below | `PH1-AC-2` | Only templates and test values in Git; secret files readable by their owner only | Current files: only test values and false positives. Host: `.env` and `.pgpass` have mode `600` |
| `V-7` | Database privileges of the service role | Script below | `PH1-AC-2` | No administrative attributes, no owned tables, no `DELETE` or `TRUNCATE`, no `CREATE` | Script tested on a disposable PostgreSQL 18. Not run on production: left for the operator |
| `V-8` | Python packages, deployed and locked | Commands below | `PH1-AC-2` | Results recorded for both sets | Deployed: none known. `uv.lock`: 4 affected packages |

No application tests are needed, because no repository code changes.

**Setup.** On the deployment host, from the root of this repository:

```bash
AUTHORITY_USER=authority-service.sead.se
as_service() { (cd / && sudo -u "$AUTHORITY_USER" -H bash -c "cd ~; export XDG_RUNTIME_DIR=/run/user/\$(id -u); $1"); }
PORT=$(as_service "sed -n 's/^SEAD_AUTHORITY_PORT=\([0-9]*\).*/\1/p' container/.env"); PORT=${PORT:-8024}
CONTAINER=$(as_service "podman ps --format '{{.Names}}'")   # must be one name
WORK=$(mktemp -d)
```

The account's shell startup file prints `make: *** container` and `fatal: not a git repository` messages. They do not affect the results.

**Paths (`V-1`)**

```bash
ss -ltn "( sport = :$PORT )"
as_service "podman ps --format '{{.Names}} {{.Image}} {{.Status}} {{.Ports}}'"
sudo grep -RnE "proxy_pass|server +[0-9a-z.]+:" /etc/nginx/sites-enabled /etc/nginx/conf.d /etc/nginx/snippets
sudo ls -la /data/test-authority-service.sead.se/container    # missing until staging is installed
```

**Outside test (`V-2`).** Run from each location. `PORT` is the published port.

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

`000` on the service port means that it is not reachable. A body of `{"status":"alive"}` from any request means that the service is exposed. If the proxy ports do not answer either, the location proves nothing about that name; use another one. If a name has an IPv6 address, repeat with `curl -6`.

**Routes and client use (`V-4`)**

```bash
curl -fsS "http://localhost:$PORT/openapi.json" | python3 -c '
import json, sys
ops = sorted(f"{m.upper()} {p}" for p, v in json.load(sys.stdin)["paths"].items() for m in v)
print("\n".join(ops)); print(len(ops))'
as_service "podman logs $CONTAINER 2>&1" | grep -oE '"(GET|POST) /[a-z_-]*(/[a-z-]+)?' | sort | uniq -c
```

The log starts at the last container restart, so record the period it covers. `/docs`, `/redoc`, and `/openapi.json` are served as well but are not in the count.

**Secrets (`V-6`)**

```bash
uvx detect-secrets scan | python3 -c '
import json, sys
for f, found in json.load(sys.stdin)["results"].items():
    for x in found: print(f, x["line_number"], x["type"])'
git log --branches --remotes --tags --diff-filter=A --name-only --format= \
  | grep -iE '(^|/)\.env|pgpass|\.pem$|\.key$|credential' | sort -u    # expect .env example files only
as_service "stat -c '%a %n' container/.env .pgpass container/config container/logs"
```

**Database privileges (`V-7`).** The session is read-only and reads only the PostgreSQL catalogs.

```bash
cat > "$WORK/privileges.py" <<'PY'
import os
import psycopg

for prefix in ("SEAD_AUTHORITY_OPTIONS_DATABASE_", "SEAD_AUTHORITY_OPTIONS_IDENTITY_DATABASE_"):
    env = {k: os.environ.get(prefix + k.upper(), "") for k in ("host", "port", "dbname", "user", "password")}
    with psycopg.connect(**env, options="-c default_transaction_read_only=on") as conn:
        print(prefix)
        print("super, createrole, createdb, replication, bypassrls:", conn.execute(
            "select rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls from pg_roles where rolname = current_user"
        ).fetchone())
        print("member of:", conn.execute(
            "select coalesce(array_agg(rolname::text), '{}') from pg_roles where rolname <> current_user and pg_has_role(oid, 'member')"
        ).fetchone())
        print("schema, can create, tables: owned, insert, update, delete, truncate")
        for row in conn.execute("""
            select n.nspname, has_schema_privilege(n.oid, 'create'),
                   count(*) filter (where pg_has_role(c.relowner, 'member')),
                   count(*) filter (where has_table_privilege(c.oid, 'insert')),
                   count(*) filter (where has_table_privilege(c.oid, 'update')),
                   count(*) filter (where has_table_privilege(c.oid, 'delete')),
                   count(*) filter (where has_table_privilege(c.oid, 'truncate'))
            from pg_namespace n
            left join pg_class c on c.relnamespace = n.oid and c.relkind in ('r', 'p', 'v', 'm')
            where n.nspname !~ '^(pg_|information_schema)' group by n.oid, n.nspname order by 1"""):
            print(row)
PY
as_service "podman exec -i $CONTAINER python -" < "$WORK/privileges.py"
```

**Dependencies (`V-8`).** `pip-audit` sends package names and versions to a public vulnerability service, but nothing about the deployment.

```bash
as_service "podman exec $CONTAINER python -m pip list --format=freeze" | grep -v '^authority-service' > "$WORK/deployed.txt"
uv export --frozen --no-dev --no-emit-project --no-hashes -q -o "$WORK/locked.txt"
uvx pip-audit -r "$WORK/deployed.txt" --no-deps
uvx pip-audit -r "$WORK/locked.txt" --no-deps
as_service "podman inspect --format '{{.ImageName}}' $CONTAINER | xargs podman image inspect --format '{{.Created}}'"
```

## Results

Entries marked "To confirm" or "Proposed" come from planning and are completed by the listed task.

### Access inventory

| # | Path | State on 2026-12-28 | Task | Confirmed |
|---|---|---|---|---|
| 1 | Other hosts → production port, IPv4 and IPv6 | Blocked by the host firewall (Phase 0) | `T1.1` | 2026-12-28 |
| 2 | Processes on the deployment host → production port | Open, without caller authentication | `T1.1` | 2026-12-28 |
| 3 | Shape Shifter container → production port | Open through the internal address; in use | `T1.1` | 2026-12-28: both APIs answer |
| 4 | Local NGINX → service | No route | `T1.1` | 2026-12-28 |
| 5 | Other hosts → the two database ports | Listening on all interfaces (confirmed 2026-12-28); blocked by the host firewall from every other host | `T1.1` | 2026-12-28 |
| 6 | Public names → service, on the service port and proxy ports | From both test locations, all three names: no response on the service port, and the proxy ports never return the service's response | `T1.2` | 2026-12-28 |
| 7 | Staging | Not installed; no path exists | `T1.1` | 2026-12-28 |

### Client inventory

| Client | Uses | State on 2026-12-28 | Task | Confirmed |
|---|---|---|---|---|
| Shape Shifter, production | Both APIs | In use; approved by the proposal | `T1.3` | Maintainer, 2026-12-28: approved. Users with the assigned privilege read and write through the SIMS API (two people) or read through the reconciliation API |
| Shape Shifter, test | Both APIs | Running, but its service address does not work | `T1.3` | Maintainer, 2026-12-28: same use as production. Connection refused for both APIs |
| SIMS operators | SIMS API | Two people, read and write | `T1.3` | Maintainer, 2026-12-28: approved. They will use the SIMS Client. The names are kept out of this public document |
| SIMS Client | SIMS API | Not implemented | `T1.3` | Maintainer, 2026-12-28: approved for reading and writing when it is available |
| OpenRefine | Reconciliation API | No use of the deployed service known; not approved | `T1.3` | Maintainer, 2026-12-28: no current use. Possible later for reading only, without SIMS; needs its own approval |
| Browsers | Any | No use known | `T1.3` | Maintainer, 2026-12-28: not among the clients listed |

### Decisions

| ID | Decision | Recommendation | Reason | Approved by, date |
|---|---|---|---|---|
| `D-1` | Production Shape Shifter path | Keep the internal host address | It works, stays on the host, and Phase 0 tested it | Maintainer, 2026-12-28 |
| `D-2` | Staging path | Install staging on the same host under its existing account, with its own port and no firewall opening. Test Shape Shifter uses the internal host address. | Uses the same containment as production and needs no new network | Maintainer, 2026-12-28, with a limit: there must not be two permanent instances. The staging instance is a disposable container used for this work and removed afterwards |
| `D-3` | Identity database for staging | Use a disposable identity database for the write tests in Phases 2–4 | The proposal requires it, and `.env.example` forbids a test instance from using the shared one. This differs from the earlier intention that staging shares the real identity database, so the maintainer must confirm it. | Maintainer, 2026-12-28: approved for the disposable instance |
| `D-4` | SIMS operator path | SSH tunnel to the deployment host | Encrypted, tied to a named account, and tested in Phase 0 | Maintainer, 2026-12-28: approved. Operators may also log in to the deployment host from the university network and call the service there |
| `D-5` | Temporary SIMS-only operator tool | The simplest possible read-only Python script in this repository's `scripts/` directory, built in Phase 2, owned by this repository's maintainer, and used over the `D-4` path. It reads capabilities, scopes, and binding sets, and does nothing else. | The SIMS Client will be the read and write tool, but its proposal does not allow an early read-only delivery: no use of the shared identity database before the hardening is complete. Retire the script when the SIMS Client is verified. | Maintainer, 2026-12-28: a simple script, unless the SIMS Client proposal allows an early read-only delivery. It does not |
| `D-6` | LLM integration | Out of scope for the security hardening | Only an internal LLM server is used | Maintainer, 2026-12-28 |

### Production-safe checks

| Check | From | Request |
|---|---|---|
| Containment | Both outside locations | `V-2` |
| Reconciliation API | Shape Shifter container | `GET /reconcile`, `GET /reconcile/readiness?type=site` (Phase 0, `V-2`) |
| SIMS API | Shape Shifter container; operator tool through the tunnel | `GET /identity/capabilities`, `GET /identity/scopes` |
| Service health | Deployment host | `GET /is_alive` |

**Test locations:** a host on the organization network and a device outside it without VPN, as in Phase 0. The maintainer confirmed on 2026-12-28 that both will be available for the Phase 2 cutover.

### Risk record

| ID | Area | Finding | Rank | Planned in | Status |
|---|---|---|---|---|---|
| `R-1` | API authorization | No route requires general caller authentication, so any process on the host can change identity records | High | Phase 3 | Confirmed 2026-12-28; rank approved by the maintainer. Closed 2026-12-29: v2.5.0 runs in production and requires a caller token and a grant for every request except `GET /is_alive` |
| `R-2` | Deployment access | The host firewall is the only network barrier; one wrong rule would expose the service | Medium | Phase 2 | Rank approved by the maintainer 2026-12-28; finding confirmed (`V-3`) |
| `R-3` | Resource exhaustion | Request bodies, query batches, and identity batches have no general limit | Medium | Phase 4 | Confirmed 2026-12-28; rank approved by the maintainer |
| `R-4` | Resource exhaustion | Types marked as excluded can still be requested and can trigger paid or external calls | Low | Phase 4 | Confirmed 2026-12-28; ranked Low by the maintainer, because only locally hosted LLMs will be used, so there are no paid LLM calls. The LLM part is out of scope (`D-6`); Phase 4 covers GeoNames, an external service. |
| `R-5` | Secrets | Invalid contract-registration entries are logged with their token | Medium | Phase 3 | Confirmed 2026-12-28; rank approved by the maintainer. Closed 2026-12-29: v2.5.0 runs in production and logs a warning without the token |
| `R-6` | Secrets | Full queries, and variable values in error tracebacks, are written to the logs | Medium | Phase 3 | Confirmed 2026-12-28; rank approved by the maintainer. Both logging settings are active. The retained logs contain 87 tracebacks, but none of the four configured secrets. Only the service account and its group can open the log directory. Since v2.5.0, tracebacks have no variable values, and the `/reconcile` and `/flyout/entity` logs have no query text. Accepted 2026-12-29 by the maintainer: the suggest, LLM, RAG, and translation code and the web server's access log still record query text. The log directory is still open only to the service account and its group, and the application log files are kept for 30 days. |
| `R-7` | Dependencies | `uv.lock` has packages with known vulnerabilities, the image ignores the lock file, and nothing scans automatically | Medium | Phase 5 | Confirmed 2026-12-28; rank approved by the maintainer. Operating system packages in the image were not scanned. |
| `R-8` | Database permissions | The service role has only the privileges in the grant files. Remaining point: every database role can read the `authority` schema, by design | Low | Phase 5 | Confirmed 2026-12-28; rank approved by the maintainer |
| `R-9` | API authorization | CORS allows every origin, method, and header | Low | Phase 5 | Confirmed 2026-12-28; rank approved by the maintainer |
| `R-10` | API authorization | Error responses include internal exception text | Low | Phase 5 | Confirmed 2026-12-28; rank approved by the maintainer |
| `R-11` | Secrets | The configured LLM server is contacted over unencrypted HTTP, at an address outside the deployment host's network | Not ranked: out of scope (`D-6`) | None | Setting confirmed 2026-12-28. The maintainer states that it is an internal server. Recorded only |

### Validation results

| ID | Date | Outcome |
|---|---|---|
| `V-1` | 2026-12-28 | Pass. One production container runs release `v2.4.0`. No enabled NGINX site forwards to it, and local requests for all three names return 404. Staging is not installed. The planned search did not follow the symbolic links in `sites-enabled`, so it could not have found a route; `grep -r` is corrected to `grep -R` above, and the result comes from the corrected search. |
| `V-2` | 2026-12-28 | Pass for all three names from both locations: the organization network, and a phone hotspot outside it without VPN. The service port timed out. HTTP returned the NGINX 404 page. HTTPS returned the 404 page of the SEAD Browser, because NGINX sends HTTPS requests for names without their own site to that site; its footer has partner logos, such as Lund University. DNS gives each name an IPv4 address and no IPv6 address. |
| `V-3` | 2026-12-28 | Pass, from the running rules supplied by the operator. Incoming and forwarded traffic is dropped by default. No rule accepts the service port or either database port from another host. The boot files were compared with the running rules in Phase 0 the same day and not again. |
| `V-4` | 2026-12-28 | Pass. 26 operations. The deployed source is identical to `v2.4.0`. The log covers 80 minutes, from the container start at 19:10, and shows only health checks, metadata reads, and documentation pages. That is too short to say anything about other clients. |
| `V-5` | 2026-12-28 | Pass. Nothing is left to confirm or approve, and the document has no addresses or credentials. The maintainer confirmed the results. |
| `V-6` | 2026-12-28 | Pass. Git has only test values, checksums, and example files. `.env` and `.pgpass` have mode `600`; the configuration and log directories have mode `750`. |
| `V-7` | 2026-12-28 | Pass. No administrative attributes, owned tables, `CREATE`, `DELETE`, or `TRUNCATE`. The role cannot write to the SEAD database. In the identity schema it can insert and update in 11 of 12 tables; the exception is `schema_migrations`, as intended. |
| `V-8` | 2026-12-28 | Recorded. Deployed: no known vulnerabilities in 45 packages. `uv.lock`: 10 known vulnerabilities in 4 packages. The image was created on 2026-12-23. |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Access and client inventories | This document, Results | `T1.1`–`T1.3` | Every row confirmed |
| Approved paths, operator tool, and checks | This document, Results | `T2.1`–`T2.3` | Approver and date for each decision |
| Ranked risk record | This document, Results | `T3.1`–`T3.4` | All six areas covered, ranks approved |
| Details of unfixed critical or high findings, only if `T3.4` requires it | Draft security advisory on GitHub `NEW` | `T3.4` | Linked ID in the risk record |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | None | Completed 2026-12-28 |
| Area 2 | Done | Area 1 | Completed 2026-12-28. The Area 1 results support the selected paths |
| Area 3 | Done | None; `T3.4` needs Area 1 | Completed 2026-12-28. `R-1`–`R-10` ranked; `R-11` is out of scope. No new critical or high finding |

## Definition Of Done

- [x] Both acceptance criteria have recorded results.
- [x] `V-1`–`V-8` have been run, with date and outcome recorded.
- [x] Every approved client has one approved private path, and OpenRefine remains disabled.
- [x] Every confirmed critical or high finding has been reported and has a planned fix or a time-limited acceptance.
- [x] The phase plan's Phase 1 and Phase 2 readiness entries reflect the results.
- [x] This document contains no addresses, port numbers in results, credentials, or exploit details.

## Risks And Open Questions

- **Absent clients cannot be proven from logs.** The log has no caller identity and is cleared when the container is recreated. The client inventory depends on the maintainer's answer.
- **Test Shape Shifter has no permanent service address.** It can use the disposable instance during Phases 2–5. Phase 2 must decide what it uses after that instance is removed.
- **Results can become outdated.** Repeat `V-1` and `V-3` if the firewall, NGINX, or containers change before the Phase 2 cutover.
