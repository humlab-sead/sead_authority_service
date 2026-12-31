# Proposal Backlog

## Overview

This folder contains proposal and handoff material for changes that belong in `sead_authority_service`.

Approved identity-ownership decision; generic identity allocation and the approved-miss-to-artifact integration are implemented:

- SIMS owns tracked aggregate identities and is the sole minter of entity-scoped identity values. It uses generic allocation driven by validated configuration and guarantees uniqueness only within its own identity store. SEAD consumes SIMS-issued values under the trust contract; cutover and adoption of existing data are separate operational work.

## Documents

- [SEAD Authority Service Security Hardening](./SECURITY_HARDENING/SECURITY_HARDENING.md) — approved 2026-12-27; restrict access, authenticate callers, and address security findings in severity order
- [Tier 2: Context-Scoped Classification and Lookup Reconciliation](./done/CLASSIFIER_FUZZY_RECONCILIATION_TIER_2/CLASSIFIER_FUZZY_RECONCILIATION_TIER_2.md) — done; fixes limit-sensitive duplicate ambiguity and adds parent-context matching and configured lookup reconciliation
- [One Contract for Simple Classifiers — Enabling a Type](./done/SIMPLE_CLASSIFIER_CONTRACT/SIMPLE_CLASSIFIER_CONTRACT_HANDOFF.md) — handoff note; the ordered steps to enable one simple classifier, the error each misconfiguration produces, and the open rollout decisions
- [Verify Reconciliation Candidates and Match Readiness](./RECONCILIATION_IDENTITY_CONTRACT/RECONCILIATION_IDENTITY_CONTRACT.md) — implemented; add a read-only candidate check (URI validation and SEAD row existence), database-backed match readiness, and a state rule for approved IDs at SIMS binding for the Shape Shifter reconciliation MVP
- [Reject A Proposed Binding Set](./done/SIMS_REJECT_BINDING_SET/SIMS_REJECT_BINDING_SET.md) — done; a reject endpoint that releases a `proposed` binding set left by a failed submission and invalidates the identities only it minted; confirm no longer revives a rejected set, the conflict error names the blocking set, and a replay returns the set's current state
- [Offer Record Selection for `site`](./SITE_RECORD_SELECTION.md) — proposed feature; lets `site` declare how record selection reads it, adds substring search, and allows a per-type Browse limit so reviewers can search and browse sites
- [Translate Query Labels Before Reconciliation Matching](./RECONCILIATION_QUERY_TRANSLATION/RECONCILIATION_QUERY_TRANSLATION.md) — approved 2026-12-26, not implemented; an optional `source_language` property lets classifier types also search with LLM-written English terms, with an evaluation on `feature_type`
- [Adopt Existing `site` Rows into SIMS as `materialized`](./archive/SIMS_EXISTING_SITE_ADOPTION.md) — superseded and archived; replaced by the Shape Shifter backfill of all tracked entities
- [Adopt Provider-Supplied UUIDs As Tracked Identity UUIDs](./future/SIMS_ADOPT_PROVIDER_UUIDS.md) — deferred placeholder; SIMS uses a provider's UUID for a new identity of an entity type that accepts UUIDs
- [Store `sead_identity` In Its Own Database](./done/SIMS_SHARED_IDENTITY_DATABASE/SIMS_SHARED_IDENTITY_DATABASE.md) — done; one identity database shared by staging and production, never rebuilt with SEAD, reached through a second connection pool
- [SIMS_TARGET_ID_CONTRACT.md](./done/SIMS_TARGET_ID_CONTRACT/SIMS_TARGET_ID_CONTRACT.md) — done; Authority Service contract for the generic SIMS identity value response
- [Completed cross-system identity allocation phase plan](https://github.com/humlab-sead/sead_shape_shifter/blob/main/docs/proposals/done/CHANGE_REQUEST_INGESTER/done/SIMS_IDENTITY_ALLOCATION/SIMS_IDENTITY_ALLOCATION_PHASE_PLAN.md) — implementation and validation record for Phases 1–3
- [SIMS_TARGET_ID_CONTRACT_ISSUE.md](./done/SIMS_TARGET_ID_CONTRACT/SIMS_TARGET_ID_CONTRACT_ISSUE.md) — issue draft; filed as [#20](https://github.com/humlab-sead/sead_authority_service/issues/20) and closed, do not file again
- [SIMS_TARGET_ID_CONTRACT_PR.md](./done/SIMS_TARGET_ID_CONTRACT/SIMS_TARGET_ID_CONTRACT_PR.md) — PR draft; the change is released, do not use it

## Current Status

- identity ownership decision: approved 2026-10-01
- site allocation and `target_id` response path: prototype verified against a disposable database; not the generic target design
- downstream Shape Shifter support: already prepared for optional `target_id`
- generic configuration-driven allocation, SIMS-store uniqueness, and approved-miss-to-artifact integration: implemented and validated in Phases 1–3
- separate operational work: existing-data migration, production validation, deployment, and cutover