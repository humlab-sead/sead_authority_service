# SEAD Authority Service Security Hardening

## Status

Proposed change. This proposal defines a practical security baseline for the Authority Service and a severity-based order for reaching it.

## Summary

Restrict the service to trusted network paths, authenticate and authorize callers, and bound the work accepted by its APIs. Deliver these changes incrementally, addressing confirmed critical and high risks first. Preserve SIMS identity behavior and supported reconciliation clients throughout the rollout.

The baseline is informed by the [OWASP API Security Top 10](https://owasp.org/API-Security/editions/2023/en/0x11-t10/). It is not a claim of certification or a substitute for assessing the deployed service.

## Problem

The checked-in deployment publishes the API port on all host interfaces, while identity resolution and rejection do not require general caller authentication. Anyone who can reach those routes can attempt identity work. Request and batch sizes are not generally bounded, so a reachable caller can also request excessive work.

The actual staging and production firewall, proxy, and network rules have not been verified. A private network can remove public access, but it does not identify callers or protect against an untrusted workload on that network.

## Scope

- Network exposure, authentication and authorization for the Authority Service HTTP API.
- Request, batch, and result limits for reconciliation and identity operations.
- CORS, secret handling, transport protection, security logging, and dependency review.
- Coordinated changes for Shape Shifter and operator tools that call the service.
- A targeted assessment of additional risks and their severity before declaring the baseline complete.

## Non-Goals

- Redesigning SIMS identity policy, reconciliation matching, or the OpenRefine protocol.
- Introducing a general user account system or a new identity provider.
- Claiming a formal security certification or fixing unrelated issues without a risk assessment.

## Current Behavior

- The [Podman configuration](../../../deployment/container/podman-compose.yml) publishes port 8024 by default without a host address. The [operations guide](../../OPERATIONS.md) expects TLS to terminate at a trusted proxy; deployed controls are unknown.
- [Identity resolution and binding-set rejection](../../../src/api/identity_router.py) have no caller authentication dependency. Provider-scope resolution requires a registered contract; [internal scopes do not](../../../src/identity/service.py). The separate [contract-registration policy](../../../src/identity/contracts.py) checks a caller token and allowed scope prefix.
- The [reconciliation request model](../../../src/api/model.py) limits an explicitly requested candidate count to 1–500 but does not cap the number of queries. Candidate verification has a 100-item batch limit. [Identity resolution](../../../src/api/identity_router.py) requires at least one request but has no batch maximum. No general application-level JSON body limit was found. Some [LLM results](../../../src/strategies/llm/llm_strategy.py) can combine individually limited candidate lists.
- [CORS](../../../main.py) allows all origins, methods, and headers. Shape Shifter and operator tools are the intended callers in this review, while the [README](../../../README.md) also documents OpenRefine use. Whether a deployed client calls the service directly from a browser is unverified.

These are findings from a scoped review, not a complete security audit.

## Proposed Design

### Restrict access and authenticate callers

Remove public access to the service, including alternate proxy paths. Permit only the network paths needed by the Shape Shifter backend and authorized operators. Choose a private interface, private network, or tunnel after checking the actual deployment topology; do not assume a loopback-only bind is reachable from another container.

Require a distinct bearer token for each approved caller. Enforce authentication centrally for all API routes, including interactive documentation, except explicitly documented non-sensitive health checks. Grant each caller only the operations it needs. Missing, invalid, or unauthorized credentials must fail closed; missing server configuration must not enable anonymous access.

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

### Bound API work

Set documented limits for HTTP body bytes, reconciliation query batches, identity batches, nested input, and returned candidates. Enforce a body limit even when a request is streamed or has no `Content-Length`. Bound expensive reconciliation work as needed. Choose values from representative workloads before enforcement rather than assuming a safe batch size.

Reject oversized or invalid requests with clear client errors before identity writes. Preserve supported request and response contracts, existing candidate-verification limits, and SIMS batch atomicity, idempotency, and `shares_identity_with` references. Do not silently split an identity batch: doing so could change those guarantees.

### CORS and operational checks

Disable CORS if no supported browser client calls the service directly. Otherwise allow only approved origins, methods, and headers. CORS is not an access-control mechanism.

Record authentication failures and operational errors without logging credentials or unnecessary request data. Review database permissions, deployment configuration, dependencies, and other relevant API risks; rank confirmed findings by impact and likelihood. Address newly confirmed critical or high findings before lower-severity work, or document an explicit, time-limited risk acceptance with a mitigation.

## Alternatives Considered

- **Private networking alone:** the smallest immediate containment, but it trusts every workload that can reach the service. Retain it as a layer, not the only caller protection.
- **Contract registration as authentication:** rejected. It authorizes registration for a scope, not later API calls.
- **Per-caller source-scope allowlists:** not part of this baseline. Each granted SIMS operation applies across scopes, except for the existing additional contract-registration check.
- **Public API with CORS restrictions:** rejected. CORS governs browsers and does not prevent direct HTTP clients from calling the service.

## Risks And Tradeoffs

- Requiring credentials or changing the bind address can interrupt Shape Shifter, operator tools, or OpenRefine. Identify supported callers and their routes before enforcement.
- Limits chosen without workload data can reject legitimate imports. Identity requests cannot be split automatically without considering atomicity, retry behavior, and shared-identity references.
- Static caller tokens require secure distribution and rotation. A compromised caller can perform its granted operations across all source scopes, apart from the separate contract-registration restriction. Do not grant a caller an operation if it cannot be trusted with all scopes.

## Testing And Validation

Use staging and a disposable identity database to check network access from an untrusted host, the backend container, and an operator client, including IPv4, IPv6, and proxy routes where applicable. Verify that missing, invalid, revoked, and insufficiently authorized credentials fail, while approved callers and the existing contract-registration checks continue to work.

For each SIMS operation, verify that a caller with the grant succeeds where the existing operation rules allow it and a caller without the grant is denied without writes. Exercise all-scope grants across at least two source scopes, binding sets with and without a submission, and change detection for a tracked identity. Test contract registration separately with permitted and unauthorized scope prefixes, and confirm that it rejects an invalid registration token even when the general operation grant is present.

Exercise request and result limits at the selected boundary and just above it, including streamed bodies without `Content-Length`. Confirm rejected identity requests write nothing. Run reconciliation and SIMS regression tests, including retries, shared-identity references, and supported OpenRefine or browser workflows. Check that logs do not contain tokens.

## Acceptance Criteria

- `P-AC-1` The staged deployment has no public path to the API, and approved backend and operator connections work through documented private paths.
- `P-AC-2` Every API route is authenticated and authorized for its caller, except explicitly documented non-sensitive health checks; missing configuration does not permit anonymous access.
- `P-AC-3` Contract registration still checks the caller token and scope prefix, and identity resolution retains its provider-contract rules, atomicity, idempotency, and shared-identity behavior.
- `P-AC-4` Documented body, batch, nested-input, and result limits are enforced and tested at and above their boundaries; rejected identity batches cause no writes.
- `P-AC-5` CORS is disabled or restricted to documented, approved browser clients, and supported reconciliation workflows continue to work.
- `P-AC-6` Caller secrets can be provisioned, rotated, and revoked without appearing in URLs or logs; traffic across untrusted networks protects them in transit.
- `P-AC-7` The targeted security assessment covers deployment access, API authorization, resource exhaustion, secrets, database permissions, and dependencies. Confirmed critical and high findings are fixed or have an explicit, time-limited risk acceptance and mitigation.
- `P-AC-8` Staging validation demonstrates the controls and a rollout and rollback procedure that does not restore public access or bypass the existing contract-registration check.
- `P-AC-9` Each approved SIMS caller's grants are documented, and it can perform only those operations. Each grant applies across source scopes, including to binding sets without a submission and to tracked identities. Contract registration remains subject to `P-AC-3`.

## Planning Handoff

- If approved, use network restriction and caller authentication together. Assign SIMS operation grants per caller across all scopes, while retaining the additional registration token and scope-prefix check. Deploy client credential support before enforcing the new authentication requirement.
- Preserve identity batch semantics and approved reconciliation clients. Do not use an authentication bypass as a public migration fallback.
- Before planning network changes, verify host and container topology, proxy routes, and operator access. Before enforcing authentication or changing CORS, identify all supported clients, including any direct OpenRefine or browser use.
- Before planning request-limit work, agree on measured workload sizes, numerical limits, and how callers report oversized requests. Confirm the secret distribution and rotation procedure before authentication enforcement.
- Validate each increment in staging; assess new findings as they are discovered rather than waiting for the end of the work.

## Recommended Delivery Order

1. Contain confirmed public exposure and address any other confirmed critical risks.
2. Add caller authentication and authorization, coordinating client changes before enforcement.
3. Address request and batch limits and other confirmed medium risks.
4. Remove or restrict unnecessary CORS and complete remaining lower-severity improvements.

Reorder work when a newly verified finding has greater severity or a dependency requires it.

## Final Recommendation

Approve the baseline and prepare a separate phase plan. Start by verifying and restricting deployed network access, then add caller authentication without changing SIMS identity guarantees.
