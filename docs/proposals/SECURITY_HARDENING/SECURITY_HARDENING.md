# SEAD Authority Service Security Hardening

## Status

Approved 2026-12-27. This proposal defines a practical security baseline for the Authority Service and a severity-based order for reaching it.

## Summary

Restrict the service to trusted network paths, authenticate and authorize callers, and bound the work accepted by its APIs. Deliver these changes incrementally, addressing confirmed critical and high risks first. Preserve SIMS identity behavior and Shape Shifter reconciliation; defer OpenRefine access without precluding its later approval.

The baseline is informed by the [OWASP API Security Top 10](https://owasp.org/API-Security/editions/2023/en/0x11-t10/). It is not a claim of certification or a substitute for assessing the deployed service.

## Problem

The checked-in deployment publishes the API port on all host interfaces, while identity resolution and rejection do not require general caller authentication. Anyone who can reach those routes can attempt identity work. Request and batch sizes are not generally bounded, so a reachable caller can also request excessive work.

The actual staging and production firewall, proxy, and network rules have not been verified. A private network can remove public access, but it does not identify callers or protect against an untrusted workload on that network.

## Scope

- Network exposure, authentication and authorization for the Authority Service HTTP API.
- Request, batch, and result limits for reconciliation and identity operations, and controls for concurrent expensive work where needed.
- CORS, secret handling, transport protection, security logging, and dependency review.
- Coordinated changes for Shape Shifter and SIMS operator clients that call the service.
- A targeted assessment of additional risks and their severity before declaring the baseline complete.

## Non-Goals

- Redesigning SIMS identity policy, reconciliation matching, or the OpenRefine protocol.
- Enabling OpenRefine access during this rollout, including opening an external route or implementing its authentication integration.
- Introducing a general user account system or a new identity provider.
- Securing or load-testing the LLM integration, which uses an internal server (decided 2026-12-28). The LLM capacity checks mentioned below, including in `P-AC-4`, therefore do not apply.
- Claiming a formal security certification or fixing unrelated issues without a risk assessment.

## Current Behavior

- The [Podman configuration](../../../deployment/container/podman-compose.yml) publishes port 8024 by default without a host address. The [operations guide](../../OPERATIONS.md) expects TLS to terminate at a trusted proxy; deployed controls are unknown.
- [Identity resolution and binding-set rejection](../../../src/api/identity_router.py) have no caller authentication dependency. Provider-scope resolution requires a registered contract; [internal scopes do not](../../../src/identity/service.py). The separate [contract-registration policy](../../../src/identity/contracts.py) checks a caller token and allowed scope prefix.
- The [reconciliation request model](../../../src/api/model.py) limits an explicitly requested candidate count to 1–500 but does not cap the number of queries. Candidate verification has a 100-item batch limit. [Identity resolution](../../../src/api/identity_router.py) requires at least one request but has no batch maximum. No general application-level JSON body limit was found. Some [LLM results](../../../src/strategies/llm/llm_strategy.py) can combine individually limited candidate lists.
- The [reconciliation endpoint](../../../src/api/router.py) accepts JSON and form-encoded requests, even though OpenRefine access is deferred by this proposal. The [contract-registration configuration parser](../../../src/identity/contracts.py) logs entire invalid caller entries when a name or scope prefix is missing; an entry can contain a registration token.
- [CORS](../../../main.py) allows all origins, methods, and headers. The [README](../../../README.md) documents OpenRefine use with a local service URL. Whether a deployed OpenRefine client needs an external route or calls the service directly from a browser is unverified.

These are findings from a scoped review, not a complete security audit.

## Proposed Design

### Restrict access and authenticate callers

Remove public access to the service, including alternate proxy paths. Permit only the private network paths needed by the Shape Shifter backend and approved SIMS operator clients. Choose a private interface, private network, or tunnel after checking the actual deployment topology; do not assume a loopback-only bind is reachable from another container.

Require a distinct bearer token for each approved caller. Enforce authentication centrally for all API routes, including interactive documentation, except explicitly documented non-sensitive health checks. Grant each caller only the operations it needs. Missing, invalid, or unauthorized credentials must fail closed; missing server configuration must not enable anonymous access.

The client matrix sets the maximum API access for each client; individual callers still need explicit operation grants.

| Client | Reconciliation API | SIMS API | Rollout |
|---|---|---|---|
| Shape Shifter | ✓ | ✓ | Initial |
| SIMS Client | — | ✓ | When available |
| SIMS operator CLI | — | ✓ | Initial |
| OpenRefine | ✓ | — | Future only; not enabled by this proposal |

The [SIMS Client](https://github.com/humlab-sead/sead_change_control/issues/509) is the command `sims-allocate` in `sead_change_control`, which gets IDs and UUIDs for change requests. It has no commands for reading binding sets, so the SIMS-only operator CLI, `scripts/sims_operator.py`, stays. Each has its own caller credential. Verify the SIMS Client when its caller is added to the running service.

Preserve the reconciliation protocol's request and response contracts, and allow a new reconciliation-only caller to be configured without changing an application hardcoded client list. A future OpenRefine client requires separate approval, a compatible way to supply credentials, and an approved network path; see [Future path for OpenRefine](#future-path-for-openrefine). Do not add an anonymous bypass or weaken SIMS authorization for it.

For SIMS, grant operations per caller without restricting those grants by source scope. The following matrix applies to each approved caller, including the Shape Shifter backend and operator tools. Each listed action requires its own grant; a caller does not receive the other actions automatically.

| Caller with grant | Permitted operation | Scope of access |
|---|---|---|
| Resolve identities | Resolve and bind a batch | All source scopes, subject to provider-contract rules |
| Read binding sets | Read a binding set | All binding sets |
| Confirm binding sets | Confirm a binding set | All binding sets |
| Reject binding sets | Reject a binding set | All binding sets |
| Associate change requests | Associate a change request with a binding set | All binding sets |
| Detect changes | Compare and update a tracked identity's content hash | All tracked identities |
| Register scope contracts | Register provider-scope contracts | Only prefixes permitted by the separate registration policy |
| Read SIMS metadata | Read capabilities, scopes, or scope contracts | Each granted read operation covers all scopes |

Binding-set and change-detection authorization depends on the caller's operation grant, not on knowledge of a UUID or a source scope attached to the record. Apply the same rule to binding sets without a submission; retain existing lifecycle checks. Keep the existing SIMS contract-registration token and scope-prefix check as additional registration requirements. A registered provider contract is not proof of the identity or permission of a caller making a later resolution request.

Identify each supported caller and document and configure its required grants before enforcement. A grant to read SIMS metadata does not grant identity writes, and no caller receives an operation merely because it appears in the matrix.

Store tokens in the deployment's protected secret configuration, never in URLs or logs. Support revocation and rotation. Protect tokens in transit with TLS or an authenticated tunnel when traffic crosses an untrusted network; retain the existing trusted-proxy arrangement where appropriate.

### Future path for OpenRefine

OpenRefine may become a client later. The main use case is data providers who reconcile their own data before they deliver it. They work outside the trusted network, and OpenRefine has [no built-in way](https://github.com/OpenRefine/OpenRefine/issues/2015) to send credentials to a reconciliation service. This section describes a path that fits the baseline. It does not approve or plan it.

```
Provider's OpenRefine → HTTPS → reconciliation gateway → private path → Authority Service
```

- **The Authority Service stays private.** Only a separate gateway is public. It forwards reconciliation routes only and has no route to SIMS.
- **The gateway is an ordinary caller.** It has its own bearer token with the reconciliation grant only. Adding it needs configuration, not a change to the authentication design.
- **Each provider has a personal key.** The provider enters a gateway address that contains the key, so an unmodified OpenRefine can be used. The key is valid only at the gateway, expires, and can be revoked. It is not an Authority Service token.
- **The gateway protects the service.** It limits requests per provider, handles browser requests (CORS), and keeps provider keys out of its logs. The limits in [Bound API work](#bound-api-work) still apply behind it.

A key in an address can leak through browser history, shared projects, or logs. The rule against tokens in URLs still applies to Authority Service tokens. The later proposal must decide whether this risk is acceptable for a key that gives only temporary reconciliation access. It must also confirm that OpenRefine keeps the key in all its requests, and that the links in the service description point to the gateway.

The [OpenRefine Authenticator](https://github.com/RefinePro/OpenRefine_Authenticator) extension can add credentials to requests, but it states support for OpenRefine 3.3 only and every provider would have to install it. Do not depend on it unless a later check shows that it works with current versions.

### Bound API work

Set documented limits for HTTP body bytes, reconciliation query batches, identity batches, nested input, and returned candidates. Enforce a body limit even when a request is streamed or has no `Content-Length`. Choose values from representative workloads before enforcement rather than assuming a safe batch size.

Check representative concurrent traffic in staging for each expensive reconciliation strategy enabled in the deployment. Set execution timeouts or concurrency limits where the check identifies a need, then repeat the check. Deployed database and LLM capacity has not been verified.

Reject oversized or invalid requests with clear client errors before identity writes. Preserve supported request and response contracts, existing candidate-verification limits, and SIMS batch atomicity, idempotency, and `shares_identity_with` references. Do not silently split an identity batch: doing so could change those guarantees.

### CORS and operational checks

Disable CORS if no approved rollout client calls the service directly from a browser. Otherwise allow only approved origins, methods, and headers. CORS is not an access-control mechanism. Assess any OpenRefine-specific CORS needs separately when its access is proposed.

Record authentication failures and operational errors without logging credentials or unnecessary request data. Report invalid contract-registration configuration without logging raw caller entries or their secrets, including malformed non-mapping entries. Review database permissions, deployment configuration, dependencies, and other relevant API risks; rank confirmed findings by impact and likelihood. Address newly confirmed critical or high findings before lower-severity work, or document an explicit, time-limited risk acceptance with a mitigation.

## Alternatives Considered

- **Private networking alone:** the smallest immediate containment, but it trusts every workload that can reach the service. Retain it as a layer, not the only caller protection.
- **Contract registration as authentication:** rejected. It authorizes registration for a scope, not later API calls.
- **Per-caller source-scope allowlists:** not part of this baseline. Each granted SIMS operation applies across scopes, except for the existing additional contract-registration check.
- **Public API with CORS restrictions:** rejected. CORS governs browsers and does not prevent direct HTTP clients from calling the service.

## Risks And Tradeoffs

- Requiring credentials or changing the bind address can interrupt Shape Shifter and SIMS operator tools. Identify their routes before enforcement. Existing OpenRefine access may stop; its future credential support and network path have not been verified.
- Limits chosen without workload data can reject legitimate imports. Identity requests cannot be split automatically without considering atomicity, retry behavior, and shared-identity references.
- Static caller tokens require secure distribution and rotation. A compromised caller can perform its granted operations across all source scopes, apart from the separate contract-registration restriction. Do not grant a caller an operation if it cannot be trusted with all scopes.

## Testing And Validation

Use staging and a disposable identity database to check network access from an untrusted host, the backend container, and the approved SIMS operator client, including IPv4, IPv6, and proxy routes where applicable. Verify that missing, invalid, revoked, and insufficiently authorized credentials fail, while approved callers and the existing contract-registration checks continue to work. Check that Shape Shifter can use its granted operations in both APIs, the SIMS operator client cannot access reconciliation, and unapproved callers cannot access either API. In staging, configure a separate reconciliation-only test caller without changing application code and verify it cannot access SIMS; this does not enable or validate OpenRefine.

After production cutover and after every rollback that changes routing, verify from outside the trusted network that the Authority Service cannot be reached through its public hostname or published host port, including applicable IPv4, IPv6, and alternate proxy paths. An authentication rejection alone does not demonstrate network containment. From their approved paths, use the Shape Shifter backend and approved SIMS-only operator CLI to perform representative authenticated, non-destructive operations. The operator CLI stays in use for these checks, because the SIMS Client has no commands that only read. Verify the SIMS Client when its caller is added to the running service. Record the checks and results without credentials.

For each SIMS operation, verify that a caller with the grant succeeds where the existing operation rules allow it and a caller without the grant is denied without writes. Exercise all-scope grants across at least two source scopes, binding sets with and without a submission, and change detection for a tracked identity. Test contract registration separately with permitted and unauthorized scope prefixes, and confirm that it rejects an invalid registration token even when the general operation grant is present.

Exercise request and result limits at the selected boundary and just above it, including streamed bodies without `Content-Length`. Test the body cap for every supported request encoding, including JSON and form-encoded reconciliation, without enabling OpenRefine access. Confirm rejected identity requests write nothing. Run reconciliation protocol, Shape Shifter, and SIMS regression tests, including retries and shared-identity references.

Before the staging concurrency check, document the representative workload mix, concurrency, duration, and pass/fail thresholds for latency, errors, and database and LLM capacity where used. Record the results for each expensive strategy and repeat the check after adding any needed timeout or concurrency limits. Use non-production resources and record any differences that limit conclusions about deployed capacity.

Check that logs omit both the existing contract-registration token and the new bearer tokens, including when registration configuration has missing names, missing scope prefixes, or malformed non-mapping entries. Confirm that invalid entries still produce useful warnings without their raw contents.

## Acceptance Criteria

- `P-AC-1` The staged deployment has no public path to the API, and approved backend and SIMS operator connections work through documented private paths. After production cutover and every rollback that changes routing, recorded checks confirm that the service is unreachable from outside the trusted network through its public hostname and published host port, while the Shape Shifter backend and an approved SIMS-only operator CLI work through their approved paths. Verify the proposed SIMS Client when deployed.
- `P-AC-2` Every API route is authenticated and authorized for its caller, except explicitly documented non-sensitive health checks; missing configuration does not permit anonymous access.
- `P-AC-3` Contract registration still checks the caller token and scope prefix, and identity resolution retains its provider-contract rules, atomicity, idempotency, and shared-identity behavior.
- `P-AC-4` Documented body, batch, nested-input, and result limits are enforced and tested at and above their boundaries, including the body cap for each supported request encoding; rejected identity batches cause no writes. A recorded staging check of representative concurrent traffic meets predefined latency, error, and database and LLM capacity thresholds for each expensive strategy enabled in the deployment, using execution timeouts or concurrency limits where needed.
- `P-AC-5` CORS is disabled or restricted to documented, approved browser clients, and Shape Shifter reconciliation workflows continue to work.
- `P-AC-6` Caller secrets can be provisioned, rotated, and revoked without appearing in URLs or logs; traffic across untrusted networks protects them in transit. Tests confirm logs omit both registration and bearer tokens, including for invalid contract-registration configuration, while retaining useful warnings.
- `P-AC-7` The targeted security assessment covers deployment access, API authorization, resource exhaustion, secrets, database permissions, and dependencies. Confirmed critical and high findings are fixed or have an explicit, time-limited risk acceptance and mitigation.
- `P-AC-8` Staging validation demonstrates the controls and a rollout and rollback procedure that does not restore public access or bypass the existing contract-registration check. Production checks are recorded as required by `P-AC-1`.
- `P-AC-9` Each approved SIMS caller's grants are documented, and it can perform only those operations. Each grant applies across source scopes, including to binding sets without a submission and to tracked identities. Contract registration remains subject to `P-AC-3`.
- `P-AC-10` Shape Shifter receives its required operation grants for both APIs; the SIMS Client and temporary operator CLI can receive SIMS grants only. OpenRefine is not enabled during this rollout. A future reconciliation-only caller can be configured without application code changes, and tests confirm it cannot access SIMS.

## Planning Handoff

- Use network restriction and caller authentication together. Assign SIMS operation grants per caller across all scopes, while retaining the additional registration token and scope-prefix check. Deploy client credential support before enforcing the new authentication requirement.
- Preserve identity batch semantics, Shape Shifter reconciliation, and the reconciliation protocol contracts. Do not use an authentication bypass as a public migration fallback.
- Before planning network changes, verify host and container topology, proxy routes, and operator access. Before production cutover, identify the external test location, public hostname, published host port, approved client paths, and production-safe checks for the backend and temporary SIMS operator CLI. Identify any affected OpenRefine or browser users before rollout; enabling their access is deferred.
- When the SIMS Client's caller is added to the running service, validate the client on its approved path. The operator CLI stays, because the client has no commands for reading binding sets. A later OpenRefine proposal must assess credential support, network access, and any browser or CORS requirements without bypassing authentication, starting from the [described path](#future-path-for-openrefine). Work on this baseline must not rule that path out.
- Before planning request-limit work, agree on measured workload sizes, numerical limits, and how callers report oversized requests. Before the staging concurrency check, define its workload and pass/fail thresholds and identify production-capacity differences. Confirm the secret distribution and rotation procedure before authentication enforcement.
- Validate each increment in staging; assess new findings as they are discovered rather than waiting for the end of the work.

## Recommended Delivery Order

1. Contain confirmed public exposure and address any other confirmed critical risks. Check production containment and approved client access after cutover and routing-changing rollbacks as required by `P-AC-1`.
2. Add caller authentication and authorization, coordinating client changes before enforcement.
3. Address request and batch limits and other confirmed medium risks.
4. Remove or restrict unnecessary CORS and complete remaining lower-severity improvements.

Reorder work when a newly verified finding has greater severity or a dependency requires it.

## Final Recommendation

Prepare a separate phase plan for the approved baseline. Start by verifying and restricting deployed network access, then add caller authentication without changing SIMS identity guarantees.
