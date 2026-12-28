# SEAD Authority Service Security Hardening: Phase 0 Task Plan

## Phase Summary

**Phase:** 0, Contain Production Network Access (Urgent)

**Goal:** Stop other hosts from reaching the production service while Shape Shifter keeps working.

**Readiness:** Validated. The rule and its commands do not depend on an open decision. The rule was tested in an isolated network namespace on the deployment host, not on the live firewall.

**Sources:** [approved proposal](./SECURITY_HARDENING.md) (`P-AC-1`, `P-AC-8`) and [phase plan](./SECURITY_HARDENING_PHASE_PLAN.md) (Phase 0, `VM-0`).

**Needed to carry it out:**

- An operator with `sudo` on the deployment host, who can also run commands as the Authority Service and Shape Shifter deployment accounts.
- Two test locations: another host on the organization network, and a device outside it, such as a laptop on a mobile connection without VPN. If one is missing, still apply the rule and leave `PH0-AC-1` open.

**Constraints:**

- Keep Shape Shifter's configuration and internal address unchanged. Do not bind the published port to loopback.
- Keep real port numbers, IP addresses, and tokens out of this document. The commands read the port from the deployment.

**Acceptance criteria:**

1. [ ] `PH0-AC-1` (from `P-AC-1`) From another host on the organization network and from outside that network, requests to the service's public hostname and published port get no response, over each applicable IP version.
2. [ ] `PH0-AC-2` (from `P-AC-1`) From the Shape Shifter container, non-destructive requests to both the reconciliation API and the SIMS API succeed.
3. [ ] `PH0-AC-3` (from `P-AC-8`) The rule is part of the firewall configuration loaded at boot, and restarting or redeploying the service does not reopen access.

## Repository Findings

**Repository basis:** branch `security-hardening-december-2026`, commit `a40225e`, 2026-12-28. The uncommitted proposal and phase plan were used. Host facts come from read-only checks made without root on the deployment host the same day.

| Evidence | Finding | Planning implication |
|---|---|---|
| `deployment/container/podman-compose.yml`, `ports` | Publishes `SEAD_AUTHORITY_PORT` without a host address. The live port listens on all IPv4 and IPv6 interfaces. | Filter in the host firewall, not in the Compose file. |
| `/etc/nftables.conf`, `nftables.service` | The service is enabled and active, and loads this file at boot. `ufw` is disabled. The file and `/etc/nftables.d` are readable by root only, so their contents are **unknown**. | Use nftables. Put the rule in its own table, which works whatever the other tables contain. Inspect the file before editing (`T1.2`). |
| `nftables.service`, `ExecReload` and `ExecStop` | Reload runs the whole boot file again; stop flushes all rules. Docker also runs on this host and adds rules at runtime. | Load only the new file. Do not reload, restart, or stop `nftables.service`: this could remove Docker's rules. |
| Network interfaces and DNS | The public hostname resolves to an address that is not on the host, so something upstream forwards traffic. What it forwards is unknown. The hostname has no IPv6 address and the host has no global IPv6 address. | Test from outside before the change. IPv6 is currently limited to the local network segment, but the rule still covers it. |
| Phase plan, Current Position; check on 2026-12-27 | Shape Shifter's requests arrive on the host's loopback interface (`lo`), although a port bound to `127.0.0.1` refuses them. | Accept by interface (`lo`), not by source address. |
| Shape Shifter `deployment/container/podman-compose.yml` | The container receives `backend.env` as environment variables and includes Python. | Test the service URLs that the container actually uses. |
| `deployment/container/scripts/container.sh::restart` | Checks the image, then runs `down` and `up`, which recreates the container. | `make restart` also tests a redeployment on the same port. |

**Rule test, 2026-12-28:** With the `T2.1` rule loaded in an isolated namespace, connections from another namespace failed over IPv4 and IPv6. Connections from the same namespace, to loopback and to its own interface address, succeeded over both. Loading the file twice left one copy of the rule.

## Scope

**In scope:** one nftables rule for the production port, its entry in the boot configuration, and the recorded checks.

**Out of scope:** application code, the Compose file, Shape Shifter settings, NGINX, upstream firewalls, staging, and caller authentication. Phase 2 adds the containment to the deployment documentation.

**Affected:** any client on another host that calls the port directly loses access. Whether such a client exists is unverified. Processes on the deployment host keep access.

## Work Breakdown

Run the host commands in one shell on the deployment host, because later steps use its variables. Stop and report if a result conflicts with this plan.

### Area 1: Record the starting state

**Objective:** The current reachability and firewall configuration are known.

**Affected code:** None.

**Dependencies:** None.

* [ ] `T1.1` **Change:** Record what can reach the service now.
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

* [ ] `T1.2` **Change:** Inspect and back up the boot configuration.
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

**Completion evidence:** Baseline results are recorded and the backup exists.

### Area 2: Block other hosts, now and after a reboot

**Objective:** Only connections arriving on `lo` reach the published port.

**Affected code:** `/etc/nftables.d/sead-authority-service.nft` `NEW`, `/etc/nftables.conf`. Both are host files outside this repository.

**Dependencies:** Area 1. A missing test location does not delay this area.

* [ ] `T2.1` **Change:** Create the rule file and load it.
  * **Target:** `/etc/nftables.d/sead-authority-service.nft` `NEW`.
  * **Current → required:** The port accepts connections on every interface → it drops those that do not arrive on `lo`.
  * **Implementation:**

    ```bash
    sudo tee /etc/nftables.d/sead-authority-service.nft >/dev/null <<NFT
    # Only this host may reach the SEAD Authority Service port.
    # The first two lines let this file be loaded again without duplicating rules.
    table inet sead_authority_service
    delete table inet sead_authority_service

    table inet sead_authority_service {
        chain input {
            type filter hook input priority filter - 10; policy accept;
            iifname != "lo" tcp dport $PORT counter drop
        }
    }
    NFT
    sudo nft -c -f /etc/nftables.d/sead-authority-service.nft &&
      sudo nft -f /etc/nftables.d/sead-authority-service.nft
    sudo nft list table inet sead_authority_service
    ```

  * **Constraints:** `inet` covers IPv4 and IPv6. Keep `policy accept`, so that this table affects no other port, including SSH. The rule also drops packets of connections that are already open from other hosts.
  * **Validation:** The listing shows the real port number. Then run `V-2` at once. If it fails, roll back and stop.

* [ ] `T2.2` **Change:** Load the rule at boot.
  * **Target:** `/etc/nftables.conf`.
  * **Current → required:** The rule exists only in the running firewall → the boot file includes it.
  * **Implementation:** If an existing `include` already matches the new file, change nothing. Otherwise add this as the last line, after any `flush ruleset`:

    ```
    include "/etc/nftables.d/sead-authority-service.nft"
    ```

  * **Constraints:** Do not change other lines. Do not reload or restart `nftables.service`.
  * **Validation:** `V-3`.

**Rollback:** Use this only if Shape Shifter loses access, because it reopens the port to other hosts. If `T2.2` added the `include` line, remove that line first.

```bash
sudo nft delete table inet sead_authority_service
sudo rm /etc/nftables.d/sead-authority-service.nft
sudo nft -c -f /etc/nftables.conf
```

**Completion evidence:** The rule is active, `V-2` passes, and `V-3` shows that the boot file loads it.

### Area 3: Confirm the containment

**Objective:** The checks pass before and after a service restart.

**Affected code:** Results table in this document.

**Dependencies:** Area 2.

* [ ] `T3.1` **Change:** Test the contained service.
  * **Target:** Production service.
  * **Current → required:** Rule loaded but untested from outside → no response from either location.
  * **Implementation:** Run `V-1` from both locations and compare the rule's packet counter before and after (`V-4`). Run `V-5` from an operator's computer.
  * **Validation:** `V-1`, `V-4`, `V-5`.

* [ ] `T3.2` **Change:** Restart the service and repeat the tests.
  * **Target:** Authority Service container.
  * **Current → required:** Behavior after a restart unverified → containment and Shape Shifter access unchanged.
  * **Implementation:** As the Authority Service deployment account, run `cd ~/container && make restart && make healthcheck`. Repeat `V-1` and `V-2`.
  * **Constraints:** The restart briefly interrupts the service. First confirm that no change request or reconciliation is running in Shape Shifter. Keep the image tag and port unchanged.
  * **Validation:** `V-1`, `V-2`.

* [ ] `T3.3` **Change:** Record the results and update the checklists here.
  * **Target:** This document.
  * **Current → required:** Empty results table → date and outcome for every check.
  * **Validation:** Every row is filled in, with no addresses or credentials.

**Completion evidence:** The results table is complete and all three criteria are met.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH0-AC-1` | `T1.1`, `T2.1`, `T3.1`, `T3.2` | `V-1`, `V-4` | No response from either location, before and after the restart |
| `PH0-AC-2` | `T1.1`, `T2.1`, `T3.2` | `V-2` | Both APIs answer from the Shape Shifter container |
| `PH0-AC-3` | `T1.2`, `T2.2`, `T3.2` | `V-1`, `V-3` | The boot file loads the rule; access stays closed after the restart |

## Validation And Testing

| ID | Check and target | Command or method | Covers | Expected result | Baseline |
|---|---|---|---|---|---|
| `V-1` | Reachability from both locations | Outside test below | `PH0-AC-1`, `PH0-AC-3` | After the change: service requests time out, control request connects | Not run: needs other hosts |
| `V-2` | Both APIs from Shape Shifter | Container test below | `PH0-AC-2` | Four lines starting with `200`; readiness contains `"ready":true` | Not run: needs the Shape Shifter account |
| `V-3` | Boot configuration | Boot test below | `PH0-AC-3` | `enabled`, and the table is listed with the correct port | Partial: service is enabled; files need root |
| `V-4` | The rule drops the outside requests | `sudo nft list table inet sead_authority_service` before and after `V-1` | `PH0-AC-1` | Packet count rises for locations that had access at baseline | Not run: rule absent |
| `V-5` | Operator access through SSH | `ssh -N -L 18024:localhost:<port> <user>@<host>`, then `curl -fsS http://localhost:18024/is_alive` in another terminal | Operator access | `{"status":"alive"}` | Not run: needs an operator computer |

No application tests are needed, because no repository code changes.

**Outside test (`V-1`).** Run from each location. On the organization network, repeat with the host's internal name.

```bash
SERVICE_HOST=<public hostname>; PORT=<published port>
dig +short A "$SERVICE_HOST"; dig +short AAAA "$SERVICE_HOST"
curl -4 -sS -m 10 -o /dev/null -w '%{http_code}\n' "http://$SERVICE_HOST:$PORT/is_alive"
# Control: shows that this location can reach the public address at all.
curl -4 -sS -m 10 -o /dev/null -w '%{http_code}\n' "http://$SERVICE_HOST/"
```

`000` with a timeout means no response. Any other HTTP status, including an error status, means that the service is reachable. If the control request fails, the location proves nothing; use another one. If `AAAA` returns an address, repeat with `curl -6`; otherwise record IPv6 as not applicable.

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

**Boot test (`V-3`).** Loads the boot file into a temporary, empty network namespace. The live firewall does not change.

```bash
systemctl is-enabled nftables
sudo nft -c -f /etc/nftables.conf
sudo unshare -n sh -c 'nft -f /etc/nftables.conf && nft list table inet sead_authority_service'
```

If the last command fails only because an existing rule names a network interface that the empty namespace lacks, record that. Then use the second command together with the `include` line as the check.

### Results

| Check | Before the change | After the change | After the restart |
|---|---|---|---|
| `V-1`, organization network | | | |
| `V-1`, outside network | | | |
| `V-2` | | | |
| `V-3` | Not applicable | | Not applicable |
| `V-4` | Not applicable | | Not applicable |
| `V-5` | Not applicable | | Not applicable |

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Firewall rule | `/etc/nftables.d/sead-authority-service.nft` `NEW` (host) | `T2.1` | Rule listed in the running firewall |
| Boot configuration | `/etc/nftables.conf` (host) | `T1.2`, `T2.2` | `V-3` passes |
| Record of checks | This document, Results | `T1.1`, `T3.1`–`T3.3` | All rows filled in |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| Area 1 | Not started | None | |
| Area 2 | Not started | Area 1 | |
| Area 3 | Not started | Area 2 | |

## Definition Of Done

- [ ] All three acceptance criteria have recorded results.
- [ ] The rule is active and included in the boot configuration.
- [ ] Shape Shifter reaches both APIs after the service restart.
- [ ] Deviations, and any client that lost access, are recorded for Phase 1.

## Risks And Open Questions

- **The rule covers one port.** Changing `SEAD_AUTHORITY_PORT`, or starting another instance on a different port, leaves the new port open. Update the rule file and repeat the checks before a port change. Phase 2 covers staging.
- **An unknown direct client may stop working.** Do not reopen the port for it. Offer the SSH tunnel and record the client for Phase 1.
- **No reboot is planned.** `V-3` tests the boot file without one. Confirm that the table is present after the next scheduled reboot.
