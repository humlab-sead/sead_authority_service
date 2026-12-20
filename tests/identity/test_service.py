"""Unit tests for IdentityService — no database required.

All repositories and the policy are replaced with AsyncMock / MagicMock
instances. This tests the service orchestration logic in isolation.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
from datetime import datetime, timezone
from unittest.mock import DEFAULT, AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.identity.models import (
    Binding,
    BindingSet,
    BindingSetResponse,
    ChangeDetectionRequest,
    ChangeDetectionResult,
    IdentitySignal,
    ResolutionOutcome,
    ResolutionRequest,
    ResolveBatchRecord,
    ResolveBatchResult,
    SourceIdentity,
    SourceIdentityKey,
    SourceScope,
)
from src.identity.policy import EntityPolicy, IdentityPolicy
from src.identity.service import (
    BindingSetStateConflict,
    IdentityBatchConflict,
    IdentityBindingConflict,
    IdentityService,
    InvalidSharedIdentityReference,
    _request_fingerprint,
    validate_shared_identity_references,
)
from src.identity.types import (
    BindingMethod,
    BindingSetState,
    ChangeOutcome,
    IdentityType,
    TrackedIdentityState,
)

NOW = datetime(2026, 4, 4, 12, 0, 0, tzinfo=timezone.utc)

# ---------------------------------------------------------------------------
# Test fixtures & helpers
# ---------------------------------------------------------------------------

SCOPE_UUID: UUID = uuid4()
SUBMISSION_UUID: UUID = uuid4()
SOURCE_IDENTITY_UUID: UUID = uuid4()
TRACKED_UUID: UUID = uuid4()
BINDING_SET_UUID: UUID = uuid4()
BINDING_UUID: UUID = uuid4()


def _make_source_identity() -> SourceIdentity:
    return SourceIdentity(
        source_identity_uuid=SOURCE_IDENTITY_UUID,
        scope_uuid=SCOPE_UUID,
        entity_type="site",
        created_at=NOW,
    )


def _shared_request(
    source_key: str,
    *,
    entity_type: str = "site",
    shares_identity_with: int | None = None,
    approved_aggregate_id: int | None = None,
) -> ResolutionRequest:
    return ResolutionRequest(
        entity_type=entity_type,
        approved_aggregate_id=approved_aggregate_id,
        shares_identity_with=shares_identity_with,
        primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value=source_key),
    )


def _make_tracked_identity(state: str = "allocated") -> MagicMock:
    t = MagicMock()
    t.tracked_identity_uuid = TRACKED_UUID
    t.entity_type = "site"
    t.lifecycle_state = TrackedIdentityState(state)
    t.aggregate_id = None
    t.content_hash = None
    return t


def _make_binding(method: str = "business_key") -> Binding:
    return Binding(
        binding_uuid=BINDING_UUID,
        binding_set_uuid=BINDING_SET_UUID,
        source_identity_uuid=SOURCE_IDENTITY_UUID,
        tracked_identity_uuid=TRACKED_UUID,
        method=BindingMethod(method),
    )


def _make_binding_set(state: str = "proposed") -> BindingSet:
    return BindingSet(
        binding_set_uuid=BINDING_SET_UUID,
        submission_uuid=SUBMISSION_UUID,
        lifecycle_state=BindingSetState(state),
        created_at=NOW,
    )


def _provider_owned_policy(entity_type: str = "site") -> EntityPolicy:
    return EntityPolicy(
        entity_type=entity_type,
        entity_subtype="provider_owned",
        accept_uuid=False,
        allow_allocation=True,
        auto_confirm=True,
    )


def _shared_metadata_policy(entity_type: str = "taxa") -> EntityPolicy:
    return EntityPolicy(
        entity_type=entity_type,
        entity_subtype="shared_metadata",
        accept_uuid=True,
        allow_allocation=False,
        auto_confirm=False,
    )


def _mock_policy(side_effect=None) -> MagicMock:
    policy = MagicMock(spec=IdentityPolicy)
    policy.get_entity_policy = MagicMock(side_effect=side_effect or _provider_owned_policy)
    policy.known_entity_types.return_value = ["site"]
    return policy


def _patch_no_transaction(monkeypatch) -> None:
    """Replace the identity transaction with a context manager that does nothing."""

    @contextlib.asynccontextmanager
    async def no_database_transaction():
        yield None

    monkeypatch.setattr("src.identity.service.get_identity_connection", no_database_transaction)


def _stored_batch_result(state: BindingSetState = BindingSetState.CONFIRMED) -> ResolveBatchResult:
    return ResolveBatchResult(
        submission_uuid=SUBMISSION_UUID,
        scope_uuid=SCOPE_UUID,
        binding_set=BindingSetResponse(
            binding_set_uuid=BINDING_SET_UUID,
            submission_uuid=SUBMISSION_UUID,
            lifecycle_state=state,
            change_request_name=None,
            binding_count=1,
            created_at=NOW,
        ),
        outcomes=[
            ResolutionOutcome(
                source_identity_uuid=SOURCE_IDENTITY_UUID,
                entity_type="site",
                outcome="new",
                tracked_identity_uuid=TRACKED_UUID,
                aggregate_id=4321,
            )
        ],
    )


def _make_service(
    scope_repo=None,
    submission_repo=None,
    source_identity_repo=None,
    tracked_identity_repo=None,
    binding_set_repo=None,
    binding_repo=None,
    resolve_batch_repo=None,
    policy=None,
):

    source_identity_repo = source_identity_repo or AsyncMock()
    binding_repo = binding_repo or AsyncMock()
    if source_identity_repo.lock_for_binding._mock_return_value is DEFAULT:  # type: ignore ; pylint: disable=protected-access
        source_identity_repo.lock_for_binding.return_value = None
    if binding_repo.list_active_bindings._mock_return_value is DEFAULT:  # type: ignore ; pylint: disable=protected-access
        binding_repo.list_active_bindings.return_value = []
    return IdentityService(
        scope_repo=scope_repo or AsyncMock(),
        submission_repo=submission_repo or AsyncMock(),
        source_identity_repo=source_identity_repo,
        tracked_identity_repo=tracked_identity_repo or AsyncMock(),
        binding_set_repo=binding_set_repo or AsyncMock(),
        binding_repo=binding_repo,
        resolve_batch_repo=resolve_batch_repo or AsyncMock(),
        policy=policy or _mock_policy(),
    )


# ---------------------------------------------------------------------------
# Scope helpers
# ---------------------------------------------------------------------------


class TestGetOrCreateScope:
    @pytest.mark.asyncio
    async def test_returns_existing_scope(self) -> None:
        existing = SourceScope(scope_uuid=SCOPE_UUID, scope_name="sead://admin", created_at=NOW)
        scope_repo = AsyncMock()
        scope_repo.get_by_name.return_value = existing

        service: IdentityService = _make_service(scope_repo=scope_repo)
        result: SourceScope = await service.get_or_create_scope("sead://admin")

        assert result.scope_name == "sead://admin"
        scope_repo.create.assert_not_called()

    @pytest.mark.asyncio
    async def test_creates_scope_if_missing(self) -> None:
        new_scope = SourceScope(scope_uuid=SCOPE_UUID, scope_name="test://new", created_at=NOW)
        scope_repo = AsyncMock()
        scope_repo.get_by_name.return_value = None
        scope_repo.create.return_value = new_scope

        service: IdentityService = _make_service(scope_repo=scope_repo)
        result: SourceScope = await service.get_or_create_scope("test://new")

        assert result.scope_name == "test://new"
        scope_repo.create.assert_called_once()


# ---------------------------------------------------------------------------
# resolve_identity
# ---------------------------------------------------------------------------


class TestResolveIdentity:
    def _request(self) -> ResolutionRequest:
        return ResolutionRequest(
            entity_type="site",
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value="ABC-001"),
        )

    @pytest.mark.asyncio
    async def test_approved_aggregate_id_resolves_existing_identity(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        source_identity_repo.link_to_submission = AsyncMock()

        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = None

        tracked_identity = _make_tracked_identity("materialized")
        tracked_identity.aggregate_id = 4321
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.find_by_aggregate_id.return_value = tracked_identity

        service: IdentityService = _make_service(
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
            tracked_identity_repo=tracked_identity_repo,
        )
        request = ResolutionRequest(
            entity_type="site",
            approved_aggregate_id=4321,
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value="ABC-001"),
        )

        outcome = await service.resolve_identity(SCOPE_UUID, request, submission_uuid=SUBMISSION_UUID)

        assert outcome.outcome == "matched"
        assert outcome.tracked_identity_uuid == TRACKED_UUID
        assert outcome.aggregate_id == 4321
        tracked_identity_repo.find_by_aggregate_id.assert_awaited_once_with("site", 4321)
        tracked_identity_repo.mint.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_approved_aggregate_id_without_sims_identity_conflicts(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        source_identity_repo.link_to_submission = AsyncMock()
        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = None
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.find_by_aggregate_id.return_value = None
        service: IdentityService = _make_service(
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
            tracked_identity_repo=tracked_identity_repo,
        )
        request = ResolutionRequest(
            entity_type="site",
            approved_aggregate_id=4321,
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value="ABC-001"),
        )

        with pytest.raises(IdentityBindingConflict, match="refusing to allocate"):
            await service.resolve_identity(SCOPE_UUID, request, submission_uuid=SUBMISSION_UUID)

    @pytest.mark.asyncio
    async def test_approved_aggregate_id_for_unlisted_entity_is_rejected_before_writes(self) -> None:
        source_identity_repo = AsyncMock()
        binding_repo = AsyncMock()
        tracked_identity_repo = AsyncMock()
        policy = _mock_policy()
        policy.known_entity_types.return_value = []
        service: IdentityService = _make_service(
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
            tracked_identity_repo=tracked_identity_repo,
            policy=policy,
        )
        request = ResolutionRequest(
            entity_type="unlisted_site_variant",
            approved_aggregate_id=4321,
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value="ABC-001"),
        )

        with pytest.raises(IdentityBindingConflict, match="not configured"):
            await service.resolve_identity(SCOPE_UUID, request, submission_uuid=SUBMISSION_UUID)

        source_identity_repo.create_or_get.assert_not_awaited()
        tracked_identity_repo.find_by_aggregate_id.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_approved_aggregate_id_conflicting_with_confirmed_binding_is_rejected(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        source_identity_repo.link_to_submission = AsyncMock()
        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = (_make_binding(), BindingSetState.CONFIRMED)
        tracked_identity = _make_tracked_identity("materialized")
        tracked_identity.aggregate_id = 4321
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.get.return_value = tracked_identity
        service: IdentityService = _make_service(
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
            tracked_identity_repo=tracked_identity_repo,
        )
        request = ResolutionRequest(
            entity_type="site",
            approved_aggregate_id=9876,
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value="ABC-001"),
        )

        with pytest.raises(IdentityBindingConflict, match="already bound"):
            await service.resolve_identity(SCOPE_UUID, request, submission_uuid=SUBMISSION_UUID)

        tracked_identity_repo.find_by_aggregate_id.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_returns_new_when_no_existing_binding(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        source_identity_repo.link_to_submission = AsyncMock()

        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = None

        service: IdentityService = _make_service(source_identity_repo=source_identity_repo, binding_repo=binding_repo)
        outcome: ResolutionOutcome = await service.resolve_identity(SCOPE_UUID, self._request(), submission_uuid=SUBMISSION_UUID)

        assert outcome.outcome == "new"
        assert outcome.tracked_identity_uuid is None
        assert outcome.aggregate_id is None
        assert outcome.source_identity_uuid == SOURCE_IDENTITY_UUID

    @pytest.mark.asyncio
    async def test_returns_matched_when_binding_exists(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        source_identity_repo.link_to_submission = AsyncMock()

        existing_binding = _make_binding()
        tracked_identity = _make_tracked_identity("materialized")
        tracked_identity.aggregate_id = 4321
        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = (existing_binding, "confirmed")

        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.get.return_value = tracked_identity

        service: IdentityService = _make_service(
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
            tracked_identity_repo=tracked_identity_repo,
        )
        outcome: ResolutionOutcome = await service.resolve_identity(SCOPE_UUID, self._request())

        assert outcome.outcome == "matched"
        assert outcome.tracked_identity_uuid == TRACKED_UUID
        assert outcome.aggregate_id == 4321

    @pytest.mark.asyncio
    async def test_rejects_unresolved_proposed_binding(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        binding_repo = AsyncMock()
        binding_repo.list_active_bindings.return_value = [(_make_binding(), BindingSetState.PROPOSED)]
        tracked_identity_repo = AsyncMock()
        service = _make_service(
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
            tracked_identity_repo=tracked_identity_repo,
        )

        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding"):
            await service.resolve_identity(SCOPE_UUID, self._request(), submission_uuid=SUBMISSION_UUID)

        binding_repo.find_confirmed_binding.assert_not_awaited()
        tracked_identity_repo.mint.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_unresolved_proposed_binding_error_names_source_key(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        binding_repo = AsyncMock()
        binding_repo.list_active_bindings.return_value = [(_make_binding(), BindingSetState.PROPOSED)]
        service = _make_service(source_identity_repo=source_identity_repo, binding_repo=binding_repo)

        with pytest.raises(IdentityBindingConflict, match="ABC-001"):
            await service.resolve_identity(SCOPE_UUID, self._request())

    @pytest.mark.asyncio
    async def test_unresolved_proposed_binding_error_names_binding_set(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        binding_repo = AsyncMock()
        binding_repo.list_active_bindings.return_value = [(_make_binding(), BindingSetState.PROPOSED)]
        service = _make_service(source_identity_repo=source_identity_repo, binding_repo=binding_repo)

        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding") as exc_info:
            await service.resolve_identity(SCOPE_UUID, self._request())

        assert str(BINDING_SET_UUID) in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_returns_matched_with_null_aggregate_id_when_identity_has_no_value(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        source_identity_repo.link_to_submission = AsyncMock()

        existing_binding = _make_binding()
        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = (existing_binding, "confirmed")

        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.get.return_value = _make_tracked_identity("allocated")

        service: IdentityService = _make_service(
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
            tracked_identity_repo=tracked_identity_repo,
        )
        outcome: ResolutionOutcome = await service.resolve_identity(SCOPE_UUID, self._request())

        assert outcome.outcome == "matched"
        assert outcome.tracked_identity_uuid == TRACKED_UUID
        assert outcome.aggregate_id is None

    @pytest.mark.asyncio
    async def test_links_to_submission_when_provided(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = None

        service: IdentityService = _make_service(source_identity_repo=source_identity_repo, binding_repo=binding_repo)
        await service.resolve_identity(SCOPE_UUID, self._request(), submission_uuid=SUBMISSION_UUID)

        source_identity_repo.link_to_submission.assert_called_once_with(SUBMISSION_UUID, SOURCE_IDENTITY_UUID)

    @pytest.mark.asyncio
    async def test_does_not_link_when_no_submission(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = None

        service: IdentityService = _make_service(source_identity_repo=source_identity_repo, binding_repo=binding_repo)
        await service.resolve_identity(SCOPE_UUID, self._request(), submission_uuid=None)

        source_identity_repo.link_to_submission.assert_not_called()

    @pytest.mark.asyncio
    async def test_entity_type_on_outcome(self) -> None:
        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()
        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = None

        service: IdentityService = _make_service(source_identity_repo=source_identity_repo, binding_repo=binding_repo)
        outcome: ResolutionOutcome = await service.resolve_identity(SCOPE_UUID, self._request())

        assert outcome.entity_type == "site"


class TestSharedIdentityReferenceValidation:
    def test_rejects_reference_outside_batch(self) -> None:
        with pytest.raises(InvalidSharedIdentityReference, match="position 0.*child-key"):
            validate_shared_identity_references([_shared_request("child-key", shares_identity_with=1)])

    def test_rejects_reference_to_same_request(self) -> None:
        with pytest.raises(InvalidSharedIdentityReference, match="position 0.*child-key"):
            validate_shared_identity_references([_shared_request("child-key", shares_identity_with=0)])

    def test_rejects_reference_to_request_that_also_has_a_reference(self) -> None:
        requests = [
            _shared_request("child-key", shares_identity_with=1),
            _shared_request("middle-key", shares_identity_with=2),
            _shared_request("parent-key"),
        ]

        with pytest.raises(InvalidSharedIdentityReference, match="position 0.*child-key"):
            validate_shared_identity_references(requests)

    def test_rejects_reference_to_different_entity_type(self) -> None:
        requests = [
            _shared_request("parent-key"),
            _shared_request("child-key", entity_type="sample", shares_identity_with=0),
        ]

        with pytest.raises(InvalidSharedIdentityReference, match="position 1.*child-key"):
            validate_shared_identity_references(requests)

    def test_rejects_child_with_approved_aggregate_id(self) -> None:
        requests = [
            _shared_request("parent-key"),
            _shared_request("child-key", shares_identity_with=0, approved_aggregate_id=4321),
        ]

        with pytest.raises(InvalidSharedIdentityReference, match="position 1.*child-key"):
            validate_shared_identity_references(requests)

    @pytest.mark.asyncio
    async def test_resolve_and_bind_rejects_same_batch_references(self, monkeypatch) -> None:
        @contextlib.asynccontextmanager
        async def no_database_transaction():
            yield None

        monkeypatch.setattr("src.identity.service.get_identity_connection", no_database_transaction)
        service = _make_service()
        service.resolve_identity = AsyncMock()

        with pytest.raises(InvalidSharedIdentityReference, match="position 1.*child-key"):
            await service.resolve_and_bind(
                SCOPE_UUID,
                [_shared_request("parent-key"), _shared_request("child-key", shares_identity_with=0)],
            )

        service.resolve_identity.assert_not_awaited()

    def test_fingerprint_without_reference_matches_the_old_payload_hash(self) -> None:
        request = _shared_request("ABC-001")
        legacy_request = request.model_dump(mode="json")
        legacy_request.pop("shares_identity_with")
        payload = {"submission_name": "test-batch", "requests": [legacy_request]}
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        expected = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        assert _request_fingerprint("test-batch", [request]) == expected


# ---------------------------------------------------------------------------
# resolve_batch — atomic, idempotent batch orchestration
# ---------------------------------------------------------------------------


class TestResolveBatch:
    @pytest.fixture(autouse=True)
    def _mock_transaction(self, monkeypatch) -> None:
        @contextlib.asynccontextmanager
        async def no_database_transaction():
            yield None

        monkeypatch.setattr("src.identity.service.get_identity_connection", no_database_transaction)

    def _requests(self) -> list[ResolutionRequest]:
        return [
            ResolutionRequest(
                entity_type="site",
                primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value="ABC-001"),
            )
        ]

    @pytest.mark.asyncio
    async def test_invalid_reference_is_rejected_before_run_lock(self) -> None:
        resolve_batch_repo = AsyncMock()
        service = _make_service(resolve_batch_repo=resolve_batch_repo)

        with pytest.raises(InvalidSharedIdentityReference):
            await service.resolve_batch(
                "sead://reconciliation",
                "test-batch",
                "run-001",
                [_shared_request("child-key", shares_identity_with=1)],
            )

        resolve_batch_repo.acquire_run_lock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_replays_stored_result_for_same_fingerprint(self) -> None:
        stored = ResolveBatchResult(
            submission_uuid=SUBMISSION_UUID,
            scope_uuid=SCOPE_UUID,
            binding_set=BindingSetResponse(
                binding_set_uuid=BINDING_SET_UUID,
                submission_uuid=SUBMISSION_UUID,
                lifecycle_state=BindingSetState.CONFIRMED,
                change_request_name=None,
                binding_count=1,
                created_at=NOW,
            ),
            outcomes=[],
        )
        fingerprint = _request_fingerprint("test-batch", self._requests())
        resolve_batch_repo = AsyncMock()
        resolve_batch_repo.find.return_value = ResolveBatchRecord(
            scope_name="sead://reconciliation",
            run_id="run-001",
            request_fingerprint=fingerprint,
            result=stored,
            created_at=NOW,
        )

        binding_set_repo = AsyncMock()
        binding_set_repo.get.return_value = _make_binding_set("confirmed")

        service: IdentityService = _make_service(resolve_batch_repo=resolve_batch_repo, binding_set_repo=binding_set_repo)
        result = await service.resolve_batch("sead://reconciliation", "test-batch", "run-001", self._requests())

        assert result == stored
        resolve_batch_repo.create.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_replay_returns_current_binding_set_state(self) -> None:
        stored = _stored_batch_result(BindingSetState.PROPOSED)
        resolve_batch_repo = AsyncMock()
        resolve_batch_repo.find.return_value = ResolveBatchRecord(
            scope_name="sead://reconciliation",
            run_id="run-001",
            request_fingerprint=_request_fingerprint("test-batch", self._requests()),
            result=stored,
            created_at=NOW,
        )
        current = _make_binding_set("confirmed")
        current.confirmed_at = NOW
        current.change_request_name = "deploy/site-batch-1"
        binding_set_repo = AsyncMock()
        binding_set_repo.get.return_value = current
        service = _make_service(resolve_batch_repo=resolve_batch_repo, binding_set_repo=binding_set_repo)

        result = await service.resolve_batch("sead://reconciliation", "test-batch", "run-001", self._requests())

        binding_set_repo.get.assert_awaited_once_with(BINDING_SET_UUID)
        assert result.binding_set.lifecycle_state == BindingSetState.CONFIRMED
        assert result.binding_set.confirmed_at == NOW
        assert result.binding_set.change_request_name == "deploy/site-batch-1"
        assert result.outcomes == stored.outcomes
        assert result.submission_uuid == stored.submission_uuid
        assert result.scope_uuid == stored.scope_uuid
        assert result.binding_set.binding_count == stored.binding_set.binding_count
        assert stored.binding_set.lifecycle_state == BindingSetState.PROPOSED
        resolve_batch_repo.create.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_replay_of_rejected_run_conflicts(self) -> None:
        resolve_batch_repo = AsyncMock()
        resolve_batch_repo.find.return_value = ResolveBatchRecord(
            scope_name="sead://reconciliation",
            run_id="run-001",
            request_fingerprint=_request_fingerprint("test-batch", self._requests()),
            result=_stored_batch_result(BindingSetState.PROPOSED),
            created_at=NOW,
        )
        binding_set_repo = AsyncMock()
        binding_set_repo.get.return_value = _make_binding_set("rejected")
        service = _make_service(resolve_batch_repo=resolve_batch_repo, binding_set_repo=binding_set_repo)

        with pytest.raises(IdentityBatchConflict, match="rejected"):
            await service.resolve_batch("sead://reconciliation", "test-batch", "run-001", self._requests())

        resolve_batch_repo.create.assert_not_awaited()
        binding_set_repo.create.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_replay_rechecks_current_approved_identity_state(self) -> None:
        request = ResolutionRequest(
            entity_type="site",
            approved_aggregate_id=4321,
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value="ABC-001"),
        )
        stored = ResolveBatchResult(
            submission_uuid=SUBMISSION_UUID,
            scope_uuid=SCOPE_UUID,
            binding_set=BindingSetResponse(
                binding_set_uuid=BINDING_SET_UUID,
                submission_uuid=SUBMISSION_UUID,
                lifecycle_state=BindingSetState.CONFIRMED,
                change_request_name=None,
                binding_count=1,
                created_at=NOW,
            ),
            outcomes=[],
        )
        resolve_batch_repo = AsyncMock()
        resolve_batch_repo.find.return_value = ResolveBatchRecord(
            scope_name="sead://reconciliation",
            run_id="run-001",
            request_fingerprint=_request_fingerprint("test-batch", [request]),
            result=stored,
            created_at=NOW,
        )
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.find_by_aggregate_id.return_value = _make_tracked_identity("materialized")
        changed_identity = _make_tracked_identity("invalidated")
        changed_identity.aggregate_id = 4321
        tracked_identity_repo.lock_for_binding.return_value = changed_identity
        binding_set_repo = AsyncMock()
        binding_set_repo.get.return_value = _make_binding_set("confirmed")
        service = _make_service(
            resolve_batch_repo=resolve_batch_repo,
            tracked_identity_repo=tracked_identity_repo,
            binding_set_repo=binding_set_repo,
        )

        with pytest.raises(IdentityBindingConflict, match="is invalidated and cannot be bound"):
            await service.resolve_batch("sead://reconciliation", "test-batch", "run-001", [request])

        tracked_identity_repo.lock_for_binding.assert_awaited_once_with(TRACKED_UUID, "site", 4321)
        resolve_batch_repo.create.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_changed_payload_conflicts(self) -> None:
        resolve_batch_repo = AsyncMock()
        resolve_batch_repo.find.return_value = ResolveBatchRecord(
            scope_name="sead://reconciliation",
            run_id="run-001",
            request_fingerprint="stale-fingerprint",
            result=ResolveBatchResult(
                submission_uuid=SUBMISSION_UUID,
                scope_uuid=SCOPE_UUID,
                binding_set=BindingSetResponse(
                    binding_set_uuid=BINDING_SET_UUID,
                    submission_uuid=SUBMISSION_UUID,
                    lifecycle_state=BindingSetState.CONFIRMED,
                    change_request_name=None,
                    binding_count=1,
                    created_at=NOW,
                ),
                outcomes=[],
            ),
            created_at=NOW,
        )

        service: IdentityService = _make_service(resolve_batch_repo=resolve_batch_repo)
        with pytest.raises(IdentityBatchConflict, match="different payload"):
            await service.resolve_batch("sead://reconciliation", "test-batch", "run-001", self._requests())

    @pytest.mark.asyncio
    async def test_persists_result_after_successful_batch(self) -> None:
        scope_repo = AsyncMock()
        scope_repo.get_by_name.return_value = None
        scope_repo.create.return_value = SourceScope(scope_uuid=SCOPE_UUID, scope_name="sead://reconciliation", created_at=NOW)
        submission_repo = AsyncMock()
        submission_repo.create.return_value = MagicMock(submission_uuid=SUBMISSION_UUID)

        source_identity_repo = AsyncMock()
        source_identity_repo.create_or_get.return_value = _make_source_identity()

        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = None

        tracked_identity_repo = AsyncMock()
        tracked = _make_tracked_identity("allocated")
        tracked.aggregate_id = 9001
        tracked_identity_repo.mint.return_value = tracked

        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")

        resolve_batch_repo = AsyncMock()
        resolve_batch_repo.find.return_value = None

        service: IdentityService = _make_service(
            scope_repo=scope_repo,
            submission_repo=submission_repo,
            source_identity_repo=source_identity_repo,
            tracked_identity_repo=tracked_identity_repo,
            binding_set_repo=binding_set_repo,
            binding_repo=binding_repo,
            resolve_batch_repo=resolve_batch_repo,
        )

        result = await service.resolve_batch("sead://reconciliation", "test-batch", "run-001", self._requests())

        resolve_batch_repo.acquire_run_lock.assert_awaited_once_with("sead://reconciliation", "run-001")
        resolve_batch_repo.create.assert_awaited_once()
        assert result.submission_uuid == SUBMISSION_UUID
        assert result.outcomes[0].aggregate_id == 9001

    @pytest.mark.asyncio
    async def test_resolve_batch_binds_child_to_parent_identity(self) -> None:
        scope_repo = AsyncMock()
        scope_repo.get_by_name.return_value = SourceScope(
            scope_uuid=SCOPE_UUID,
            scope_name="sead://reconciliation",
            created_at=NOW,
        )
        submission_repo = AsyncMock()
        submission_repo.create.return_value = MagicMock(submission_uuid=SUBMISSION_UUID)
        source_identity_repo = AsyncMock()
        parent_source_uuid = uuid4()
        child_source_uuid = uuid4()
        source_identity_repo.create_or_get.side_effect = [
            SourceIdentity(
                source_identity_uuid=parent_source_uuid,
                scope_uuid=SCOPE_UUID,
                entity_type="site",
                created_at=NOW,
            ),
            SourceIdentity(
                source_identity_uuid=child_source_uuid,
                scope_uuid=SCOPE_UUID,
                entity_type="site",
                created_at=NOW,
            ),
        ]
        binding_repo = AsyncMock()
        binding_repo.find_confirmed_binding.return_value = None
        tracked = _make_tracked_identity("allocated")
        tracked.aggregate_id = 9001
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.mint.return_value = tracked
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")
        resolve_batch_repo = AsyncMock()
        resolve_batch_repo.find.return_value = None
        service = _make_service(
            scope_repo=scope_repo,
            submission_repo=submission_repo,
            source_identity_repo=source_identity_repo,
            tracked_identity_repo=tracked_identity_repo,
            binding_set_repo=binding_set_repo,
            binding_repo=binding_repo,
            resolve_batch_repo=resolve_batch_repo,
        )

        result = await service.resolve_batch(
            "sead://reconciliation",
            "grouped-sites",
            "run-group-001",
            [_shared_request("parent-key"), _shared_request("child-key", shares_identity_with=0)],
        )

        assert tracked_identity_repo.mint.await_count == 1
        assert [outcome.tracked_identity_uuid for outcome in result.outcomes] == [TRACKED_UUID, TRACKED_UUID]
        assert [outcome.aggregate_id for outcome in result.outcomes] == [9001, 9001]
        assert binding_repo.create.await_count == 2
        child_binding = binding_repo.create.await_args_list[1].kwargs
        assert child_binding["source_identity_uuid"] == child_source_uuid
        assert child_binding["tracked_identity_uuid"] == TRACKED_UUID
        assert child_binding["method"] == BindingMethod.MANUAL
        assert child_binding["provenance"] == {"shared_with_source_identity": str(parent_source_uuid)}


# ---------------------------------------------------------------------------
# bind
# ---------------------------------------------------------------------------


class TestBind:
    @pytest.fixture(autouse=True)
    def _mock_transaction(self, monkeypatch) -> None:
        @contextlib.asynccontextmanager
        async def no_database_transaction():
            yield None

        monkeypatch.setattr("src.identity.service.get_identity_connection", no_database_transaction)

    def _new_outcome(self) -> ResolutionOutcome:
        return ResolutionOutcome(
            source_identity_uuid=SOURCE_IDENTITY_UUID,
            entity_type="site",
            outcome="new",
            tracked_identity_uuid=None,
        )

    def _matched_outcome(self) -> ResolutionOutcome:
        return ResolutionOutcome(
            source_identity_uuid=SOURCE_IDENTITY_UUID,
            entity_type="site",
            outcome="matched",
            tracked_identity_uuid=TRACKED_UUID,
        )

    @pytest.mark.asyncio
    async def test_bind_new_outcome_mints_tracked_identity(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")

        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.mint.return_value = _make_tracked_identity("allocated")

        source_identity_repo = AsyncMock()
        source_identity_repo.get.return_value = _make_source_identity()

        binding_repo = AsyncMock()
        binding_repo.create.return_value = _make_binding("allocated")

        service: IdentityService = _make_service(
            binding_set_repo=binding_set_repo,
            tracked_identity_repo=tracked_identity_repo,
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
        )
        result: BindingSetResponse = await service.bind(SUBMISSION_UUID, [self._new_outcome()])

        tracked_identity_repo.mint.assert_called_once_with(entity_type="site", created_by=None)
        assert isinstance(result, BindingSetResponse)

    @pytest.mark.asyncio
    async def test_bind_new_outcome_populates_aggregate_fields_from_tracked_identity(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")

        tracked_identity = _make_tracked_identity("materialized")
        tracked_identity.aggregate_id = 4321
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.mint.return_value = tracked_identity

        source_identity_repo = AsyncMock()
        source_identity_repo.get.return_value = _make_source_identity()

        binding_repo = AsyncMock()
        binding_repo.create.return_value = _make_binding("allocated")

        outcome = self._new_outcome()
        service: IdentityService = _make_service(
            binding_set_repo=binding_set_repo,
            tracked_identity_repo=tracked_identity_repo,
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
        )

        await service.bind(SUBMISSION_UUID, [outcome])

        assert outcome.tracked_identity_uuid == TRACKED_UUID
        assert outcome.aggregate_id == 4321

    @pytest.mark.asyncio
    async def test_bind_new_outcome_auto_confirms_for_provider_owned(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")

        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.mint.return_value = _make_tracked_identity()

        source_identity_repo = AsyncMock()
        source_identity_repo.get.return_value = _make_source_identity()

        binding_repo = AsyncMock()
        binding_repo.create.return_value = _make_binding("allocated")

        service: IdentityService = _make_service(
            binding_set_repo=binding_set_repo,
            tracked_identity_repo=tracked_identity_repo,
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
        )
        result = await service.bind(SUBMISSION_UUID, [self._new_outcome()])

        binding_set_repo.transition.assert_called_once_with(BINDING_SET_UUID, BindingSetState.CONFIRMED)
        assert result.lifecycle_state == BindingSetState.CONFIRMED

    @pytest.mark.asyncio
    async def test_bind_does_not_auto_confirm_for_shared_metadata(self) -> None:
        policy = _mock_policy(side_effect=_shared_metadata_policy)
        outcome = ResolutionOutcome(
            source_identity_uuid=SOURCE_IDENTITY_UUID,
            entity_type="taxa",
            outcome="matched",
            tracked_identity_uuid=TRACKED_UUID,
        )

        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")

        source_identity_repo = AsyncMock()
        source_identity_repo.get.return_value = _make_source_identity()

        binding_repo = AsyncMock()
        binding_repo.create.return_value = _make_binding("business_key")

        service: IdentityService = _make_service(
            binding_set_repo=binding_set_repo,
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
            policy=policy,
        )
        result = await service.bind(SUBMISSION_UUID, [outcome])

        # transition should NOT be called since auto_confirm=False
        binding_set_repo.transition.assert_not_called()
        assert result.lifecycle_state == BindingSetState.PROPOSED

    @pytest.mark.asyncio
    async def test_bind_matched_outcome_uses_existing_tracked_identity(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")

        source_identity_repo = AsyncMock()
        source_identity_repo.get.return_value = _make_source_identity()

        tracked_identity_repo = AsyncMock()

        binding_repo = AsyncMock()
        binding_repo.create.return_value = _make_binding("business_key")

        service: IdentityService = _make_service(
            binding_set_repo=binding_set_repo,
            source_identity_repo=source_identity_repo,
            tracked_identity_repo=tracked_identity_repo,
            binding_repo=binding_repo,
        )
        await service.bind(SUBMISSION_UUID, [self._matched_outcome()])

        # Should NOT mint a new tracked identity
        tracked_identity_repo.mint.assert_not_called()
        # Should create a binding to the existing TRACKED_UUID
        call_kwargs = binding_repo.create.call_args.kwargs
        assert call_kwargs["tracked_identity_uuid"] == TRACKED_UUID

    @pytest.mark.asyncio
    async def test_bind_allocation_blocked_by_policy_skips_binding(self) -> None:
        policy = _mock_policy(
            side_effect=lambda et: EntityPolicy(
                entity_type=et,
                entity_subtype="shared_metadata",
                accept_uuid=True,
                allow_allocation=False,  # ← blocked
                auto_confirm=False,
            )
        )
        outcome = ResolutionOutcome(
            source_identity_uuid=SOURCE_IDENTITY_UUID,
            entity_type="taxa",
            outcome="new",
            tracked_identity_uuid=None,
        )

        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")

        tracked_identity_repo = AsyncMock()
        binding_repo = AsyncMock()

        service: IdentityService = _make_service(
            binding_set_repo=binding_set_repo,
            tracked_identity_repo=tracked_identity_repo,
            binding_repo=binding_repo,
            policy=policy,
        )
        result: BindingSetResponse = await service.bind(SUBMISSION_UUID, [outcome])

        tracked_identity_repo.mint.assert_not_called()
        binding_repo.create.assert_not_called()
        assert result.binding_count == 0

    @pytest.mark.asyncio
    async def test_bind_raises_on_empty_outcomes(self) -> None:
        service = _make_service()
        with pytest.raises(ValueError, match="at least one"):
            await service.bind(SUBMISSION_UUID, [])

    @pytest.mark.asyncio
    async def test_bind_rejects_invalidated_approved_identity(self) -> None:
        tracked_identity = _make_tracked_identity("invalidated")
        tracked_identity.aggregate_id = 4321
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.lock_for_binding.return_value = tracked_identity
        binding_set_repo = AsyncMock()
        binding_repo = AsyncMock()
        service = _make_service(
            binding_set_repo=binding_set_repo,
            binding_repo=binding_repo,
            tracked_identity_repo=tracked_identity_repo,
        )

        with pytest.raises(IdentityBindingConflict, match="aggregate ID 4321 is invalidated and cannot be bound"):
            await service.bind(SUBMISSION_UUID, [self._matched_outcome()], approved_aggregate_ids=[4321])

        tracked_identity_repo.lock_for_binding.assert_awaited_once_with(TRACKED_UUID, "site", 4321)
        binding_set_repo.create.assert_not_awaited()
        binding_repo.create.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_bind_rejects_missing_approved_identity_before_creating_set(self) -> None:
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.lock_for_binding.return_value = None
        binding_set_repo = AsyncMock()
        service = _make_service(binding_set_repo=binding_set_repo, tracked_identity_repo=tracked_identity_repo)

        with pytest.raises(IdentityBindingConflict, match="No SIMS site tracked identity"):
            await service.bind(SUBMISSION_UUID, [self._matched_outcome()], approved_aggregate_ids=[4321])

        binding_set_repo.create.assert_not_awaited()

    @pytest.mark.parametrize("state", ["allocated", "pending_materialization", "materialized"])
    @pytest.mark.asyncio
    async def test_bind_accepts_approved_identity_that_is_not_invalidated(self, state: str) -> None:
        tracked_identity = _make_tracked_identity(state)
        tracked_identity.aggregate_id = 4321
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.lock_for_binding.return_value = tracked_identity
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")
        binding_repo = AsyncMock()
        binding_repo.create.return_value = _make_binding("business_key")
        service = _make_service(
            binding_set_repo=binding_set_repo,
            binding_repo=binding_repo,
            tracked_identity_repo=tracked_identity_repo,
        )

        result = await service.bind(SUBMISSION_UUID, [self._matched_outcome()], approved_aggregate_ids=[4321])

        assert result.binding_count == 1
        tracked_identity_repo.lock_for_binding.assert_awaited_once_with(TRACKED_UUID, "site", 4321)
        binding_set_repo.create.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_bind_reuses_confirmed_identity_for_stale_new_outcome(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")
        existing_binding = _make_binding()
        binding_repo = AsyncMock()
        binding_repo.list_active_bindings.return_value = [(existing_binding, BindingSetState.CONFIRMED)]
        binding_repo.create.return_value = existing_binding
        tracked = _make_tracked_identity("allocated")
        tracked.aggregate_id = 4321
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.get.return_value = tracked

        outcome = self._new_outcome()
        service = _make_service(
            binding_repo=binding_repo,
            binding_set_repo=binding_set_repo,
            tracked_identity_repo=tracked_identity_repo,
        )
        await service.bind(SUBMISSION_UUID, [outcome])

        tracked_identity_repo.mint.assert_not_awaited()
        assert outcome.outcome == "matched"
        assert outcome.tracked_identity_uuid == TRACKED_UUID
        assert outcome.aggregate_id == 4321
        assert binding_repo.create.await_args.kwargs["tracked_identity_uuid"] == TRACKED_UUID

    @pytest.mark.asyncio
    async def test_bind_rejects_proposed_binding_before_creating_set_or_allocating(self) -> None:
        binding_set_repo = AsyncMock()
        binding_repo = AsyncMock()
        binding_repo.list_active_bindings.return_value = [(_make_binding(), BindingSetState.PROPOSED)]
        tracked_identity_repo = AsyncMock()
        service = _make_service(
            binding_repo=binding_repo,
            binding_set_repo=binding_set_repo,
            tracked_identity_repo=tracked_identity_repo,
        )

        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding"):
            await service.bind(SUBMISSION_UUID, [self._new_outcome()])

        binding_set_repo.create.assert_not_awaited()
        tracked_identity_repo.mint.assert_not_awaited()
        binding_repo.create.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_bind_proposed_binding_conflict_names_binding_set(self) -> None:
        binding_repo = AsyncMock()
        binding_repo.list_active_bindings.return_value = [(_make_binding(), BindingSetState.PROPOSED)]
        service = _make_service(binding_repo=binding_repo)

        with pytest.raises(IdentityBindingConflict, match="unresolved proposed binding") as exc_info:
            await service.bind(SUBMISSION_UUID, [self._new_outcome()])

        assert str(BINDING_SET_UUID) in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_binding_method_is_business_key_for_business_key_identity(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")

        source_identity_repo = AsyncMock()
        source_identity_repo.get.return_value = _make_source_identity()

        binding_repo = AsyncMock()
        binding_repo.create.return_value = _make_binding("business_key")

        outcome = ResolutionOutcome(
            source_identity_uuid=SOURCE_IDENTITY_UUID,
            entity_type="site",
            outcome="matched",
            tracked_identity_uuid=TRACKED_UUID,
        )
        service: IdentityService = _make_service(
            binding_set_repo=binding_set_repo,
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
        )
        await service.bind(SUBMISSION_UUID, [outcome])

        call_kwargs = binding_repo.create.call_args.kwargs
        assert call_kwargs["method"] == BindingMethod.BUSINESS_KEY

    @pytest.mark.asyncio
    async def test_binding_method_is_uuid_accepted_for_uuid_identity(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")

        source_identity_repo = AsyncMock()
        source_identity_repo.get.return_value = SourceIdentity(
            source_identity_uuid=SOURCE_IDENTITY_UUID,
            scope_uuid=SCOPE_UUID,
            entity_type="site",
            created_at=NOW,
            keys=[
                SourceIdentityKey(
                    key_uuid=uuid4(),
                    source_identity_uuid=SOURCE_IDENTITY_UUID,
                    key_type=IdentityType.UUID,
                    key_value="550e8400-e29b-41d4-a716-446655440000",
                )
            ],
        )

        binding_repo = AsyncMock()
        binding_repo.create.return_value = _make_binding("uuid_accepted")

        outcome = ResolutionOutcome(
            source_identity_uuid=SOURCE_IDENTITY_UUID,
            entity_type="site",
            outcome="matched",
            tracked_identity_uuid=TRACKED_UUID,
        )
        service: IdentityService = _make_service(
            binding_set_repo=binding_set_repo,
            source_identity_repo=source_identity_repo,
            binding_repo=binding_repo,
        )
        await service.bind(SUBMISSION_UUID, [outcome])

        call_kwargs = binding_repo.create.call_args.kwargs
        assert call_kwargs["method"] == BindingMethod.UUID_ACCEPTED


class TestSharedIdentityGroups:
    @pytest.fixture(autouse=True)
    def _mock_transaction(self, monkeypatch) -> None:
        @contextlib.asynccontextmanager
        async def no_database_transaction():
            yield None

        monkeypatch.setattr("src.identity.service.get_identity_connection", no_database_transaction)

    def _outcome(
        self,
        *,
        outcome: str = "new",
        tracked_identity_uuid: UUID | None = None,
        aggregate_id: int | None = None,
    ) -> ResolutionOutcome:
        return ResolutionOutcome(
            source_identity_uuid=uuid4(),
            entity_type="site",
            outcome=outcome,
            tracked_identity_uuid=tracked_identity_uuid,
            aggregate_id=aggregate_id,
        )

    def _service_with_binding_mocks(self, *, policy=None):
        binding_set_repo = AsyncMock()
        binding_set_repo.create.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = _make_binding_set("confirmed")
        source_identity_repo = AsyncMock()
        source_identity_repo.get.return_value = _make_source_identity()
        tracked = _make_tracked_identity("allocated")
        tracked.aggregate_id = 9001
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.get.return_value = tracked
        tracked_identity_repo.mint.return_value = tracked
        binding_repo = AsyncMock()
        binding_repo.create.return_value = _make_binding()
        service = _make_service(
            binding_set_repo=binding_set_repo,
            source_identity_repo=source_identity_repo,
            tracked_identity_repo=tracked_identity_repo,
            binding_repo=binding_repo,
            policy=policy,
        )
        return service, binding_set_repo, source_identity_repo, tracked_identity_repo, binding_repo

    @pytest.mark.asyncio
    async def test_new_group_mints_once_and_binds_parent_before_child(self) -> None:
        service, _set_repo, _source_repo, tracked_repo, binding_repo = self._service_with_binding_mocks()
        child = self._outcome()
        parent = self._outcome()

        result = await service.bind(
            SUBMISSION_UUID,
            [child, parent],
            shared_identity_refs=[1, None],
            source_keys=["child-key", "parent-key"],
        )

        tracked_repo.mint.assert_awaited_once_with(entity_type="site", created_by=None)
        assert child.outcome == parent.outcome == "new"
        assert child.tracked_identity_uuid == parent.tracked_identity_uuid == TRACKED_UUID
        assert child.aggregate_id == parent.aggregate_id == 9001
        assert result.binding_count == 2
        calls = binding_repo.create.await_args_list
        assert calls[0].kwargs["source_identity_uuid"] == parent.source_identity_uuid
        assert calls[0].kwargs["method"] == BindingMethod.ALLOCATED
        assert calls[1].kwargs["source_identity_uuid"] == child.source_identity_uuid
        assert calls[1].kwargs["tracked_identity_uuid"] == TRACKED_UUID
        assert calls[1].kwargs["method"] == BindingMethod.MANUAL
        assert calls[1].kwargs["provenance"] == {"shared_with_source_identity": str(parent.source_identity_uuid)}

    @pytest.mark.asyncio
    async def test_group_reuses_one_confirmed_identity_without_minting(self) -> None:
        service, _set_repo, _source_repo, tracked_repo, binding_repo = self._service_with_binding_mocks()
        parent = self._outcome()
        child = self._outcome()
        existing_binding = Binding(
            binding_uuid=uuid4(),
            binding_set_uuid=BINDING_SET_UUID,
            source_identity_uuid=child.source_identity_uuid,
            tracked_identity_uuid=TRACKED_UUID,
            method=BindingMethod.BUSINESS_KEY,
        )
        binding_repo.list_active_bindings.side_effect = [
            [],
            [(existing_binding, BindingSetState.CONFIRMED)],
        ]
        tracked = _make_tracked_identity("materialized")
        tracked.aggregate_id = 4321
        tracked_repo.get.return_value = tracked

        await service.bind(
            SUBMISSION_UUID,
            [parent, child],
            shared_identity_refs=[None, 0],
            source_keys=["parent-key", "child-key"],
        )

        tracked_repo.mint.assert_not_awaited()
        assert parent.outcome == child.outcome == "matched"
        assert parent.tracked_identity_uuid == child.tracked_identity_uuid == TRACKED_UUID
        assert parent.aggregate_id == child.aggregate_id == 4321
        assert binding_repo.create.await_args_list[1].kwargs["method"] == BindingMethod.MANUAL

    @pytest.mark.asyncio
    async def test_different_existing_identities_conflict_before_creating_set(self) -> None:
        service, binding_set_repo, _source_repo, tracked_repo, _binding_repo = self._service_with_binding_mocks()
        parent = self._outcome(outcome="matched", tracked_identity_uuid=TRACKED_UUID)
        child = self._outcome(outcome="matched", tracked_identity_uuid=uuid4())

        with pytest.raises(IdentityBindingConflict, match="parent-key.*child-key"):
            await service.bind(
                SUBMISSION_UUID,
                [parent, child],
                shared_identity_refs=[None, 0],
                source_keys=["parent-key", "child-key"],
            )

        binding_set_repo.create.assert_not_awaited()
        tracked_repo.mint.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_proposed_binding_conflict_names_source_key(self) -> None:
        service, binding_set_repo, _source_repo, tracked_repo, binding_repo = self._service_with_binding_mocks()
        parent = self._outcome()
        child = self._outcome()
        binding_repo.list_active_bindings.side_effect = [
            [],
            [(_make_binding(), BindingSetState.PROPOSED)],
        ]

        with pytest.raises(IdentityBindingConflict, match="child-key"):
            await service.bind(
                SUBMISSION_UUID,
                [parent, child],
                shared_identity_refs=[None, 0],
                source_keys=["parent-key", "child-key"],
            )

        binding_set_repo.create.assert_not_awaited()
        tracked_repo.mint.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_allocation_blocked_by_policy_skips_parent_and_children(self) -> None:
        blocked_policy = _mock_policy(
            side_effect=lambda entity_type: EntityPolicy(
                entity_type=entity_type,
                entity_subtype="shared_metadata",
                accept_uuid=True,
                allow_allocation=False,
                auto_confirm=False,
            )
        )
        service, _set_repo, _source_repo, tracked_repo, binding_repo = self._service_with_binding_mocks(policy=blocked_policy)
        parent = self._outcome()
        child = self._outcome()

        result = await service.bind(
            SUBMISSION_UUID,
            [parent, child],
            shared_identity_refs=[None, 0],
            source_keys=["parent-key", "child-key"],
        )

        tracked_repo.mint.assert_not_awaited()
        binding_repo.create.assert_not_awaited()
        assert result.binding_count == 0
        assert parent.tracked_identity_uuid is child.tracked_identity_uuid is None
        assert parent.outcome == child.outcome == "new"

    @pytest.mark.asyncio
    async def test_batch_without_references_binds_each_outcome_as_before(self) -> None:
        service, _set_repo, _source_repo, tracked_repo, binding_repo = self._service_with_binding_mocks()

        await service.bind(SUBMISSION_UUID, [self._outcome(), self._outcome()])

        assert tracked_repo.mint.await_count == 2
        assert binding_repo.create.await_count == 2
        assert all(call.kwargs["method"] == BindingMethod.ALLOCATED for call in binding_repo.create.await_args_list)

    @pytest.mark.parametrize(
        ("refs", "reason"),
        [
            ([None, 2], "outside the batch"),
            ([None, -1], "outside the batch"),
            ([None, 1], "cannot refer to itself"),
            ([1, 2, None], "also has a shares_identity_with reference"),
        ],
    )
    @pytest.mark.asyncio
    async def test_bind_rejects_invalid_references_before_writing(self, refs: list[int | None], reason: str) -> None:
        service, binding_set_repo, source_repo, _tracked_repo, _binding_repo = self._service_with_binding_mocks()

        with pytest.raises(InvalidSharedIdentityReference, match=reason):
            await service.bind(SUBMISSION_UUID, [self._outcome() for _ in refs], shared_identity_refs=refs)

        source_repo.lock_for_binding.assert_not_awaited()
        binding_set_repo.create.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_members_with_one_source_identity_get_one_binding(self) -> None:
        service, _set_repo, _source_repo, _tracked_repo, binding_repo = self._service_with_binding_mocks()
        parent = self._outcome()
        same_as_parent = parent.model_copy()
        child = self._outcome()
        same_as_child = child.model_copy()

        result = await service.bind(
            SUBMISSION_UUID,
            [parent, same_as_parent, child, same_as_child],
            shared_identity_refs=[None, 0, 0, 0],
        )

        assert [call.kwargs["source_identity_uuid"] for call in binding_repo.create.await_args_list] == [
            parent.source_identity_uuid,
            child.source_identity_uuid,
        ]
        assert result.binding_count == 2
        assert same_as_parent.tracked_identity_uuid == same_as_child.tracked_identity_uuid == TRACKED_UUID

    @pytest.mark.asyncio
    async def test_member_source_bound_to_another_identity_conflicts(self) -> None:
        service, _set_repo, _source_repo, tracked_repo, _binding_repo = self._service_with_binding_mocks()
        first = _make_tracked_identity()
        second = _make_tracked_identity()
        second.tracked_identity_uuid = uuid4()
        tracked_repo.mint.side_effect = [first, second]
        ungrouped = self._outcome()
        parent = self._outcome()
        child = ungrouped.model_copy()

        with pytest.raises(IdentityBindingConflict, match="child-key"):
            await service.bind(
                SUBMISSION_UUID,
                [ungrouped, parent, child],
                shared_identity_refs=[None, None, 1],
                source_keys=["ungrouped-key", "parent-key", "child-key"],
            )

    @pytest.mark.asyncio
    async def test_requests_with_one_source_identity_mint_once_and_get_one_binding(self) -> None:
        service, _set_repo, _source_repo, tracked_repo, binding_repo = self._service_with_binding_mocks()
        first = self._outcome()
        second = first.model_copy()

        result = await service.bind(SUBMISSION_UUID, [first, second])

        tracked_repo.mint.assert_awaited_once()
        binding_repo.create.assert_awaited_once()
        assert result.binding_count == 1
        assert first.tracked_identity_uuid == second.tracked_identity_uuid == TRACKED_UUID
        assert first.aggregate_id == second.aggregate_id == 9001

    @pytest.mark.asyncio
    async def test_parents_with_one_source_identity_share_one_identity_across_both_groups(self) -> None:
        service, _set_repo, _source_repo, tracked_repo, binding_repo = self._service_with_binding_mocks()
        first_parent = self._outcome()
        first_child = self._outcome()
        second_parent = first_parent.model_copy()
        second_child = self._outcome()
        outcomes = [first_parent, first_child, second_parent, second_child]

        result = await service.bind(SUBMISSION_UUID, outcomes, shared_identity_refs=[None, 0, None, 2])

        tracked_repo.mint.assert_awaited_once()
        assert [call.kwargs["source_identity_uuid"] for call in binding_repo.create.await_args_list] == [
            first_parent.source_identity_uuid,
            first_child.source_identity_uuid,
            second_child.source_identity_uuid,
        ]
        assert result.binding_count == 3
        assert {outcome.tracked_identity_uuid for outcome in outcomes} == {TRACKED_UUID}

    @pytest.mark.asyncio
    async def test_new_request_adopts_identity_matched_by_repeated_source_identity(self) -> None:
        service, _set_repo, _source_repo, tracked_repo, binding_repo = self._service_with_binding_mocks()
        new = self._outcome()
        matched = new.model_copy(update={"outcome": "matched", "tracked_identity_uuid": TRACKED_UUID})

        result = await service.bind(SUBMISSION_UUID, [new, matched])

        tracked_repo.mint.assert_not_awaited()
        binding_repo.create.assert_awaited_once()
        assert result.binding_count == 1
        assert new.outcome == "matched"
        assert new.tracked_identity_uuid == TRACKED_UUID

    @pytest.mark.parametrize("refs", [None, [None, None, 0, 1]])
    @pytest.mark.asyncio
    async def test_repeated_source_identity_with_different_identities_conflicts(self, refs: list[int | None] | None) -> None:
        service, binding_set_repo, _source_repo, tracked_repo, _binding_repo = self._service_with_binding_mocks()
        first = self._outcome(outcome="matched", tracked_identity_uuid=TRACKED_UUID)
        second = first.model_copy(update={"tracked_identity_uuid": uuid4()})
        outcomes = [first, second] if refs is None else [first, second, self._outcome(), self._outcome()]
        source_keys = ["first-key", "second-key", "first-child-key", "second-child-key"][: len(outcomes)]

        with pytest.raises(IdentityBindingConflict, match="first-key.*second-key"):
            await service.bind(SUBMISSION_UUID, outcomes, shared_identity_refs=refs, source_keys=source_keys)

        binding_set_repo.create.assert_not_awaited()
        tracked_repo.mint.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_reference_and_source_key_lists_must_match_outcomes(self) -> None:
        service, *_ = self._service_with_binding_mocks()

        with pytest.raises(ValueError, match="shared_identity_refs"):
            await service.bind(SUBMISSION_UUID, [self._outcome()], shared_identity_refs=[None, 0])
        with pytest.raises(ValueError, match="source_keys"):
            await service.bind(SUBMISSION_UUID, [self._outcome()], source_keys=[])


# ---------------------------------------------------------------------------
# confirm_binding_set
# ---------------------------------------------------------------------------


class TestConfirmBindingSet:
    @pytest.fixture(autouse=True)
    def _mock_transaction(self, monkeypatch) -> None:
        _patch_no_transaction(monkeypatch)

    @pytest.mark.asyncio
    async def test_confirm_transitions_proposed_set(self) -> None:
        confirmed_set = _make_binding_set("confirmed")
        binding_set_repo = AsyncMock()
        binding_set_repo.get_for_update.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = confirmed_set

        service: IdentityService = _make_service(binding_set_repo=binding_set_repo)
        result: BindingSet | None = await service.confirm_binding_set(BINDING_SET_UUID)

        binding_set_repo.get_for_update.assert_awaited_once_with(BINDING_SET_UUID)
        binding_set_repo.transition.assert_awaited_once_with(BINDING_SET_UUID, BindingSetState.CONFIRMED)
        assert result is confirmed_set

    @pytest.mark.asyncio
    async def test_confirm_returns_confirmed_set_without_transition(self) -> None:
        confirmed_set = _make_binding_set("confirmed")
        binding_set_repo = AsyncMock()
        binding_set_repo.get_for_update.return_value = confirmed_set

        service: IdentityService = _make_service(binding_set_repo=binding_set_repo)
        result: BindingSet | None = await service.confirm_binding_set(BINDING_SET_UUID)

        assert result is confirmed_set
        binding_set_repo.transition.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("state", ["rejected", "superseded", "invalidated"])
    async def test_confirm_conflicts_for_other_states(self, state: str) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.get_for_update.return_value = _make_binding_set(state)

        service: IdentityService = _make_service(binding_set_repo=binding_set_repo)
        with pytest.raises(BindingSetStateConflict, match=f"{BINDING_SET_UUID} is {state} and cannot be confirmed"):
            await service.confirm_binding_set(BINDING_SET_UUID)

        binding_set_repo.transition.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_confirm_returns_none_when_not_found(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.get_for_update.return_value = None

        service: IdentityService = _make_service(binding_set_repo=binding_set_repo)
        result: BindingSet | None = await service.confirm_binding_set(BINDING_SET_UUID)

        assert result is None
        binding_set_repo.transition.assert_not_awaited()


# ---------------------------------------------------------------------------
# reject_binding_set
# ---------------------------------------------------------------------------


class TestRejectBindingSet:
    @pytest.fixture(autouse=True)
    def _mock_transaction(self, monkeypatch) -> None:
        _patch_no_transaction(monkeypatch)

    @pytest.mark.asyncio
    async def test_reject_transitions_proposed_set_and_invalidates_minted_identities(self) -> None:
        rejected_set = _make_binding_set("rejected")
        binding_set_repo = AsyncMock()
        binding_set_repo.get_for_update.return_value = _make_binding_set("proposed")
        binding_set_repo.transition.return_value = rejected_set
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.invalidate_minted_by_set.return_value = 2

        service = _make_service(binding_set_repo=binding_set_repo, tracked_identity_repo=tracked_identity_repo)
        result = await service.reject_binding_set(BINDING_SET_UUID)

        assert result is rejected_set
        binding_set_repo.get_for_update.assert_awaited_once_with(BINDING_SET_UUID)
        binding_set_repo.transition.assert_awaited_once_with(BINDING_SET_UUID, BindingSetState.REJECTED)
        tracked_identity_repo.invalidate_minted_by_set.assert_awaited_once_with(BINDING_SET_UUID)

    @pytest.mark.asyncio
    async def test_reject_returns_none_when_not_found(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.get_for_update.return_value = None
        tracked_identity_repo = AsyncMock()

        service = _make_service(binding_set_repo=binding_set_repo, tracked_identity_repo=tracked_identity_repo)
        result = await service.reject_binding_set(BINDING_SET_UUID)

        assert result is None
        binding_set_repo.transition.assert_not_awaited()
        tracked_identity_repo.invalidate_minted_by_set.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_reject_returns_rejected_set_unchanged(self) -> None:
        rejected_set = _make_binding_set("rejected")
        binding_set_repo = AsyncMock()
        binding_set_repo.get_for_update.return_value = rejected_set
        tracked_identity_repo = AsyncMock()

        service = _make_service(binding_set_repo=binding_set_repo, tracked_identity_repo=tracked_identity_repo)
        result = await service.reject_binding_set(BINDING_SET_UUID)

        assert result is rejected_set
        binding_set_repo.transition.assert_not_awaited()
        tracked_identity_repo.invalidate_minted_by_set.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("state", ["confirmed", "superseded", "invalidated"])
    async def test_reject_conflicts_for_other_states(self, state: str) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.get_for_update.return_value = _make_binding_set(state)
        tracked_identity_repo = AsyncMock()

        service = _make_service(binding_set_repo=binding_set_repo, tracked_identity_repo=tracked_identity_repo)
        with pytest.raises(BindingSetStateConflict, match=f"{BINDING_SET_UUID} is {state} and cannot be rejected"):
            await service.reject_binding_set(BINDING_SET_UUID)

        binding_set_repo.transition.assert_not_awaited()
        tracked_identity_repo.invalidate_minted_by_set.assert_not_awaited()


# ---------------------------------------------------------------------------
# associate_change_request
# ---------------------------------------------------------------------------


class TestAssociateChangeRequest:
    @pytest.mark.asyncio
    async def test_associates_cr_name(self) -> None:
        updated_set = _make_binding_set("confirmed")
        updated_set = BindingSet(**{**updated_set.model_dump(), "change_request_name": "2026-04-04-add-site"})
        binding_set_repo = AsyncMock()
        binding_set_repo.associate_change_request.return_value = updated_set

        service: IdentityService = _make_service(binding_set_repo=binding_set_repo)
        result: BindingSet | None = await service.associate_change_request(BINDING_SET_UUID, "2026-04-04-add-site")

        binding_set_repo.associate_change_request.assert_called_once_with(BINDING_SET_UUID, "2026-04-04-add-site")
        assert result is not None
        assert result.change_request_name == "2026-04-04-add-site"

    @pytest.mark.asyncio
    async def test_returns_none_when_not_found_or_not_confirmed(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.associate_change_request.return_value = None

        service: IdentityService = _make_service(binding_set_repo=binding_set_repo)
        result: BindingSet | None = await service.associate_change_request(BINDING_SET_UUID, "some-cr")

        assert result is None


# ---------------------------------------------------------------------------
# detect_change
# ---------------------------------------------------------------------------


class TestDetectChange:
    def _request(self, content_hash: str = "abc123") -> ChangeDetectionRequest:
        return ChangeDetectionRequest(
            tracked_identity_uuid=TRACKED_UUID,
            content_hash=content_hash,
        )

    @pytest.mark.asyncio
    async def test_insert_when_no_prior_hash(self) -> None:
        tracked = _make_tracked_identity()
        tracked.content_hash = None

        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.get.return_value = tracked

        service: IdentityService = _make_service(tracked_identity_repo=tracked_identity_repo)
        result: ChangeDetectionResult = await service.detect_change(self._request("abc123"))

        assert result.outcome == ChangeOutcome.INSERT
        assert result.previous_hash is None
        tracked_identity_repo.update_content_hash.assert_called_once_with(TRACKED_UUID, "abc123")

    @pytest.mark.asyncio
    async def test_skip_when_hash_unchanged(self) -> None:
        tracked = _make_tracked_identity()
        tracked.content_hash = "abc123"

        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.get.return_value = tracked

        service: IdentityService = _make_service(tracked_identity_repo=tracked_identity_repo)
        result: ChangeDetectionResult = await service.detect_change(self._request("abc123"))

        assert result.outcome == ChangeOutcome.SKIP
        assert result.previous_hash == "abc123"
        tracked_identity_repo.update_content_hash.assert_not_called()

    @pytest.mark.asyncio
    async def test_update_when_hash_differs(self) -> None:
        tracked = _make_tracked_identity()
        tracked.content_hash = "old_hash"

        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.get.return_value = tracked

        service: IdentityService = _make_service(tracked_identity_repo=tracked_identity_repo)
        result: ChangeDetectionResult = await service.detect_change(self._request("new_hash"))

        assert result.outcome == ChangeOutcome.UPDATE
        assert result.previous_hash == "old_hash"
        tracked_identity_repo.update_content_hash.assert_called_once_with(TRACKED_UUID, "new_hash")

    @pytest.mark.asyncio
    async def test_raises_when_tracked_identity_not_found(self) -> None:
        tracked_identity_repo = AsyncMock()
        tracked_identity_repo.get.return_value = None

        service: IdentityService = _make_service(tracked_identity_repo=tracked_identity_repo)
        with pytest.raises(LookupError, match=str(TRACKED_UUID)):
            await service.detect_change(self._request("abc123"))


# ---------------------------------------------------------------------------
# get_binding_set
# ---------------------------------------------------------------------------


class TestGetBindingSet:
    @pytest.mark.asyncio
    async def test_returns_none_when_not_found(self) -> None:
        binding_set_repo = AsyncMock()
        binding_set_repo.get.return_value = None

        service: IdentityService = _make_service(binding_set_repo=binding_set_repo)
        result: BindingSetResponse | None = await service.get_binding_set(BINDING_SET_UUID)

        assert result is None

    @pytest.mark.asyncio
    async def test_returns_response_with_binding_count(self) -> None:
        bs = _make_binding_set("confirmed")
        binding_set_repo = AsyncMock()
        binding_set_repo.get.return_value = bs

        binding_repo = AsyncMock()
        binding_repo.list_by_set.return_value = [_make_binding(), _make_binding()]

        service: IdentityService = _make_service(binding_set_repo=binding_set_repo, binding_repo=binding_repo)
        result: BindingSetResponse | None = await service.get_binding_set(BINDING_SET_UUID)

        assert result is not None
        assert result.binding_count == 2
        assert result.lifecycle_state == BindingSetState.CONFIRMED
