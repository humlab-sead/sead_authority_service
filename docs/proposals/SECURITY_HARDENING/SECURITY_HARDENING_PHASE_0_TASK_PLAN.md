# SEAD Authority Service Security Hardening: Phase 0 Task Plan

## Phase Summary

**Phase:** 0, Confirm Production Network Containment

**Goal:** Confirm that other hosts cannot reach the production service while Shape Shifter keeps working.

**Readiness:** Validated, 2026-12-28. The host firewall already blocks the published port from other hosts (`T1.3`), so no new rule was needed. All tasks and checks are complete.

**Sources:** [approved proposal](./SECURITY_HARDENING.md) (`P-AC-1`, `P-AC-8`) and [phase plan](./SECURITY_HARDENING_PHASE_PLAN.md) (Phase 0, `VM-0`).

**Needed to carry it out:**

- An operator with `sudo` on the deployment host, who can also run commands as the Authority Service and Shape Shifter deployment accounts.
- Two test locations: another host on the organization network, and a device outside it without VPN. Both were available on 2026-12-28.

**Constraints:**

- Keep Shape Shifter's configuration and internal address unchanged. Do not bind the published port to loopback.
- Keep real port numbers, IP addresses, and tokens out of this document. The commands read the port from the deployment.

**Acceptance criteria:**

1. [x] `PH0-AC-1` (from `P-AC-1`) From another host on the organization network and from outside that network, requests to the service's public hostname and published port get no response, over each applicable IP version.
2. [x] `PH0-AC-2` (from `P-AC-1`) From the Shape Shifter container, non-destructive requests to both the reconciliation API and the SIMS API succeed.
3. [x] `PH0-AC-3` (from `P-AC-8`) The block is part of the firewall configuration loaded at boot, and restarting or redeploying the service does not reopen access.

## Repository Findings

**Repository basis:** branch `security-hardening-december-2026`, commit `a40225e`, 2026-12-28. The uncommitted proposal and phase plan were used. Host facts come from checks on the deployment host the same day, including firewall output supplied by the operator.

| Evidence | Finding | Planning implication |
|---|---|---|
| `deployment/container/podman-compose.yml`, `ports` | Publishes `SEAD_AUTHORITY_PORT` without a host address. The live port listens on all IPv4 and IPv6 interfaces. | Filter in the host firewall, not in the Compose file. |
| `/etc/nftables.conf`, `nftables.service` | The service is enabled and active, and loads this file at boot. `ufw` is disabled. It runs `flush ruleset`, then includes `/etc/nftables/inet-filter` and `/etc/nftables.d/*.nft`. | The existing rules load at boot. |
| `/etc/nftables.d/` listing; running tables | The directory holds rule files for organization networks, SSH, HTTP, and monitoring, and a last file named `Z99reject.nft`. The running firewall has an `inet filter` table. Read on 2026-12-28: incoming traffic is dropped by default over IPv4 and IPv6, loopback is accepted, and no rule accepts new connections to the service port from another host. | The existing firewall is the containment. Do not add a second rule for the port. |
| `nftables.service`, `ExecReload` and `ExecStop` | Reload runs the whole boot file again; stop flushes all rules. Docker also runs on this host and adds rules at runtime. | Do not reload, restart, or stop `nftables.service`: this could remove Docker's rules. |
| Network interfaces and DNS | The public hostname resolves to an address that is not on the host, so something upstream forwards traffic. It forwards port 80; whether it forwards the service port is unknown. The hostname has no IPv6 address and the host has no global IPv6 address. | The host blocks the port whether or not something upstream also does. External IPv6 tests do not apply. |
| Phase plan, Current Position; check on 2026-12-27 | Shape Shifter's requests arrive on the host's loopback interface (`lo`), although a port bound to `127.0.0.1` refuses them. | The firewall's loopback rule is what keeps Shape Shifter working. |
| Shape Shifter `deployment/container/podman-compose.yml` | The container receives `backend.env` as environment variables and includes Python. | Test the service URLs that the container actually uses. |
| `deployment/container/scripts/container.sh::restart` | Checks the image, then runs `down` and `up`, which recreates the container. | `make restart` also tests a redeployment on the same port. |

**Assessment of the starting checks, 2026-12-28:**

- **Public hostname:** From both locations the service port timed out while port 80 answered. The service was therefore not reachable through its public hostname from either location, before any change.
- **Host's internal name:** The test from the organization network is inconclusive. The service port timed out, but so did the port 80 control request, so nothing showed that this location can reach that address. A repeat the same day with the SSH control passed: SSH connected and the service port gave no response.
- **Shape Shifter:** Both APIs answered from the container, and site matching reported ready.
- **Firewall:** The host blocks the port for every other host, not only for the two tested. The outside requests timed out instead of being rejected at once, so something upstream may block them as well.

## Scope

**In scope:** review of the host firewall and the recorded checks.

**Out of scope:** application code, the Compose file, Shape Shifter settings, NGINX, upstream firewalls, staging, and caller authentication. Phase 2 adds the containment to the deployment documentation.

**Affected:** no client loses access, because nothing changes. Other hosts were already blocked. Processes on the deployment host keep access.

## Work Breakdown

Run the host commands in one shell on the deployment host, because later steps use its variables. Stop and report if a result conflicts with this plan.

### Area 1: Record the starting state

**Objective:** The current reachability and firewall configuration are known.

**Affected code:** None.

**Dependencies:** None.

* [x] `T1.1` **Change:** Record what can reach the service now.
  * **Target:** Results table below.
  * **Current → required:** Outside reachability is unknown → one recorded result for each location.
  * **Implementation:** Find the port, then run `V-1` from both locations and `V-2` from the Shape Shifter container.

    ```bash
    AUTHORITY_USER=<Authority Service deployment account>
    AUTHORITY_HOME=$(getent passwd "$AUTHORITY_USER" | cut -d: -f6)
    PORT=$(sudo sed -n 's/^SEAD_AUTHORITY_PORT=\([0-9]*\).*/\1/p' "$AUTHORITY_HOME/container/.env")
    PORT=${PORT:-8024}
    ss -ltn "( sport = :$PORT )"                 # must show one listener
    curl -fsS "http://localhost:$PORT/is_alive"  # must report alive
    ```

  * **Constraints:** A request from the deployment host to its own address is not an outside test. Do not use a public port-scanning site; it would receive the service's address. If a location already gets no response, record that: its later result does not show that the new rule works.
  * **Validation:** `V-1`, `V-2`. If `V-2` fails now, stop: Shape Shifter has an existing fault.

* [x] `T1.2` **Change:** Inspect and back up the boot configuration.
  * **Target:** `/etc/nftables.conf`, `/etc/nftables.d/`.
  * **Current → required:** Contents unknown → contents reviewed and a dated backup present.
  * **Implementation:**

    ```bash
    sudo cat /etc/nftables.conf
    sudo ls -la /etc/nftables.d
    sudo nft list tables
    sudo nft -c -f /etc/nftables.conf            # checks only; changes nothing
    sudo cp -a /etc/nftables.conf "/etc/nftables.conf.bak-$(date +%F)"
    ```

  * **Constraints:** Stop if the check fails, or if `inet sead_authority_service` already exists.
  * **Validation:** The check exits 0 and the backup exists.
  * **Result:** The check printed no errors, no `sead_authority_service` table existed, and the backup is present.

* [x] `T1.3` **Change:** Establish whether the host firewall already blocks the port.
  * **Target:** `/etc/nftables/inet-filter`, `/etc/nftables.d/*.nft`, and the running `inet filter` table.
  * **Current → required:** File names known, contents unread → a recorded decision on Area 2.
  * **Implementation:** These commands only read:

    ```bash
    sudo sh -c 'tail -n +1 /etc/nftables/inet-filter /etc/nftables.d/*.nft'
    sudo nft list table inet filter
    ```

    Compare the boot files with the running table, then decide:

    | What the rules show | Next step |
    |---|---|
    | Incoming traffic is dropped or rejected by default, and no rule accepts the service port from another host, in both the boot files and the running table | Skip Area 2. The existing firewall is the containment. |
    | Any rule accepts the port from another host, including a rule that accepts all traffic from a listed network | Do Area 2. |
    | There is no default drop or reject, or the running table differs from the boot files in a way that affects the port | Do Area 2, and report the difference. |

  * **Constraints:** Do not copy the rules or network addresses into this document; record only the decision and reason.
  * **Validation:** `V-3`.
  * **Result, 2026-12-28:** Skip Area 2. The first row applies: the default is to drop, no rule accepts the port from another host, and the running table matches the boot files.

**Completion evidence:** Baseline results and the Area 2 decision are recorded, and the backup exists.

### Area 2: Block other hosts (not needed)

`T1.3` showed that the existing firewall already does this. `T2.1` and `T2.2`, which would have added a rule for the port, are cancelled. An earlier version of this plan in the Git history contains the rule.

### Area 3: Confirm the containment

**Objective:** The checks pass before and after a service restart.

**Affected code:** Results table in this document.

**Dependencies:** `T1.3`.

* [x] `T3.1` **Change:** Test the contained service.
  * **Target:** Production service.
  * **Current → required:** Internal-name test inconclusive → no response, with a working control.
  * **Implementation:** Repeat the internal-name test with the SSH control. Run `V-5` from an operator's computer.
  * **Validation:** `V-1`, `V-5`.
  * **Result, 2026-12-28:** The internal-name test and `V-5` passed. The tunnel needs a network from which the host accepts SSH: an attempt from another network timed out.

* [x] `T3.2` **Change:** Restart the service and repeat the tests.
  * **Target:** Authority Service container.
  * **Current → required:** Behavior after a restart unverified → containment and Shape Shifter access unchanged.
  * **Implementation:** As the Authority Service deployment account, run `cd ~/container && make restart && make healthcheck`. Repeat `V-1` and `V-2`.
  * **Constraints:** The restart briefly interrupts the service, so this can wait for the next planned deployment. First confirm that no change request or reconciliation is running in Shape Shifter. Keep the image tag and port unchanged.
  * **Validation:** `V-1`, `V-2`.
  * **Result, 2026-12-28:** The container was recreated and the service reported alive on the host. `V-1` passed from both locations, and `V-2` passed.

* [x] `T3.3` **Change:** Record the results and update the checklists here.
  * **Target:** This document.
  * **Current → required:** Empty results table → date and outcome for every check.
  * **Validation:** Every row is filled in, with no addresses or credentials.

**Completion evidence:** The results table is complete and all three criteria are met.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH0-AC-1` | `T1.1`, `T1.3`, `T3.1`, `T3.2` | `V-1`, `V-3` | No response from either location, before and after the restart |
| `PH0-AC-2` | `T1.1`, `T3.2` | `V-2` | Both APIs answer from the Shape Shifter container |
| `PH0-AC-3` | `T1.2`, `T1.3`, `T3.2` | `V-1`, `V-3` | The boot files contain the block; access stays closed after the restart |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Reachability from both locations | Outside test below | `PH0-AC-1`, `PH0-AC-3` | Service requests get no HTTP response, control request connects | Pass from both locations, including the internal name on repeat |
| `V-2` | Both APIs from Shape Shifter | Container test below | `PH0-AC-2` | Four lines starting with `200`; readiness contains `"ready":true` | Pass |
| `V-3` | Boot configuration | Commands in `T1.3`; `systemctl is-enabled nftables` | `PH0-AC-1`, `PH0-AC-3` | `enabled`; default drop, and no rule accepts the port from another host, in both the boot files and the running table | Pass |
| `V-5` | Operator access through SSH | `ssh -N -L 18024:localhost:<port> <user>@<host>`, then `curl -fsS http://localhost:18024/is_alive` in another terminal | Operator access | `{"status":"alive"}` | Pass |

No application tests are needed, because no repository code changes.

**Outside test (`V-1`).** Run from each location. On the organization network, repeat with the host's internal name and use the SSH control instead, because port 80 does not answer there.

```bash
SERVICE_HOST=<public hostname>; PORT=<published port>
dig +short A "$SERVICE_HOST"; dig +short AAAA "$SERVICE_HOST"
curl -4 -sS -m 10 -o /dev/null -w '%{http_code}\n' "http://$SERVICE_HOST:$PORT/is_alive"
# Control: shows that this location can reach the public address at all.
curl -4 -sS -m 10 -o /dev/null -w '%{http_code}\n' "http://$SERVICE_HOST/"
# Control for the internal name.
nc -vz -w 10 "$SERVICE_HOST" 22
```

`000` with a timeout, or with an immediate `No route to host` from the firewall's reject rule, means that the service is not reachable. Any other HTTP status, including an error status, means that the service is reachable. If the control request fails, the location proves nothing; use another one. If `AAAA` returns an address, repeat with `curl -6`; otherwise record IPv6 as not applicable.

**Container test (`V-2`).** Run as the Shape Shifter deployment account. Take the container name from `podman ps`. All requests are reads.

```bash
podman exec -i <container> python - <<'PY'
import os
import urllib.request

recon = os.environ["SHAPE_SHIFTER_RECONCILIATION_SERVICE_URL"].rstrip("/")
sims = os.environ["SHAPE_SHIFTER_SIMS_SERVICE_URL"].rstrip("/")
for base, path in (
    (recon, "/reconcile"),
    (recon, "/reconcile/readiness?type=site"),
    (sims, "/identity/capabilities"),
    (sims, "/identity/scopes"),
):
    with urllib.request.urlopen(base + path, timeout=10) as response:
        print(response.status, path, response.read(80))
PY
```

### Results

| Check | Starting state, 2026-12-28 | Repeat (`T3.1`) | After a restart (`T3.2`) |
|---|---|---|---|
| `V-1`, organization network, public hostname | No response; control answered (404) | Not needed | 2026-12-28: pass; no response, control answered (404) |
| `V-1`, organization network, internal name | Inconclusive; control also timed out | 2026-12-28: pass; no response, SSH control connected | 2026-12-28: pass; no response, SSH control connected |
| `V-1`, outside network, public hostname | No response; control answered (404) | Not needed | 2026-12-28: pass; no response, control answered (404) |
| `V-1`, IPv6 | Not applicable: no IPv6 address in DNS | Not needed | Not applicable |
| `V-2` | Pass; four `200` responses, readiness `true` | Not needed | 2026-12-28: pass; four `200` responses, readiness `true` |
| `V-3` | Pass | Not needed | Not applicable |
| `V-5` | Not run | 2026-12-28: pass, reported by the operator | Not applicable |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Area 2 decision | This document, Progress Tracker | `T1.3` | Decision and reason recorded |
| Record of checks | This document, Results | `T1.1`, `T3.1`–`T3.3` | All rows filled in |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Done | None | Completed 2026-12-28 |
| Area 2 | Done | `T1.3` | Cancelled: the existing firewall already blocks the port |
| Area 3 | Done | `T1.3` | Completed 2026-12-28 |

## Definition Of Done

- [x] All three acceptance criteria have recorded results.
- [x] The existing block is active and included in the boot configuration.
- [x] Shape Shifter reaches both APIs after the service restart.
- [x] Deviations are recorded for Phase 1.

## Risks And Open Questions

- **The containment depends on the host firewall.** The service still listens on all interfaces. Stopping `nftables.service`, or adding a rule that accepts the port or all traffic from a network, would expose it. Repeat `V-3` after firewall changes. Phase 2 records this in the deployment documentation.
- **No reboot is planned.** `V-3` compares the boot files with the running rules. Repeat `V-1` after the next scheduled reboot.
