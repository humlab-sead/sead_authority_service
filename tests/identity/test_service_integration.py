"""Integration tests for the SIMS IdentityService against a live PostgreSQL database.

These tests exercise the full stack: service → repository → database.
They are skipped unless a real database is available (``--integration`` flag
or ``SIMS_INTEGRATION_DB`` environment variable set).

Run with:
    uv run pytest -m identity -m integration tests/identity/test_service_integration.py

The tests use the repository's identity policy, which confirms no binding set
automatically. A test that needs a confirmed binding confirms its set first.

Requirements:
    - PostgreSQL with sead_identity schema applied (schema/sql/identity/*.sql)
    - Database connection details in tests/config/config.yml or via env vars
    - SIMS well-known scopes seeded (schema/sql/identity/008_seed_scopes.sql)
    - Existing site, sample, and dataset IDs registered in SIMS before the first test run:
      scripts/verify_sims_identity_candidates.sh bootstrap all
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from main import app
from src.api.identity_router import get_identity_service
from src.configuration import get_connection, get_identity_connection
from src.identity.models import ChangeDetectionRequest, IdentitySignal, ResolutionOutcome, ResolutionRequest, Submission
from src.identity.policy import IdentityPolicy
from src.identity.repository import ResolveBatchRepository
from src.identity.service import BindingSetStateConflict, IdentityBatchConflict, IdentityBindingConflict, IdentityService
from src.identity.types import BindingMethod, BindingSetState, ChangeOutcome, IdentityType, TrackedIdentityState
from tests.conftest import API_HEADERS

# ---------------------------------------------------------------------------
# Skip guard
# ---------------------------------------------------------------------------

_SKIP_REASON = (
    "Integration test requires a live PostgreSQL database with the sead_identity schema. "
    "Set SIMS_INTEGRATION_DB=1 and configure tests/config/config.yml to enable."
)
_RUN_INTEGRATION = os.environ.get("SIMS_INTEGRATION_DB", "0") == "1"
pytestmark = [
    pytest.mark.integration,
    pytest.mark.usefixtures("api_caller"),
    # The session fixture opens the connection pool. A test in another event loop hangs when the pool has to grow.
    pytest.mark.asyncio(loop_scope="session"),
]


def skip_without_db(fn):
    """Decorator: skip the test unless SIMS_INTEGRATION_DB=1."""
    return pytest.mark.skipif(not _RUN_INTEGRATION, reason=_SKIP_REASON)(fn)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(name="service")
def _service() -> IdentityService:
    """Live IdentityService pointed at the session-configured disposable DB."""
    return IdentityService()


@pytest.fixture(name="scope_name")
def _scope_name() -> str:
    """Unique scope name per test run to avoid cross-test pollution."""
    return f"sead://test-integration/{uuid4().hex[:8]}"


@pytest.fixture(name="disposable_service")
def _disposable_service() -> IdentityService:
    """Live IdentityService pointed at the session-configured disposable DB."""
    return IdentityService()


def _service_without_taxa_allocation(directory: Path) -> IdentityService:
    """Returns a live IdentityService that uses the repository policy, but does not allocate `taxa` IDs.

    A new taxon then leaves a proposed binding set without needing a `taxa` ID
    allocator, which the disposable DB does not have. Writes the changed policy
    file to `directory`.
    """
    repository_policy = Path(__file__).resolve().parents[2] / "config" / "identity_policy.yml"
    policy = yaml.safe_load(repository_policy.read_text(encoding="utf-8"))
    policy["entities"]["taxa"]["operations"]["allocate_new"] = False
    policy_path = directory / "identity_policy.yml"
    policy_path.write_text(yaml.safe_dump(policy), encoding="utf-8")
    return IdentityService(policy=IdentityPolicy(policy_path=policy_path))


def _site_request(label: str) -> ResolutionRequest:
    return ResolutionRequest(
        entity_type="site",
        primary_signal=IdentitySignal(
            identity_type=IdentityType.BUSINESS_KEY,
            identity_value=label,
        ),
    )


def _sample_request(label: str) -> ResolutionRequest:
    return ResolutionRequest(
        entity_type="sample",
        primary_signal=IdentitySignal(
            identity_type=IdentityType.BUSINESS_KEY,
            identity_value=label,
        ),
    )


def _managed_entity_request(entity_type: str, label: str) -> ResolutionRequest:
    return ResolutionRequest(
        entity_type=entity_type,
        primary_signal=IdentitySignal(
            identity_type=IdentityType.BUSINESS_KEY,
            identity_value=label,
        ),
    )


async def _confirm(service: IdentityService, binding_set_uuid: UUID) -> None:
    """Confirms a binding set that is still proposed, as a reviewer would."""
    proposed = await service.get_binding_set(binding_set_uuid)
    assert proposed is not None
    assert proposed.lifecycle_state == BindingSetState.PROPOSED
    confirmed = await service.confirm_binding_set(binding_set_uuid)
    assert confirmed is not None
    assert confirmed.lifecycle_state == BindingSetState.CONFIRMED


async def _assert_concurrent_binds_create_one_identity(
    service: IdentityService,
    scope_uuid: UUID,
    request: ResolutionRequest,
    submissions: list[Submission],
    outcomes: list[ResolutionOutcome],
) -> None:
    """Binds one source identity from several submissions at once and checks that only one identity results.

    One bind succeeds. The others are refused, because the first set is still
    proposed. After confirmation, the source identity resolves to that identity.
    """
    results = await asyncio.gather(
        *(service.bind(submission.submission_uuid, [outcome], created_by="test") for submission, outcome in zip(submissions, outcomes)),
        return_exceptions=True,
    )
    bound = [(result, outcome) for result, outcome in zip(results, outcomes) if not isinstance(result, BaseException)]
    refused = [result for result in results if isinstance(result, BaseException)]
    assert len(bound) == 1
    assert len(refused) == len(submissions) - 1
    for error in refused:
        assert isinstance(error, IdentityBindingConflict), repr(error)
        assert "unresolved proposed binding" in str(error)

    binding_set, outcome = bound[0]
    assert outcome.aggregate_id is not None
    active_bindings = await service.binding_repo.list_active_bindings(outcome.source_identity_uuid)
    assert [(binding.tracked_identity_uuid, state) for binding, state in active_bindings] == [
        (outcome.tracked_identity_uuid, BindingSetState.PROPOSED)
    ]

    await _confirm(service, binding_set.binding_set_uuid)
    retry = await service.resolve_identity(scope_uuid, request, created_by="test")
    assert retry.outcome == "matched"
    assert retry.tracked_identity_uuid == outcome.tracked_identity_uuid
    assert retry.aggregate_id == outcome.aggregate_id


# ---------------------------------------------------------------------------
# Phase 2: Pilot — site + sample_group provider-owned entities
# ---------------------------------------------------------------------------


class TestResolveAndBindSite:
    """Phase 2 pilot: provider-owned `site` entities."""

    @skip_without_db
    async def test_resolve_new_site_returns_new_outcome(self, service, scope_name):
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        submission = await service.create_submission(scope.scope_uuid, f"batch-{uuid4().hex[:8]}", created_by="test")
        outcome = await service.resolve_identity(
            scope.scope_uuid,
            _site_request("Pilot Site Alpha"),
            submission_uuid=submission.submission_uuid,
            created_by="test",
        )
        assert outcome.outcome == "new"
        assert outcome.tracked_identity_uuid is None
        assert outcome.entity_type == "site"

    @skip_without_db
    async def test_bind_new_site_stays_proposed(self, service, scope_name):
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        submission = await service.create_submission(scope.scope_uuid, f"batch-{uuid4().hex[:8]}", created_by="test")
        outcome = await service.resolve_identity(
            scope.scope_uuid, _site_request("Pilot Site Beta"), submission_uuid=submission.submission_uuid
        )
        bsr = await service.bind(submission_uuid=submission.submission_uuid, outcomes=[outcome])

        assert bsr.lifecycle_state == BindingSetState.PROPOSED
        assert bsr.binding_count == 1

    @skip_without_db
    async def test_new_site_aggregate_id_comes_from_sims_allocator(self, disposable_service, scope_name):
        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'site'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            next_id_before = data[0]

        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submission = await disposable_service.create_submission(scope.scope_uuid, f"batch-{uuid4().hex[:8]}", created_by="test")
        request = _site_request(f"Allocated site {uuid4().hex}")
        outcome = await disposable_service.resolve_identity(
            scope.scope_uuid,
            request,
            submission_uuid=submission.submission_uuid,
            created_by="test",
        )
        binding_set = await disposable_service.bind(
            submission_uuid=submission.submission_uuid,
            outcomes=[outcome],
            created_by="test",
        )

        assert binding_set.lifecycle_state == BindingSetState.PROPOSED
        assert outcome.aggregate_id is not None
        assert outcome.aggregate_id == next_id_before
        assert outcome.tracked_identity_uuid is not None

        await _confirm(disposable_service, binding_set.binding_set_uuid)
        retry = await disposable_service.resolve_identity(
            scope.scope_uuid,
            request,
            submission_uuid=submission.submission_uuid,
            created_by="test",
        )
        assert retry.outcome == "matched"
        assert retry.aggregate_id == outcome.aggregate_id
        assert retry.tracked_identity_uuid == outcome.tracked_identity_uuid

        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'site'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            allocator_next_id = data[0]

        assert allocator_next_id == outcome.aggregate_id + 1

    @skip_without_db
    async def test_concurrent_same_source_reuses_one_site_identity(self, disposable_service, scope_name):
        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submissions = [
            await disposable_service.create_submission(scope.scope_uuid, f"concurrent-{uuid4().hex}", created_by="test") for _ in range(12)
        ]
        request = _site_request(f"Concurrent same site {uuid4().hex}")

        outcomes = await asyncio.gather(
            *(
                disposable_service.resolve_identity(
                    scope.scope_uuid,
                    request,
                    submission_uuid=submission.submission_uuid,
                    created_by="test",
                )
                for submission in submissions
            )
        )
        assert len({outcome.source_identity_uuid for outcome in outcomes}) == 1
        assert all(outcome.outcome == "new" for outcome in outcomes)

        await _assert_concurrent_binds_create_one_identity(disposable_service, scope.scope_uuid, request, submissions, outcomes)

    @skip_without_db
    async def test_concurrent_distinct_sources_receive_distinct_site_ids(self, disposable_service, scope_name):
        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submissions = [
            await disposable_service.create_submission(scope.scope_uuid, f"distinct-{uuid4().hex}", created_by="test") for _ in range(12)
        ]
        requests = [_site_request(f"Concurrent distinct site {uuid4().hex}") for _ in submissions]

        outcomes = await asyncio.gather(
            *(
                disposable_service.resolve_identity(
                    scope.scope_uuid,
                    request,
                    submission_uuid=submission.submission_uuid,
                    created_by="test",
                )
                for submission, request in zip(submissions, requests)
            )
        )
        binding_sets = await asyncio.gather(
            *(
                disposable_service.bind(submission.submission_uuid, [outcome], created_by="test")
                for submission, outcome in zip(submissions, outcomes)
            )
        )

        assert all(binding_set.lifecycle_state == BindingSetState.PROPOSED for binding_set in binding_sets)
        assert len({outcome.source_identity_uuid for outcome in outcomes}) == 12
        assert all(outcome.aggregate_id is not None for outcome in outcomes)
        assert len({outcome.aggregate_id for outcome in outcomes}) == 12

    @skip_without_db
    async def test_proposed_site_binding_blocks_resolution_and_allocation(self, disposable_service, scope_name):
        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submission = await disposable_service.create_submission(scope.scope_uuid, f"proposed-{uuid4().hex}", created_by="test")
        request = _site_request(f"Proposed site binding {uuid4().hex}")
        outcome = await disposable_service.resolve_identity(
            scope.scope_uuid, request, submission_uuid=submission.submission_uuid, created_by="test"
        )
        materialized_sites = [
            identity
            for identity in await disposable_service.tracked_identity_repo.list_all()
            if identity.entity_type == "site" and identity.lifecycle_state == TrackedIdentityState.MATERIALIZED
        ]
        assert materialized_sites
        proposed_set = await disposable_service.binding_set_repo.create(submission_uuid=submission.submission_uuid, created_by="test")
        await disposable_service.binding_repo.create(
            binding_set_uuid=proposed_set.binding_set_uuid,
            source_identity_uuid=outcome.source_identity_uuid,
            tracked_identity_uuid=materialized_sites[0].tracked_identity_uuid,
            method=BindingMethod.BUSINESS_KEY,
            created_by="test",
        )
        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'site'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            next_id_before = data[0]

        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding"):
            await disposable_service.resolve_identity(
                scope.scope_uuid, request, submission_uuid=submission.submission_uuid, created_by="test"
            )
        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding"):
            await disposable_service.bind(submission.submission_uuid, [outcome], created_by="test")

        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'site'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            next_id_after = data[0]
        assert next_id_after == next_id_before

    @skip_without_db
    async def test_resolve_is_idempotent(self, service, scope_name):
        """FR-12, FR-13: same entity value in same scope always produces same SourceIdentity."""
        scope = await service.get_or_create_scope(scope_name, created_by="test")

        sub1 = await service.create_submission(scope.scope_uuid, "batch-1", created_by="test")
        sub2 = await service.create_submission(scope.scope_uuid, "batch-2", created_by="test")

        req = _site_request("Idempotency Site")

        out1 = await service.resolve_identity(scope.scope_uuid, req, submission_uuid=sub1.submission_uuid)
        out2 = await service.resolve_identity(scope.scope_uuid, req, submission_uuid=sub2.submission_uuid)

        # Same Source Identity UUID each time
        assert out1.source_identity_uuid == out2.source_identity_uuid

    @skip_without_db
    async def test_second_resolve_returns_matched_after_confirmation(self, service, scope_name):
        """After its binding is confirmed, the same entity resolves to the same tracked identity."""
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        sub = await service.create_submission(scope.scope_uuid, "batch-1", created_by="test")

        req = _site_request("Return-matched Site")
        out1 = await service.resolve_identity(scope.scope_uuid, req, submission_uuid=sub.submission_uuid)
        bsr = await service.bind(submission_uuid=sub.submission_uuid, outcomes=[out1])
        await _confirm(service, bsr.binding_set_uuid)

        # Second submission — same entity
        sub2 = await service.create_submission(scope.scope_uuid, "batch-2", created_by="test")
        out2 = await service.resolve_identity(scope.scope_uuid, req, submission_uuid=sub2.submission_uuid)

        assert out2.outcome == "matched"
        assert out2.tracked_identity_uuid is not None
        assert out2.tracked_identity_uuid == out1.tracked_identity_uuid

    @skip_without_db
    async def test_resolve_and_bind_convenience(self, service, scope_name):
        """resolve_and_bind shorthand produces correct BindingSetResponse."""
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        sub = await service.create_submission(scope.scope_uuid, "batch-1", created_by="test")

        bsr = await service.resolve_and_bind(
            scope_uuid=scope.scope_uuid,
            requests=[_site_request("Convenience Site")],
            submission_uuid=sub.submission_uuid,
        )
        assert bsr.lifecycle_state == BindingSetState.PROPOSED
        assert bsr.binding_count == 1

    @skip_without_db
    async def test_batch_resolve_multiple_sites(self, service, scope_name):
        """A single Binding Set can include multiple entities."""
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        sub = await service.create_submission(scope.scope_uuid, "batch-multi", created_by="test")

        sites = ["Site Gamma", "Site Delta", "Site Epsilon"]
        outcomes = []
        for name in sites:
            out = await service.resolve_identity(scope.scope_uuid, _site_request(name), submission_uuid=sub.submission_uuid)
            outcomes.append(out)

        bsr = await service.bind(submission_uuid=sub.submission_uuid, outcomes=outcomes)
        assert bsr.binding_count == 3
        assert bsr.lifecycle_state == BindingSetState.PROPOSED


class TestResolveAndBindSample:
    """Disposable sample allocation tests."""

    @pytest.mark.parametrize(
        "entity_type",
        [
            "dataset",
        ],
    )
    @skip_without_db
    async def test_new_model_aggregate_id_comes_from_sims_allocator(self, disposable_service, scope_name, entity_type):
        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute(
                "SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = %s",
                (entity_type,),
            )
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            next_id_before = data[0]

        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submission = await disposable_service.create_submission(scope.scope_uuid, f"batch-{entity_type}-{uuid4().hex}", created_by="test")
        request = _managed_entity_request(entity_type, f"Allocated {entity_type} {uuid4().hex}")
        outcome = await disposable_service.resolve_identity(
            scope.scope_uuid, request, submission_uuid=submission.submission_uuid, created_by="test"
        )
        binding_set = await disposable_service.bind(submission_uuid=submission.submission_uuid, outcomes=[outcome], created_by="test")
        await _confirm(disposable_service, binding_set.binding_set_uuid)
        retry = await disposable_service.resolve_identity(
            scope.scope_uuid, request, submission_uuid=submission.submission_uuid, created_by="test"
        )

        assert binding_set.lifecycle_state == BindingSetState.PROPOSED
        assert outcome.aggregate_id is not None
        assert outcome.aggregate_id == next_id_before
        assert outcome.tracked_identity_uuid is not None
        assert retry.outcome == "matched"
        assert retry.aggregate_id == outcome.aggregate_id
        assert retry.tracked_identity_uuid == outcome.tracked_identity_uuid

        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute(
                "SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = %s",
                (entity_type,),
            )
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            allocator_next_id = data[0]

        assert allocator_next_id == outcome.aggregate_id + 1

    @skip_without_db
    async def test_new_sample_aggregate_id_comes_from_sims_allocator(self, disposable_service, scope_name):
        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'sample'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            next_id_before = data[0]

        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submission = await disposable_service.create_submission(scope.scope_uuid, f"batch-sample-{uuid4().hex[:8]}", created_by="test")
        request = _sample_request(f"Allocated sample {uuid4().hex}")
        outcome = await disposable_service.resolve_identity(
            scope.scope_uuid,
            request,
            submission_uuid=submission.submission_uuid,
            created_by="test",
        )
        binding_set = await disposable_service.bind(
            submission_uuid=submission.submission_uuid,
            outcomes=[outcome],
            created_by="test",
        )
        assert binding_set.lifecycle_state == BindingSetState.PROPOSED
        assert outcome.aggregate_id is not None
        assert outcome.aggregate_id == next_id_before
        assert outcome.tracked_identity_uuid is not None

        await _confirm(disposable_service, binding_set.binding_set_uuid)
        retry = await disposable_service.resolve_identity(
            scope.scope_uuid,
            request,
            submission_uuid=submission.submission_uuid,
            created_by="test",
        )
        assert retry.outcome == "matched"
        assert retry.aggregate_id == outcome.aggregate_id
        assert retry.tracked_identity_uuid == outcome.tracked_identity_uuid

        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'sample'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            allocator_next_id = data[0]

        assert allocator_next_id == outcome.aggregate_id + 1

    @skip_without_db
    async def test_concurrent_distinct_samples_receive_distinct_ids(self, disposable_service, scope_name):
        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submissions = [
            await disposable_service.create_submission(scope.scope_uuid, f"samples-{uuid4().hex}", created_by="test") for _ in range(12)
        ]
        requests = [_sample_request(f"Concurrent sample {uuid4().hex}") for _ in submissions]

        outcomes = await asyncio.gather(
            *(
                disposable_service.resolve_identity(
                    scope.scope_uuid,
                    request,
                    submission_uuid=submission.submission_uuid,
                    created_by="test",
                )
                for submission, request in zip(submissions, requests)
            )
        )
        binding_sets = await asyncio.gather(
            *(
                disposable_service.bind(submission.submission_uuid, [outcome], created_by="test")
                for submission, outcome in zip(submissions, outcomes)
            )
        )

        assert all(binding_set.lifecycle_state == BindingSetState.PROPOSED for binding_set in binding_sets)
        assert all(outcome.aggregate_id is not None for outcome in outcomes)
        assert len({outcome.aggregate_id for outcome in outcomes}) == 12

    @skip_without_db
    async def test_concurrent_same_source_reuses_one_sample_identity(self, disposable_service, scope_name):
        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submissions = [
            await disposable_service.create_submission(scope.scope_uuid, f"same-sample-{uuid4().hex}", created_by="test") for _ in range(12)
        ]
        request = _sample_request(f"Concurrent same sample {uuid4().hex}")

        outcomes = await asyncio.gather(
            *(
                disposable_service.resolve_identity(
                    scope.scope_uuid,
                    request,
                    submission_uuid=submission.submission_uuid,
                    created_by="test",
                )
                for submission in submissions
            )
        )
        assert len({outcome.source_identity_uuid for outcome in outcomes}) == 1
        assert all(outcome.outcome == "new" for outcome in outcomes)

        await _assert_concurrent_binds_create_one_identity(disposable_service, scope.scope_uuid, request, submissions, outcomes)

    @skip_without_db
    async def test_changed_sample_payload_reuses_existing_identity(self, disposable_service, scope_name):
        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submission = await disposable_service.create_submission(scope.scope_uuid, f"changed-sample-{uuid4().hex}", created_by="test")
        stable_key = f"Changed sample {uuid4().hex}"
        first_request = _sample_request(stable_key)
        first_outcome = await disposable_service.resolve_identity(
            scope.scope_uuid, first_request, submission_uuid=submission.submission_uuid, created_by="test"
        )
        binding_set = await disposable_service.bind(submission_uuid=submission.submission_uuid, outcomes=[first_outcome], created_by="test")
        await _confirm(disposable_service, binding_set.binding_set_uuid)

        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'sample'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            next_id_before_retry = data[0]

        changed_request = ResolutionRequest(
            entity_type="sample",
            primary_signal=first_request.primary_signal,
            additional_signals=[
                IdentitySignal(
                    identity_type=IdentityType.PROVIDER_KEY,
                    identity_value=f"updated-payload-{uuid4().hex}",
                )
            ],
        )
        retry = await disposable_service.resolve_identity(
            scope.scope_uuid, changed_request, submission_uuid=submission.submission_uuid, created_by="test"
        )

        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'sample'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            next_id_after_retry = data[0]

        assert retry.outcome == "matched"
        assert retry.tracked_identity_uuid == first_outcome.tracked_identity_uuid
        assert retry.aggregate_id == first_outcome.aggregate_id
        assert next_id_after_retry == next_id_before_retry

    @skip_without_db
    async def test_proposed_sample_binding_blocks_resolution_and_allocation(self, disposable_service, scope_name):
        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        submission = await disposable_service.create_submission(scope.scope_uuid, f"proposed-sample-{uuid4().hex}", created_by="test")
        request = _sample_request(f"Proposed sample {uuid4().hex}")
        outcome = await disposable_service.resolve_identity(
            scope.scope_uuid, request, submission_uuid=submission.submission_uuid, created_by="test"
        )
        materialized_samples = [
            identity
            for identity in await disposable_service.tracked_identity_repo.list_all()
            if identity.entity_type == "sample" and identity.lifecycle_state == TrackedIdentityState.MATERIALIZED
        ]
        assert materialized_samples

        proposed_set = await disposable_service.binding_set_repo.create(submission_uuid=submission.submission_uuid, created_by="test")
        await disposable_service.binding_repo.create(
            binding_set_uuid=proposed_set.binding_set_uuid,
            source_identity_uuid=outcome.source_identity_uuid,
            tracked_identity_uuid=materialized_samples[0].tracked_identity_uuid,
            method=BindingMethod.BUSINESS_KEY,
            created_by="test",
        )
        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'sample'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            next_id_before = data[0]

        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding"):
            await disposable_service.resolve_identity(
                scope.scope_uuid, request, submission_uuid=submission.submission_uuid, created_by="test"
            )
        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding"):
            await disposable_service.bind(submission.submission_uuid, [outcome], created_by="test")

        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute("SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = 'sample'")
            data = await cursor.fetchone()
            assert data is not None, "Failed to fetch next_internal_id from allocator"
            next_id_after = data[0]
        assert next_id_after == next_id_before


class TestApprovedExistingAggregateId:
    """Approved SIMS aggregate IDs bind source identities to existing tracked identities."""

    @skip_without_db
    async def test_approved_aggregate_id_reuses_existing_identity_and_rejects_conflicts(self, service, scope_name):
        identities = await service.tracked_identity_repo.list_all()
        sites = [
            identity
            for identity in identities
            if identity.entity_type == "site"
            and identity.aggregate_id is not None
            and identity.lifecycle_state == TrackedIdentityState.MATERIALIZED
        ]
        if len(sites) < 2:
            pytest.skip("Integration database needs at least two existing SIMS site identities")

        target_identity, conflicting_identity = sites[:2]
        site_identity_count = len([identity for identity in identities if identity.entity_type == "site"])
        source_key = f"approved-site-{uuid4().hex}"
        request = {
            "entity_type": "site",
            "primary_signal": {"identity_type": "business_key", "identity_value": source_key},
            "approved_aggregate_id": target_identity.aggregate_id,
        }
        previous_service_override = app.dependency_overrides.get(get_identity_service)
        app.dependency_overrides[get_identity_service] = lambda: service
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=API_HEADERS) as client:
                first_response = await client.post(
                    "/identity/resolve",
                    json={
                        "scope_name": scope_name,
                        "run_id": f"run-approved-1-{uuid4().hex}",
                        "submission_name": f"approved-1-{uuid4().hex}",
                        "requests": [request],
                    },
                )
                assert first_response.status_code == 200
                first_data = first_response.json()
                first_outcome = first_data["outcomes"][0]
                await _confirm(service, UUID(first_data["binding_set"]["binding_set_uuid"]))

                second_response = await client.post(
                    "/identity/resolve",
                    json={
                        "scope_name": scope_name,
                        "run_id": f"run-approved-2-{uuid4().hex}",
                        "submission_name": f"approved-2-{uuid4().hex}",
                        "requests": [request],
                    },
                )
                assert second_response.status_code == 200
                second_data = second_response.json()
                second_outcome = second_data["outcomes"][0]
                await _confirm(service, UUID(second_data["binding_set"]["binding_set_uuid"]))

                conflicting_request = {
                    **request,
                    "approved_aggregate_id": conflicting_identity.aggregate_id,
                }
                conflict_response = await client.post(
                    "/identity/resolve",
                    json={
                        "scope_name": scope_name,
                        "run_id": f"run-approved-conflict-{uuid4().hex}",
                        "submission_name": f"approved-conflict-{uuid4().hex}",
                        "requests": [conflicting_request],
                    },
                )
        finally:
            if previous_service_override is None:
                app.dependency_overrides.pop(get_identity_service, None)
            else:
                app.dependency_overrides[get_identity_service] = previous_service_override

        assert first_outcome["outcome"] == "matched"
        assert first_outcome["tracked_identity_uuid"] == str(target_identity.tracked_identity_uuid)
        assert first_outcome["target_id"] == target_identity.aggregate_id
        assert second_outcome["source_identity_uuid"] == first_outcome["source_identity_uuid"]
        assert second_outcome["tracked_identity_uuid"] == first_outcome["tracked_identity_uuid"]
        assert second_outcome["target_id"] == first_outcome["target_id"]
        assert first_data["binding_set"]["binding_count"] == second_data["binding_set"]["binding_count"] == 1
        assert first_data["binding_set"]["lifecycle_state"] == "proposed"
        assert second_data["binding_set"]["lifecycle_state"] == "proposed"
        assert conflict_response.status_code == 409
        assert "already bound to a different site identity" in conflict_response.text

        confirmed_binding = await service.binding_repo.find_confirmed_binding(UUID(first_outcome["source_identity_uuid"]))
        assert confirmed_binding is not None
        assert confirmed_binding[0].tracked_identity_uuid == target_identity.tracked_identity_uuid

        final_identities = await service.tracked_identity_repo.list_all()
        assert len([identity for identity in final_identities if identity.entity_type == "site"]) == site_identity_count


async def _ensure_sample_group_allocator() -> None:
    """Adds the `sample_group` ID allocator if the disposable database has none.

    The helper script's `bootstrap` creates no such allocator. The first ID is above every sample group ID in SEAD and SIMS.
    """
    async with get_connection() as connection, connection.cursor() as cursor:
        await cursor.execute("SELECT coalesce(max(sample_group_id), 0) FROM public.tbl_sample_groups")
        row = await cursor.fetchone()
        assert row is not None
        highest_sead_id = row[0]

    async with get_identity_connection() as connection, connection.cursor() as cursor:
        await cursor.execute(
            """
            INSERT INTO sead_identity.internal_id_allocators (entity_type, next_internal_id, initialized_at, initialized_by)
            SELECT 'sample_group', greatest(%s, coalesce(max(aggregate_id), 0)) + 1, now(), 'sims-integration-test'
            FROM sead_identity.tracked_identities
            WHERE entity_type = 'sample_group'
            ON CONFLICT (entity_type) DO NOTHING
            """,
            (highest_sead_id,),
        )


class TestResolveAndBindSampleGroup:
    """Phase 2 pilot: provider-owned `sample_group` entities."""

    @skip_without_db
    async def test_bind_sample_group_stays_proposed(self, service, scope_name):
        await _ensure_sample_group_allocator()
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        sub = await service.create_submission(scope.scope_uuid, "batch-sg", created_by="test")

        req = ResolutionRequest(
            entity_type="sample_group",
            primary_signal=IdentitySignal(
                identity_type=IdentityType.BUSINESS_KEY,
                identity_value="SG-PILOT-001",
            ),
        )
        out = await service.resolve_identity(scope.scope_uuid, req, submission_uuid=sub.submission_uuid)
        bsr = await service.bind(submission_uuid=sub.submission_uuid, outcomes=[out])

        assert bsr.lifecycle_state == BindingSetState.PROPOSED
        assert out.outcome == "new"


class TestConfirmAndChangeRequest:
    """Test the confirm + associate_change_request lifecycle transitions."""

    @pytest.fixture(name="service")
    def _service(self, tmp_path: Path) -> IdentityService:
        return _service_without_taxa_allocation(tmp_path)

    @skip_without_db
    async def test_confirm_proposed_set_transitions_lifecycle(self, service, scope_name):
        """A manually-reviewed set (shared_metadata) stays proposed until confirmed."""
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        sub = await service.create_submission(scope.scope_uuid, "batch-taxa", created_by="test")

        req = ResolutionRequest(
            entity_type="taxa",  # shared_metadata → proposed, not auto-confirmed
            primary_signal=IdentitySignal(
                identity_type=IdentityType.BUSINESS_KEY,
                identity_value="Pinus sylvestris",
            ),
        )
        out = await service.resolve_identity(scope.scope_uuid, req, submission_uuid=sub.submission_uuid)
        # This class's policy has allocate_new=False for taxa — outcome is "new" but bind won't mint a TrackedIdentity.
        # The BindingSet is still proposed (taxa = shared_metadata, auto_confirm=False).
        bsr = await service.bind(submission_uuid=sub.submission_uuid, outcomes=[out])
        assert bsr.lifecycle_state == BindingSetState.PROPOSED

        # Manually confirm
        confirmed = await service.confirm_binding_set(bsr.binding_set_uuid)
        assert confirmed is not None
        assert confirmed.lifecycle_state == BindingSetState.CONFIRMED

    @skip_without_db
    async def test_associate_change_request_on_confirmed_set(self, service, scope_name):
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        sub = await service.create_submission(scope.scope_uuid, "batch-cr", created_by="test")

        out = await service.resolve_identity(scope.scope_uuid, _site_request("CR Site"), submission_uuid=sub.submission_uuid)
        bsr = await service.bind(submission_uuid=sub.submission_uuid, outcomes=[out])
        assert await service.associate_change_request(bsr.binding_set_uuid, "cr/2026-01-import-sites") is None

        await _confirm(service, bsr.binding_set_uuid)
        updated = await service.associate_change_request(bsr.binding_set_uuid, "cr/2026-01-import-sites")
        assert updated is not None
        assert updated.change_request_name == "cr/2026-01-import-sites"


class TestDetectChange:
    """Content-hash change detection (FR-24)."""

    @skip_without_db
    async def test_first_submission_returns_insert(self, service, scope_name):
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        sub = await service.create_submission(scope.scope_uuid, "batch-hash", created_by="test")

        out = await service.resolve_identity(scope.scope_uuid, _site_request("Hash Site"), submission_uuid=sub.submission_uuid)
        bsr = await service.bind(submission_uuid=sub.submission_uuid, outcomes=[out])

        # Get the TrackedIdentity UUID from the binding
        result_bsr = await service.get_binding_set(bsr.binding_set_uuid)
        assert result_bsr is not None

        # We need the actual TrackedIdentity UUID — fetch via repo
        bindings = await service.binding_repo.list_by_set(bsr.binding_set_uuid)
        assert len(bindings) == 1
        tracked_uuid = bindings[0].tracked_identity_uuid

        cdr = ChangeDetectionRequest(tracked_identity_uuid=tracked_uuid, content_hash="sha256:abc123")
        result = await service.detect_change(cdr)

        assert result.outcome == ChangeOutcome.INSERT
        assert result.previous_hash is None

    @skip_without_db
    async def test_same_hash_returns_skip(self, service, scope_name):
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        sub = await service.create_submission(scope.scope_uuid, "batch-hash2", created_by="test")

        out = await service.resolve_identity(scope.scope_uuid, _site_request("Skip Site"), submission_uuid=sub.submission_uuid)
        bsr = await service.bind(submission_uuid=sub.submission_uuid, outcomes=[out])
        bindings = await service.binding_repo.list_by_set(bsr.binding_set_uuid)
        tracked_uuid = bindings[0].tracked_identity_uuid

        cdr = ChangeDetectionRequest(tracked_identity_uuid=tracked_uuid, content_hash="sha256:abc123")

        # First call → insert (sets the hash)
        r1 = await service.detect_change(cdr)
        assert r1.outcome == ChangeOutcome.INSERT

        # Second call with same hash → skip
        r2 = await service.detect_change(cdr)
        assert r2.outcome == ChangeOutcome.SKIP
        assert r2.previous_hash == "sha256:abc123"

    @skip_without_db
    async def test_changed_hash_returns_update(self, service, scope_name):
        scope = await service.get_or_create_scope(scope_name, created_by="test")
        sub = await service.create_submission(scope.scope_uuid, "batch-hash3", created_by="test")

        out = await service.resolve_identity(scope.scope_uuid, _site_request("Update Site"), submission_uuid=sub.submission_uuid)
        bsr = await service.bind(submission_uuid=sub.submission_uuid, outcomes=[out])
        bindings = await service.binding_repo.list_by_set(bsr.binding_set_uuid)
        tracked_uuid = bindings[0].tracked_identity_uuid

        # First submission
        r1 = await service.detect_change(ChangeDetectionRequest(tracked_identity_uuid=tracked_uuid, content_hash="sha256:v1"))
        assert r1.outcome == ChangeOutcome.INSERT

        # Modified content
        r2 = await service.detect_change(ChangeDetectionRequest(tracked_identity_uuid=tracked_uuid, content_hash="sha256:v2"))
        assert r2.outcome == ChangeOutcome.UPDATE
        assert r2.previous_hash == "sha256:v1"

    @skip_without_db
    async def test_detect_change_unknown_tracked_uuid_raises(self, service):

        cdr = ChangeDetectionRequest(tracked_identity_uuid=uuid4(), content_hash="sha256:x")
        with pytest.raises(LookupError):
            await service.detect_change(cdr)


class TestGetBindingSetLookup:
    """Integration tests for lookup helpers used by the API layer."""

    @skip_without_db
    async def test_get_binding_set_returns_none_for_unknown(self, service):
        result = await service.get_binding_set(uuid4())
        assert result is None

    @skip_without_db
    async def test_list_scopes_includes_well_known(self, service):
        scopes = await service.list_scopes()
        names = {s.scope_name for s in scopes}
        # Well-known scopes seeded by 008_seed_scopes.sql
        assert "sead://reconciliation" in names
        assert "sead://migration" in names
        assert "sead://admin" in names


class TestResolveBatchIdempotency:
    """Whole-batch atomicity and replay against the helper-owned disposable DB."""

    def _batch_request(
        self,
        entity_type: str,
        label: str,
        *,
        shares_identity_with: int | None = None,
    ) -> ResolutionRequest:
        return ResolutionRequest(
            entity_type=entity_type,
            shares_identity_with=shares_identity_with,
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value=label),
        )

    async def _allocator_next(self, entity_type: str) -> int:
        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute(
                "SELECT next_internal_id FROM sead_identity.internal_id_allocators WHERE entity_type = %s",
                (entity_type,),
            )
            row = await cursor.fetchone()
            assert row is not None, "Failed to fetch next_internal_id from allocator"
            return row[0]

    @skip_without_db
    async def test_same_key_same_payload_replays_stored_result(self, disposable_service, scope_name):
        run_id = f"run-{uuid4().hex}"
        request = self._batch_request("site", f"Replay site {uuid4().hex}")

        first = await disposable_service.resolve_batch(scope_name, "batch-replay", run_id, [request], created_by="test")
        second = await disposable_service.resolve_batch(scope_name, "batch-replay", run_id, [request], created_by="test")

        assert first.submission_uuid == second.submission_uuid
        assert first.scope_uuid == second.scope_uuid
        assert first.binding_set.binding_set_uuid == second.binding_set.binding_set_uuid
        assert first.outcomes[0].aggregate_id == second.outcomes[0].aggregate_id
        assert first.outcomes[0].tracked_identity_uuid == second.outcomes[0].tracked_identity_uuid

    @skip_without_db
    async def test_reused_run_with_changed_payload_conflicts(self, disposable_service, scope_name):
        run_id = f"run-{uuid4().hex}"
        first_request = self._batch_request("site", f"Changed payload A {uuid4().hex}")

        await disposable_service.resolve_batch(scope_name, "batch-changed", run_id, [first_request], created_by="test")

        second_request = self._batch_request("site", f"Changed payload B {uuid4().hex}")
        with pytest.raises(IdentityBatchConflict, match="different payload"):
            await disposable_service.resolve_batch(scope_name, "batch-changed", run_id, [second_request], created_by="test")

    @skip_without_db
    async def test_concurrent_same_run_requests_serialize(self, disposable_service, scope_name):
        run_id = f"run-{uuid4().hex}"
        request = self._batch_request("site", f"Concurrent run site {uuid4().hex}")

        results = await asyncio.gather(
            *(disposable_service.resolve_batch(scope_name, "batch-concurrent", run_id, [request], created_by="test") for _ in range(5))
        )

        assert len({result.submission_uuid for result in results}) == 1
        assert len({result.outcomes[0].aggregate_id for result in results}) == 1
        assert len({result.outcomes[0].tracked_identity_uuid for result in results}) == 1

    @skip_without_db
    async def test_outcomes_preserve_request_order(self, disposable_service, scope_name):
        site_request_a = self._batch_request("site", f"Order site A {uuid4().hex}")
        sample_request = self._batch_request("sample", f"Order sample {uuid4().hex}")
        site_request_b = self._batch_request("site", f"Order site B {uuid4().hex}")
        requests = [site_request_a, sample_request, site_request_b]

        result = await disposable_service.resolve_batch(scope_name, "batch-order", f"run-{uuid4().hex}", requests, created_by="test")

        assert [outcome.entity_type for outcome in result.outcomes] == ["site", "sample", "site"]

    @skip_without_db
    async def test_distinct_run_proposed_binding_conflicts(self, disposable_service, scope_name):
        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        request = self._batch_request("site", f"Proposed batch site {uuid4().hex}")
        outcome = await disposable_service.resolve_identity(scope.scope_uuid, request, created_by="test")

        materialized_sites = [
            identity
            for identity in await disposable_service.tracked_identity_repo.list_all()
            if identity.entity_type == "site" and identity.lifecycle_state == TrackedIdentityState.MATERIALIZED
        ]
        assert materialized_sites
        proposed_set = await disposable_service.binding_set_repo.create(submission_uuid=None, created_by="test")
        await disposable_service.binding_repo.create(
            binding_set_uuid=proposed_set.binding_set_uuid,
            source_identity_uuid=outcome.source_identity_uuid,
            tracked_identity_uuid=materialized_sites[0].tracked_identity_uuid,
            method=BindingMethod.BUSINESS_KEY,
            created_by="test",
        )

        next_before = await self._allocator_next("site")

        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding"):
            await disposable_service.resolve_batch(scope_name, "batch-proposed", f"run-{uuid4().hex}", [request], created_by="test")

        assert await self._allocator_next("site") == next_before

    @skip_without_db
    async def test_failed_batch_rolls_back_without_advancing_allocator(self, disposable_service, scope_name):
        run_id = f"run-{uuid4().hex}"
        next_before = await self._allocator_next("site")

        valid_request = self._batch_request("site", f"Rollback valid site {uuid4().hex}")
        bad_request = ResolutionRequest(
            entity_type="site",
            approved_aggregate_id=999999999,
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value=f"Rollback bad {uuid4().hex}"),
        )

        with pytest.raises(IdentityBindingConflict):
            await disposable_service.resolve_batch(scope_name, "batch-rollback", run_id, [valid_request, bad_request], created_by="test")

        assert await self._allocator_next("site") == next_before
        assert await ResolveBatchRepository().find(scope_name, run_id) is None

    @skip_without_db
    async def test_shared_identity_group_mints_one_identity(self, disposable_service, scope_name):
        requests = [
            self._batch_request("site", f"Shared parent {uuid4().hex}"),
            self._batch_request("site", f"Shared child {uuid4().hex}", shares_identity_with=0),
        ]
        next_before = await self._allocator_next("site")

        result = await disposable_service.resolve_batch(
            scope_name,
            "shared identity group",
            f"run-{uuid4().hex}",
            requests,
            created_by="test",
        )

        assert result.binding_set.binding_count == 2
        assert len({outcome.tracked_identity_uuid for outcome in result.outcomes}) == 1
        assert len({outcome.aggregate_id for outcome in result.outcomes}) == 1
        assert await self._allocator_next("site") == next_before + 1

    @skip_without_db
    async def test_shared_identity_group_reuses_existing_identity(self, disposable_service, scope_name):
        parent = self._batch_request("site", f"Existing group parent {uuid4().hex}")
        existing = await disposable_service.resolve_batch(
            scope_name,
            "existing group parent",
            f"run-{uuid4().hex}",
            [parent],
            created_by="test",
        )
        await _confirm(disposable_service, existing.binding_set.binding_set_uuid)
        requests = [
            parent,
            self._batch_request("site", f"New group child {uuid4().hex}", shares_identity_with=0),
        ]
        next_before = await self._allocator_next("site")

        result = await disposable_service.resolve_batch(
            scope_name,
            "existing identity group",
            f"run-{uuid4().hex}",
            requests,
            created_by="test",
        )

        assert {outcome.tracked_identity_uuid for outcome in result.outcomes} == {existing.outcomes[0].tracked_identity_uuid}
        assert {outcome.aggregate_id for outcome in result.outcomes} == {existing.outcomes[0].aggregate_id}
        assert await self._allocator_next("site") == next_before

    @skip_without_db
    async def test_shared_identity_group_with_different_identities_rolls_back(self, disposable_service, scope_name):
        parent_key = f"Bound group parent {uuid4().hex}"
        child_key = f"Bound group child {uuid4().hex}"
        parent = self._batch_request("site", parent_key)
        child = self._batch_request("site", child_key)
        for request in (parent, child):
            bound = await disposable_service.resolve_batch(
                scope_name, "bind group member", f"run-{uuid4().hex}", [request], created_by="test"
            )
            await _confirm(disposable_service, bound.binding_set.binding_set_uuid)
        next_before = await self._allocator_next("site")
        run_id = f"run-{uuid4().hex}"

        with pytest.raises(IdentityBindingConflict) as error:
            await disposable_service.resolve_batch(
                scope_name,
                "conflicting identity group",
                run_id,
                [parent, self._batch_request("site", child_key, shares_identity_with=0)],
                created_by="test",
            )

        assert parent_key in str(error.value)
        assert child_key in str(error.value)
        assert "conflicting existing identities" in str(error.value)
        assert await self._allocator_next("site") == next_before
        assert await ResolveBatchRepository().find(scope_name, run_id) is None

    @skip_without_db
    async def test_requests_sharing_one_key_get_one_identity_and_binding(self, disposable_service, scope_name):
        shared_key = IdentitySignal(identity_type=IdentityType.UUID, identity_value=str(uuid4()))
        requests = [
            self._batch_request("site", f"Shared key {label} {uuid4().hex}").model_copy(update={"additional_signals": [shared_key]})
            for label in ("first", "second")
        ]
        next_before = await self._allocator_next("site")

        result = await disposable_service.resolve_batch(scope_name, "shared key", f"run-{uuid4().hex}", requests, created_by="test")

        assert result.binding_set.binding_count == 1
        assert len({outcome.source_identity_uuid for outcome in result.outcomes}) == 1
        assert len({outcome.tracked_identity_uuid for outcome in result.outcomes}) == 1
        assert await self._allocator_next("site") == next_before + 1

    @skip_without_db
    async def test_shared_identity_group_replays_same_run(self, disposable_service, scope_name):
        requests = [
            self._batch_request("site", f"Replay group parent {uuid4().hex}"),
            self._batch_request("site", f"Replay group child {uuid4().hex}", shares_identity_with=0),
        ]
        run_id = f"run-{uuid4().hex}"
        next_before = await self._allocator_next("site")

        first = await disposable_service.resolve_batch(
            scope_name,
            "replay shared identity group",
            run_id,
            requests,
            created_by="test",
        )
        next_after_first = await self._allocator_next("site")
        second = await disposable_service.resolve_batch(
            scope_name,
            "replay shared identity group",
            run_id,
            requests,
            created_by="test",
        )

        assert next_after_first == next_before + 1
        assert await self._allocator_next("site") == next_after_first
        assert first.binding_set.binding_set_uuid == second.binding_set.binding_set_uuid
        assert [outcome.tracked_identity_uuid for outcome in first.outcomes] == [
            outcome.tracked_identity_uuid for outcome in second.outcomes
        ]


class TestRejectBindingSet:
    """Reject a proposed binding set against the helper-owned disposable DB."""

    @pytest.fixture(name="disposable_service")
    def _service(self, tmp_path: Path) -> IdentityService:
        return _service_without_taxa_allocation(tmp_path)

    def _batch_request(self, entity_type: str, label: str) -> ResolutionRequest:
        return ResolutionRequest(
            entity_type=entity_type,
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value=label),
        )

    def _proposed_batch(self) -> list[ResolutionRequest]:
        """Return one new site and one new taxa request.

        The taxon gets no ID here, so the batch leaves a proposed binding set that holds
        one minted site identity.
        """
        return [
            self._batch_request("site", f"Reject site {uuid4().hex}"),
            self._batch_request("taxa", f"Reject taxon {uuid4().hex}"),
        ]

    async def _materialized_site_uuid(self) -> UUID:
        async with get_identity_connection() as connection, connection.cursor() as cursor:
            await cursor.execute(
                "SELECT tracked_identity_uuid FROM sead_identity.tracked_identities "
                "WHERE entity_type = 'site' AND lifecycle_state = 'materialized' LIMIT 1"
            )
            row = await cursor.fetchone()
        if row is None:
            pytest.skip("Integration database needs at least one materialized SIMS site identity")
        return row[0]

    async def _state(self, service: IdentityService, tracked_identity_uuid: UUID) -> TrackedIdentityState:
        tracked = await service.tracked_identity_repo.get(tracked_identity_uuid)
        assert tracked is not None
        return tracked.lifecycle_state

    @skip_without_db
    async def test_reject_invalidates_minted_identities_only(self, disposable_service, scope_name):
        # Site C: bound in a confirmed set by an earlier batch, still allocated.
        batch_c = await disposable_service.resolve_batch(
            scope_name, "reject-c", f"run-{uuid4().hex}", [self._batch_request("site", f"Reject C {uuid4().hex}")], created_by="test"
        )
        await _confirm(disposable_service, batch_c.binding_set.binding_set_uuid)
        tracked_c = batch_c.outcomes[0].tracked_identity_uuid
        assert tracked_c is not None
        assert await self._state(disposable_service, tracked_c) == TrackedIdentityState.ALLOCATED

        scope = await disposable_service.get_or_create_scope(scope_name, created_by="test")
        outcome_a = await disposable_service.resolve_identity(scope.scope_uuid, _site_request(f"Reject A {uuid4().hex}"), created_by="test")
        outcome_b = await disposable_service.resolve_identity(scope.scope_uuid, _site_request(f"Reject B {uuid4().hex}"), created_by="test")
        outcome_d = await disposable_service.resolve_identity(scope.scope_uuid, _site_request(f"Reject D {uuid4().hex}"), created_by="test")

        minted_a = await disposable_service.tracked_identity_repo.mint("site", created_by="test")
        materialized_b = await self._materialized_site_uuid()
        proposed_set = await disposable_service.binding_set_repo.create(submission_uuid=None, created_by="test")
        for source_identity_uuid, tracked_identity_uuid in [
            (outcome_a.source_identity_uuid, minted_a.tracked_identity_uuid),
            (outcome_b.source_identity_uuid, materialized_b),
            (outcome_d.source_identity_uuid, tracked_c),
        ]:
            await disposable_service.binding_repo.create(
                binding_set_uuid=proposed_set.binding_set_uuid,
                source_identity_uuid=source_identity_uuid,
                tracked_identity_uuid=tracked_identity_uuid,
                method=BindingMethod.BUSINESS_KEY,
                created_by="test",
            )

        rejected = await disposable_service.reject_binding_set(proposed_set.binding_set_uuid)

        assert rejected is not None
        assert rejected.lifecycle_state == BindingSetState.REJECTED
        assert await self._state(disposable_service, minted_a.tracked_identity_uuid) == TrackedIdentityState.INVALIDATED
        assert await self._state(disposable_service, materialized_b) == TrackedIdentityState.MATERIALIZED
        assert await self._state(disposable_service, tracked_c) == TrackedIdentityState.ALLOCATED

        again = await disposable_service.reject_binding_set(proposed_set.binding_set_uuid)
        assert again is not None
        assert again.lifecycle_state == BindingSetState.REJECTED
        assert await disposable_service.reject_binding_set(uuid4()) is None

    @skip_without_db
    async def test_new_run_succeeds_after_reject(self, disposable_service, scope_name):
        requests = self._proposed_batch()
        first_run = f"run-{uuid4().hex}"
        first = await disposable_service.resolve_batch(scope_name, "reject-first", first_run, requests, created_by="test")
        assert first.binding_set.lifecycle_state == BindingSetState.PROPOSED
        first_set_uuid = first.binding_set.binding_set_uuid
        first_site_id = first.outcomes[0].aggregate_id
        assert first_site_id is not None

        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding") as exc_info:
            await disposable_service.resolve_batch(scope_name, "reject-blocked", f"run-{uuid4().hex}", requests, created_by="test")
        assert str(first_set_uuid) in str(exc_info.value)

        await disposable_service.reject_binding_set(first_set_uuid)

        second = await disposable_service.resolve_batch(scope_name, "reject-second", f"run-{uuid4().hex}", requests, created_by="test")
        assert second.binding_set.binding_set_uuid != first_set_uuid
        assert second.outcomes[0].aggregate_id is not None
        assert second.outcomes[0].aggregate_id != first_site_id

        with pytest.raises(IdentityBatchConflict, match="rejected"):
            await disposable_service.resolve_batch(scope_name, "reject-first", first_run, requests, created_by="test")

    @skip_without_db
    async def test_replay_after_confirm_returns_confirmed(self, disposable_service, scope_name):
        requests = self._proposed_batch()
        run_id = f"run-{uuid4().hex}"
        first = await disposable_service.resolve_batch(scope_name, "confirm-replay", run_id, requests, created_by="test")
        assert first.binding_set.lifecycle_state == BindingSetState.PROPOSED

        confirmed = await disposable_service.confirm_binding_set(first.binding_set.binding_set_uuid)
        assert confirmed is not None

        replay = await disposable_service.resolve_batch(scope_name, "confirm-replay", run_id, requests, created_by="test")
        assert replay.binding_set.binding_set_uuid == first.binding_set.binding_set_uuid
        assert replay.binding_set.lifecycle_state == BindingSetState.CONFIRMED
        assert replay.binding_set.confirmed_at is not None
        assert replay.outcomes == first.outcomes
        assert [outcome.aggregate_id for outcome in replay.outcomes] == [outcome.aggregate_id for outcome in first.outcomes]

        with pytest.raises(BindingSetStateConflict, match="confirmed and cannot be rejected"):
            await disposable_service.reject_binding_set(first.binding_set.binding_set_uuid)

    @skip_without_db
    async def test_confirm_rejected_set_conflicts(self, disposable_service, scope_name):
        first = await disposable_service.resolve_batch(
            scope_name, "confirm-rejected", f"run-{uuid4().hex}", self._proposed_batch(), created_by="test"
        )
        set_uuid = first.binding_set.binding_set_uuid
        await disposable_service.reject_binding_set(set_uuid)

        with pytest.raises(BindingSetStateConflict, match="rejected and cannot be confirmed"):
            await disposable_service.confirm_binding_set(set_uuid)

        current = await disposable_service.binding_set_repo.get(set_uuid)
        assert current is not None
        assert current.lifecycle_state == BindingSetState.REJECTED
