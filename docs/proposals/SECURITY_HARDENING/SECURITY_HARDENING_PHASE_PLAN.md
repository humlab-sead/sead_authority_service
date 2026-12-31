# SEAD Authority Service Security Hardening: Phase Plan

Source: [approved security hardening proposal](./SECURITY_HARDENING.md).

## Summary

Phases 0 and 1 are complete: the host firewall already blocks other hosts from the production service, and the private access paths are selected. Next, complete those paths, authenticate callers, limit API work, and validate the complete baseline. Address newly confirmed critical or high risks according to their severity rather than waiting for the phase that would otherwise cover them.

## Problem

The checked-in deployment publishes the API port without a host address, and the API does not generally authenticate callers or bound request work. The production host firewall blocks the port from other hosts, but it is the only network barrier. Staging is not installed.

## Scope

This plan covers Authority Service deployment and API controls, the required Shape Shifter and SIMS operator-client changes, staging validation, and production cutover and rollback checks.

It does not enable OpenRefine access, redesign SIMS identity or reconciliation, or introduce a general user account system. OpenRefine access requires separate approval. The LLM integration is out of scope (decided 2026-12-28), so the LLM capacity checks in Phase 4 do not apply.

## Current Position

- The proposal was approved on 2026-12-27. It requires private network paths and per-caller authentication and operation grants, not either control alone.
- The checked-in Podman configuration publishes the default port without a host address.
- On 2026-12-27, the production service listened on all host interfaces, and no reverse-proxy route to it was found on the deployment host. On 2026-12-28, the host firewall was found to drop incoming traffic by default over IPv4 and IPv6, and no rule accepts the service port from another host. The rules load at boot. Tests from the organization network and from outside it got no response from the port, before and after a service restart.
- On 2026-12-27, the production Shape Shifter container already called the service over an internal address of the deployment host. That container could reach ports published on all interfaces, but not ports bound to loopback only.
- Shape Shifter is the only SIMS client in use (stated by the maintainer, 2026-12-27).
- The application allows all CORS origins, methods, and headers. Identity resolution has no batch maximum; reconciliation limits an explicitly requested candidate count but does not cap its query batch.
- Contract registration has its own token and scope-prefix policy. Its configuration parser can log raw invalid caller entries.
- The SIMS Client is the command `sims-allocate` in `sead_change_control`. It has no commands for reading binding sets, so the approved SIMS-only operator CLI stays.

## Phase Plan

### Phase 0: Confirm Production Network Containment

**Goal**

Confirm that other hosts cannot reach the production service while Shape Shifter keeps working.

**Focus**

- Check from outside the deployment host what can reach the published port, and read the host firewall rules.
- Rely on the existing host firewall, which drops incoming traffic by default. Do not add a separate rule for the port.
- Keep Shape Shifter on its existing internal address; no Shape Shifter change is needed. Do not bind the published port to loopback, because the Shape Shifter container cannot reach it there.
- Operators who need direct access use an SSH tunnel to the deployment host, from a network from which the host accepts SSH.

**Depends On**

- Root access on the deployment host to read the firewall rules. It does not wait for any other phase.

**Outputs**

- Confirmation that the production service is reachable only from the deployment host, including the Shape Shifter container on it, and a record of the checks in the [Phase 0 task plan](./SECURITY_HARDENING_PHASE_0_TASK_PLAN.md).

**Acceptance Criteria**

- `PH0-AC-1` (from `P-AC-1`) From another host on the organization network and from outside that network, requests to the service's public hostname and published port get no response, over each applicable IP version.
- `PH0-AC-2` (from `P-AC-1`) From the Shape Shifter container, non-destructive requests to both the reconciliation API and the SIMS API succeed.
- `PH0-AC-3` (from `P-AC-8`) The block is part of the firewall configuration loaded at boot, and restarting or redeploying the service does not reopen access.

**Validation Milestones**

- `VM-0` Test from outside the deployment host and from the Shape Shifter container (`PH0-AC-1`, `PH0-AC-2`). A request made on the deployment host to its own address is not an outside test. Confirm that the boot configuration contains the block and repeat the tests after a service restart (`PH0-AC-3`).

**Task-Plan Handoff**

- The task plan holds the results. This phase does not identify callers: any process on the deployment host can still call the service until Phase 3.

**Readiness**

Complete, 2026-12-28. All three acceptance criteria are met.

### Phase 1: Verify Deployment and Select Private Paths

**Goal**

Establish how the service and its clients communicate, and select the private paths that Phase 0 does not already settle.

**Focus**

- Verify staging and production host and container topology, published ports, firewall rules, proxy routes, and applicable IPv4 and IPv6 paths. Identify an external test location and production-safe checks.
- Identify Shape Shifter, SIMS operator, browser, and OpenRefine usage; select approved private paths and determine how an approved temporary SIMS-only CLI will be available.
- Start the targeted security assessment and rank confirmed findings. Escalate critical and high risks as they are found.

**Depends On**

- The approved proposal and access to deployment information and appropriate test locations. Phase 0 does not wait for this phase.

**Outputs**

- Verified access inventory, selected private paths, approved client and operator-check arrangements, and an initial ranked risk record.

**Acceptance Criteria**

- `PH1-AC-1` (from `P-AC-1`, `P-AC-8`) The inventory records the applicable host, container, proxy, IPv4, and IPv6 paths, approved clients, external test location, and production-safe checks; a private access approach is selected.
- `PH1-AC-2` (from `P-AC-7`) The assessment records and ranks findings identified so far across deployment access, API authorization, resource exhaustion, secrets, database permissions, and dependencies.

**Validation Milestones**

- `VM-1` Check the inventory and selected paths against the deployed configuration and observed connectivity; confirm that the risk record covers the listed areas (`PH1-AC-1`, `PH1-AC-2`).

**Task-Plan Handoff**

- Discovery and selection are the outputs of this phase; do not assume the checked-in port binding establishes public reachability. Record unavailable deployment access or test locations as blockers.

**Readiness**

Complete, 2026-12-28. Both acceptance criteria are met; the results are in the [Phase 1 task plan](./SECURITY_HARDENING_PHASE_1_TASK_PLAN.md).

### Phase 2: Complete Private Access Paths

**Goal**

Contain staging, give approved operator clients a private path, and keep containment through rollout and rollback.

**Focus**

- Apply the selected private network or tunnel arrangement in staging. Keep the existing host firewall block in production unless a replacement has been verified from outside the deployment host.
- Record in the deployment documentation that the containment depends on the host firewall, and prepare the rollout and rollback procedure.
- Make the approved temporary SIMS-only CLI available for operator checks. Do not enable OpenRefine as part of this rollout.
- Check containment and approved client access after production cutover and every rollback that changes routing.

**Depends On**

- Phase 0's containment; Phase 1's selected paths, external test location, and production-safe checks; an approved SIMS-only operator CLI must be available for the cutover checks.

**Outputs**

- Private staging access, a containment-preserving rollout and rollback procedure, and recorded routing-change checks.

**Acceptance Criteria**

- `PH2-AC-1` (from `P-AC-1`, `P-AC-8`) Staging has no public API path and approved backend and SIMS operator connections work on documented private paths. After production cutover and each routing-changing rollback, recorded checks show the public hostname and published host port are unreachable from outside the trusted network, including applicable IPv4, IPv6, and alternate proxy paths; approved clients complete non-destructive operations.
- `PH2-AC-2` (from `P-AC-1`, `P-AC-8`) The rollout and rollback procedure does not restore public access or bypass the existing contract-registration check. Missing client access or test locations block completion of the applicable cutover validation.

**Validation Milestones**

- `VM-2` Test from outside the trusted network and from the approved client paths in staging; repeat the specified production checks after cutover and routing-changing rollbacks. An authentication rejection alone is not a successful containment check (`PH2-AC-1`, `PH2-AC-2`).

**Task-Plan Handoff**

- Use the Phase 1 topology decision; do not assume a loopback bind is reachable from another container. Identify the approved CLI and test locations before production cutover. Validate the SIMS Client when its caller is added to the running service. The operator CLI stays, because the client has no commands for reading binding sets.

**Readiness**

Complete, 2026-12-29. Both acceptance criteria are met; the results are in the [Phase 2 task plan](./SECURITY_HARDENING_PHASE_2_TASK_PLAN.md). The disposable staging instance is stopped and is kept for Phases 3–5, then removed; there must not be two permanent instances. While it is stopped, test Shape Shifter uses its earlier address, where nothing listens.

### Phase 3: Authenticate and Authorize Callers

**Goal**

Require caller credentials and operation grants without changing SIMS or reconciliation contracts.

**Focus**

- Deploy client credential support before enforcing central authentication on API routes and interactive documentation, except documented non-sensitive health checks.
- Configure per-caller grants, secret provisioning, rotation and revocation, and protection in transit across untrusted networks. Retain the separate contract-registration token and prefix checks.
- Prevent bearer and registration tokens from appearing in logs, including invalid or malformed contract-registration configuration.

**Depends On**

- Phase 1's identified callers and Phase 2's approved private paths; decisions on each caller's grants, health-check exceptions, and secret distribution and rotation.

**Outputs**

- Authenticated Authority Service and clients, documented caller grants and secret procedures, and regression results for SIMS and reconciliation.

**Acceptance Criteria**

- `PH3-AC-1` (from `P-AC-2`, `P-AC-6`) All API routes, including interactive documentation, require caller authentication and authorization except documented non-sensitive health checks. Missing configuration, missing or invalid credentials, revoked credentials, and insufficient grants fail closed. Distinct caller secrets can be provisioned, rotated, and revoked and are protected in transit across untrusted networks.
- `PH3-AC-2` (from `P-AC-3`, `P-AC-9`, `P-AC-10`) Shape Shifter has its required grants for both APIs; the operator CLI and proposed SIMS Client receive SIMS grants only. Each documented SIMS operation grant applies across scopes, including binding sets without a submission and tracked identities. Contract registration still requires its separate token and permitted prefix; provider-contract rules, batch atomicity, idempotency, shared-identity behavior, and reconciliation contracts are preserved. A reconciliation-only caller can be configured without application code changes and cannot access SIMS.
- `PH3-AC-3` (from `P-AC-6`) Authentication failures and operational errors are recorded without credentials or unnecessary request data. Logs omit bearer and registration tokens, including for missing names, missing prefixes, and malformed non-mapping contract-registration entries, while retaining useful warnings.

**Validation Milestones**

- `VM-3` Exercise every SIMS operation with and without its grant across at least two source scopes, including binding sets with and without submissions and change detection. Verify registration token and prefix checks separately, test caller separation and credential lifecycle, and run identity and reconciliation regressions (`PH3-AC-1`, `PH3-AC-2`).
- `VM-4` Inspect captured logs for both token types and useful warnings under valid and invalid configuration (`PH3-AC-3`).

**Task-Plan Handoff**

- Decide and document each caller's required grants, allowed health exceptions, and secret distribution and rotation procedure before enforcement. Metadata reads do not grant writes; a provider contract is not caller authorization. OpenRefine remains disabled.

**Readiness**

Completed 2026-12-29. Authority Service v2.5.0 and Shape Shifter 2.19.0 run in production, and the task plan has the results. The maintainer accepted that some logs still contain query text (`R-6`). The maintainer approved the decisions on caller grants, health-check exceptions, and secret handling on 2026-12-29. They are recorded in the [Phase 3 task plan](./SECURITY_HARDENING_PHASE_3_TASK_PLAN.md#decisions) as `D-8`–`D-10`. A release without caller authentication is no longer an acceptable rollback target.

### Phase 4: Bound Requests and Expensive Work

**Goal**

Limit API resource use without changing identity batch guarantees or supported request encodings.

**Focus**

- Select body, reconciliation and identity batch, nested-input, and result limits from representative workloads. Preserve the existing candidate-verification limit.
- Measure representative concurrent traffic for each expensive enabled strategy; add timeouts or concurrency limits where needed and repeat the check.
- Reject invalid or oversized identity requests before writes; never silently split a batch.

**Depends On**

- Representative workload measurements and decisions on numerical limits, caller error reporting, concurrency workload, and latency, error, database, and LLM capacity thresholds. Integrated staging checks must use the authentication controls when Phase 3 is active.

**Outputs**

- Documented and enforced limits, caller-facing errors, and recorded boundary and capacity checks.

**Acceptance Criteria**

- `PH4-AC-1` (from `P-AC-3`, `P-AC-4`) Documented body, batch, nested-input, and result limits are enforced at their selected boundaries; oversized requests receive clear client errors and oversized results are not returned. Body limits cover streamed requests without `Content-Length` and every supported encoding, including JSON and form-encoded reconciliation. Rejected identity requests write nothing; atomicity, idempotency, and shared-identity references remain intact.
- `PH4-AC-2` (from `P-AC-4`) Each expensive enabled strategy meets predefined latency, error, and database and, where used, LLM capacity thresholds under a recorded representative staging workload, with timeouts or concurrency limits where needed. Production-capacity differences that limit the conclusions are recorded.

**Validation Milestones**

- `VM-5` Test each selected boundary and the first value above it, including effective returned candidate counts, streamed bodies, and supported encodings; run identity retry and shared-identity regressions (`PH4-AC-1`).
- `VM-6` Record workload mix, concurrency, duration, thresholds, and results for each expensive strategy; repeat after any required control is added (`PH4-AC-2`).

**Task-Plan Handoff**

- Agree on measured workload sizes, numerical limits, error reporting, and concurrency thresholds before planning implementation. Do not silently split identity batches or weaken the existing candidate-verification limit.

**Readiness**

Not ready. The caller authentication of Phase 3 is active, so staging checks must send caller tokens. Requires measured workload sizes and decisions on limits, error reporting, and staging concurrency thresholds.

### Phase 5: Complete the Baseline and Validate Rollout

**Goal**

Close the remaining assessed risks and validate the combined controls and rollback.

**Focus**

- Disable CORS if no approved rollout client calls from a browser; otherwise restrict it to approved origins, methods, and headers.
- Complete the targeted assessment and resolve confirmed critical and high risks or record time-limited acceptance with mitigation.
- Validate the combined deployment and client workflows in staging and record the required production routing checks.

**Depends On**

- Phase 1's client and browser-use findings and the applicable containment, authentication, and limit outputs from Phases 2–4.

**Outputs**

- Restricted or disabled CORS, completed risk assessment, and an integrated validation and rollout record.

**Acceptance Criteria**

- `PH5-AC-1` (from `P-AC-5`, `P-AC-10`) CORS is disabled or restricted to documented approved browser clients; Shape Shifter reconciliation continues to work and OpenRefine is not enabled.
- `PH5-AC-2` (from `P-AC-7`) The assessment covers deployment access, API authorization, resource exhaustion, secrets, database permissions, dependencies, and other relevant API risks. Every confirmed critical or high finding is fixed or has explicit, time-limited risk acceptance and mitigation.
- `PH5-AC-3` (from `P-AC-1`, `P-AC-8`) Staging demonstrates the combined controls and a rollout and rollback that preserve private access and the contract-registration check. The required production cutover and routing-changing rollback checks are recorded.

**Validation Milestones**

- `VM-7` Check CORS against the approved client inventory and run Shape Shifter reconciliation regressions (`PH5-AC-1`).
- `VM-8` Review the assessment and risk dispositions, then exercise the combined staging controls, rollout, and rollback; verify the production check records required by Phase 2 (`PH5-AC-2`, `PH5-AC-3`).

**Task-Plan Handoff**

- Decide whether any approved rollout client needs browser access and identify its allowed origins, methods, and headers. Carry forward unresolved risks and deployment differences; do not treat an untested SIMS Client or OpenRefine as validated.

**Readiness**

Requires the Phase 1 browser-use decision, completed Phase 2–4 outputs, and disposition of remaining critical and high findings.

## Cross-Phase Rules

- Assess new findings throughout the work. Address confirmed critical and high risks before lower-severity work, or record explicit time-limited risk acceptance and mitigation.
- Keep the Phase 0 containment until a verified replacement is in place.
- Keep approved private paths and the existing contract-registration check in place during rollout and rollback; do not use anonymous access as a migration fallback.
- Preserve SIMS batch atomicity, idempotency, and shared-identity references, and preserve supported reconciliation request and response contracts.
- Deploy caller credential support before authentication enforcement. Use the SIMS-only operator CLI for operator checks; it stays after the SIMS Client is deployed.
- Validate each increment in staging. Reorder work when a newly confirmed risk or a real dependency requires it.

## Validation Strategy

Use focused contract and regression tests for API behavior, staging checks for combined controls and representative capacity, and recorded external and approved-client checks for production routing changes. Use a disposable identity database for tests that write identity data. Each phase's milestones identify its acceptance criteria; exact commands and fixtures belong in its task plan.
