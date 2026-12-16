"""SIMS Identity Service — core operations.

Orchestrates the four operations from DESIGN.md § Core Operations:

  1. resolve_identity  — upsert Source Identity, check for existing Binding
  2. bind              — create Binding Set, mint Tracked Identities, create Bindings
  3. confirm_binding_set — transition proposed → confirmed
  4. associate_change_request — link confirmed set to a Sqitch CR name
  5. detect_change     — opaque content-hash comparison (FR-24)

Provider-scope business-key contracts (``register_scope_contracts``,
``require_registered_contracts``) are checked before identity work runs for a
``provider://`` scope.

All repository and policy dependencies are injected via the constructor,
making the service fully unit-testable without a live database.

Usage example::

    service = IdentityService()                              # default repos + policy
    scope = await service.get_or_create_scope("sead://reconciliation")

    outcome = await service.resolve_identity(
        scope.scope_uuid,
        ResolutionRequest(
            entity_type="site",
            primary_signal=IdentitySignal(identity_type=IdentityType.BUSINESS_KEY, identity_value="ABC-001"),
        ),
    )
    bsr = await service.bind(submission_uuid=..., outcomes=[outcome])
    # bsr.lifecycle_state == BindingSetState.CONFIRMED  (auto-confirmed for provider-owned)
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from uuid import UUID

from loguru import logger

from src.configuration import get_identity_connection
from src.identity.contracts import (
    IdentityContractConflict,
    IdentityContractRequired,
    is_provider_scope,
    require_provider_scope,
)
from src.identity.models import (
    Binding,
    BindingSet,
    BindingSetResponse,
    ChangeDetectionRequest,
    ChangeDetectionResult,
    EntityContractConflict,
    EntityContractDeclaration,
    EntityContractState,
    EntityKeyContract,
    IdentitySignal,
    ResolutionOutcome,
    ResolutionRequest,
    ResolveBatchRecord,
    ResolveBatchResult,
    ScopeContractRegistration,
    SourceIdentity,
    SourceScope,
    Submission,
    TrackedIdentity,
)
from src.identity.policy import EntityPolicy, IdentityPolicy
from src.identity.repository import (
    BindingRepository,
    BindingSetRepository,
    RepositoryError,
    ResolveBatchRepository,
    ScopeEntityContractRepository,
    SourceIdentityRepository,
    SourceScopeRepository,
    SubmissionRepository,
    TrackedIdentityRepository,
)
from src.identity.types import (
    BindingMethod,
    BindingSetState,
    ChangeOutcome,
    IdentityType,
    TrackedIdentityState,
)


class IdentityBindingConflict(ValueError):
    """Raised when a resolution conflicts with an active identity binding."""


class IdentityBatchConflict(ValueError):
    """Raised when a scoped run key is reused with a different payload."""


class BindingSetStateConflict(ValueError):
    """Raised when a binding set is in a state that does not allow the requested operation."""


class InvalidSharedIdentityReference(ValueError):
    """Raised when a same-batch identity reference is invalid."""


def _invalid_shared_identity_reference(
    position: int,
    source_label: str,
    reason: str,
) -> InvalidSharedIdentityReference:
    """Return a reference error that names the request position and source."""
    return InvalidSharedIdentityReference(f"Request at position {position} with {source_label} has invalid shares_identity_with: {reason}")


def _check_shared_identity_references(
    refs: Sequence[int | None],
    entity_types: Sequence[str],
    approved_aggregate_ids: Sequence[int | None],
    source_labels: Sequence[str],
) -> None:
    """Raise InvalidSharedIdentityReference for the first reference that breaks a grouping rule.

    All arguments are lists with one item per batch position.
    """
    for position, parent_position in enumerate(refs):
        if parent_position is None:
            continue
        if parent_position < 0 or parent_position >= len(refs):
            reason = f"position {parent_position} is outside the batch"
        elif parent_position == position:
            reason = "a request cannot refer to itself"
        elif approved_aggregate_ids[position] is not None:
            reason = "a request with shares_identity_with cannot also set approved_aggregate_id"
        elif refs[parent_position] is not None:
            reason = f"position {parent_position} also has a shares_identity_with reference"
        elif entity_types[position] != entity_types[parent_position]:
            reason = f"entity type '{entity_types[position]}' does not match position {parent_position}"
        else:
            continue
        raise _invalid_shared_identity_reference(position, source_labels[position], reason)


def validate_shared_identity_references(requests: Sequence[ResolutionRequest]) -> None:
    """Validate references between requests in one identity-resolution batch."""
    _check_shared_identity_references(
        refs=[request.shares_identity_with for request in requests],
        entity_types=[request.entity_type for request in requests],
        approved_aggregate_ids=[request.approved_aggregate_id for request in requests],
        source_labels=[f"source key '{request.primary_signal.identity_value}'" for request in requests],
    )


def _group_repeated_source_identities(
    outcomes: Sequence[ResolutionOutcome],
    refs: Sequence[int | None],
) -> list[int | None]:
    """Return references that also group requests resolving to one source identity.

    Among requests without a reference, each later request for a source identity
    refers to the first one, and its group members are moved to that first
    request. Members that already have a reference are not matched by their own
    source identity. ``refs`` must already be valid; it is not modified.
    """
    first_positions: dict[UUID, int] = {}
    repeated: dict[int, int] = {}
    for position, (outcome, ref) in enumerate(zip(outcomes, refs)):
        if ref is None:
            first_position = first_positions.setdefault(outcome.source_identity_uuid, position)
            if first_position != position:
                repeated[position] = first_position
    return [repeated.get(position) if ref is None else repeated.get(ref, ref) for position, ref in enumerate(refs)]


class IdentityService:  # pylint: disable=too-many-instance-attributes
    """Core SIMS service.

    All arguments are optional: if omitted, fresh repository/policy instances
    are created using the project defaults. Pass explicit instances in tests
    to keep tests hermetic.

    Parameters
    ----------
    scope_repo, submission_repo, source_identity_repo,
    tracked_identity_repo, binding_set_repo, binding_repo:
        Repository instances. Default to their own constructors.
    contract_repo:
        Repository for provider-scope business-key contracts.
    policy:
        Identity policy engine. Defaults to ``IdentityPolicy()`` which
        reads ``config/identity_policy.yml``.
    """

    def __init__(
        self,
        scope_repo: SourceScopeRepository | None = None,
        submission_repo: SubmissionRepository | None = None,
        source_identity_repo: SourceIdentityRepository | None = None,
        tracked_identity_repo: TrackedIdentityRepository | None = None,
        binding_set_repo: BindingSetRepository | None = None,
        binding_repo: BindingRepository | None = None,
        resolve_batch_repo: ResolveBatchRepository | None = None,
        contract_repo: ScopeEntityContractRepository | None = None,
        policy: IdentityPolicy | None = None,
    ) -> None:
        self.scope_repo: SourceScopeRepository = scope_repo or SourceScopeRepository()
        self.submission_repo: SubmissionRepository = submission_repo or SubmissionRepository()
        self.source_identity_repo: SourceIdentityRepository = source_identity_repo or SourceIdentityRepository()
        self.tracked_identity_repo: TrackedIdentityRepository = tracked_identity_repo or TrackedIdentityRepository()
        self.binding_set_repo: BindingSetRepository = binding_set_repo or BindingSetRepository()
        self.binding_repo: BindingRepository = binding_repo or BindingRepository()
        self.resolve_batch_repo: ResolveBatchRepository = resolve_batch_repo or ResolveBatchRepository()
        self.contract_repo: ScopeEntityContractRepository = contract_repo or ScopeEntityContractRepository()
        self.policy: IdentityPolicy = policy or IdentityPolicy()

    # ------------------------------------------------------------------
    # Scope helpers
    # ------------------------------------------------------------------

    async def get_or_create_scope(
        self,
        scope_name: str,
        description: str | None = None,
        created_by: str | None = None,
    ) -> SourceScope:
        """Return the named scope, creating it if it does not exist."""
        existing: SourceScope | None = await self.scope_repo.get_by_name(scope_name)
        if existing:
            return existing
        created: SourceScope = await self.scope_repo.create(scope_name, description=description, created_by=created_by)
        logger.info(f"Using scope '{scope_name}' ({created.scope_uuid})")
        return created

    # ------------------------------------------------------------------
    # Provider-scope business-key contracts
    # ------------------------------------------------------------------

    async def register_scope_contracts(
        self,
        scope_name: str,
        entities: Sequence[EntityContractDeclaration],
        created_by: str | None = None,
    ) -> ScopeContractRegistration:
        """Register the ordered business-key lists of one provider scope.

        Missing scope and contract rows are created in one transaction. An
        identical ordered key list is accepted and reported as ``existing``. A
        different ordered list raises ``IdentityContractConflict`` before any
        row is written, so a conflicting call never leaves partial contracts.

        Raises
        ------
        ValueError:
            The scope is not a provider scope, or one entity type appears twice
            in the request.
        IdentityContractConflict:
            A submitted key list differs from the registered key list.
        """
        normalized_scope_name: str = require_provider_scope(scope_name)
        declarations: list[EntityContractDeclaration] = _unique_declarations(entities)

        async with get_identity_connection():
            scope: SourceScope = await self.get_or_create_scope(normalized_scope_name, created_by=created_by)
            await self.contract_repo.lock_scope(scope.scope_uuid)

            registered: dict[str, list[str]] = {
                contract.entity_type: list(contract.business_keys) for contract in await self.contract_repo.list_by_scope(scope.scope_uuid)
            }

            conflicts: list[EntityContractConflict] = [
                EntityContractConflict(
                    entity_type=declaration.entity_type,
                    registered=registered[declaration.entity_type],
                    submitted=list(declaration.business_keys),
                )
                for declaration in declarations
                if declaration.entity_type in registered and registered[declaration.entity_type] != list(declaration.business_keys)
            ]
            if conflicts:
                raise IdentityContractConflict(normalized_scope_name, conflicts)

            states: list[EntityContractState] = []
            for declaration in declarations:
                if declaration.entity_type in registered:
                    states.append(
                        EntityContractState(
                            entity_type=declaration.entity_type,
                            business_keys=registered[declaration.entity_type],
                            state="existing",
                        )
                    )
                    continue
                created: EntityKeyContract = await self.contract_repo.create(
                    scope_uuid=scope.scope_uuid,
                    entity_type=declaration.entity_type,
                    business_keys=list(declaration.business_keys),
                    created_by=created_by,
                )
                states.append(
                    EntityContractState(
                        entity_type=created.entity_type,
                        business_keys=list(created.business_keys),
                        state="created",
                    )
                )

        created_count: int = sum(1 for state in states if state.state == "created")
        logger.info(
            f"Registered contracts for scope '{normalized_scope_name}': "
            f"{created_count} created, {len(states) - created_count} unchanged"
        )
        return ScopeContractRegistration(
            scope_name=normalized_scope_name,
            scope_uuid=scope.scope_uuid,
            entities=states,
        )

    async def list_scope_contracts(self, scope_name: str) -> list[EntityKeyContract]:
        """Return the registered contracts for one scope name."""
        return await self.contract_repo.list_by_scope_name(scope_name.strip())

    async def require_registered_contracts(self, scope_name: str, entity_types: Sequence[str]) -> None:
        """Require a registered contract for each entity type in a provider scope.

        Internal scopes are not checked. For a provider scope, every requested
        entity type must have a registered contract, so a caller cannot send
        identity work before registering one.
        """
        if not is_provider_scope(scope_name):
            return
        registered_types = {contract.entity_type for contract in await self.contract_repo.list_by_scope_name(scope_name.strip())}
        missing: list[str] = [entity_type for entity_type in dict.fromkeys(entity_types) if entity_type not in registered_types]
        if missing:
            raise IdentityContractRequired(scope_name.strip(), missing)

    # ------------------------------------------------------------------
    # Operation 1 — Resolve Identity
    # ------------------------------------------------------------------

    async def resolve_identity(
        self,
        scope_uuid: UUID,
        request: ResolutionRequest,
        submission_uuid: UUID | None = None,
        created_by: str | None = None,
    ) -> ResolutionOutcome:
        """Resolve one domain entity within a Source Scope.

        Steps:
        1. Upsert the Source Identity (idempotent per uniqueness key).
        2. Link it to the Submission, if provided.
        3. Check for an existing confirmed Binding.
        4. Return ``outcome='matched'`` with the Tracked Identity UUID, or
           ``outcome='new'`` (allocation deferred to the Bind step).

        Implements FR-12 and FR-13 (idempotency).
        """
        if request.approved_aggregate_id is not None and request.entity_type not in self.policy.known_entity_types():
            raise IdentityBindingConflict(f"Approved aggregate-ID binding is not configured for entity type '{request.entity_type}'")

        # 1. Upsert Source Identity — pass all signals as keys
        all_signals: list[IdentitySignal] = [request.primary_signal, *request.additional_signals]
        source_identity: SourceIdentity = await self.source_identity_repo.create_or_get(
            scope_uuid=scope_uuid,
            entity_type=request.entity_type,
            keys=[(sig.identity_type.value, sig.identity_value) for sig in all_signals],
            created_by=created_by,
        )

        # 2. Link to submission
        if submission_uuid is not None:
            await self.source_identity_repo.link_to_submission(submission_uuid, source_identity.source_identity_uuid)

        active_bindings = await self.binding_repo.list_active_bindings(source_identity.source_identity_uuid)
        proposed = next((binding for binding, state in active_bindings if state == BindingSetState.PROPOSED), None)
        if proposed is not None:
            raise IdentityBindingConflict(
                f"Source identity {source_identity.source_identity_uuid} with source key "
                f"'{request.primary_signal.identity_value}' has an unresolved proposed binding "
                f"in binding set {proposed.binding_set_uuid}"
            )

        # 3. Check for an existing confirmed binding
        existing: tuple[Binding, BindingSetState] | None = await self.binding_repo.find_confirmed_binding(
            source_identity.source_identity_uuid
        )
        if existing is not None:
            binding, _ = existing
            tracked_identity: TrackedIdentity | None = await self.tracked_identity_repo.get(binding.tracked_identity_uuid)
            if request.approved_aggregate_id is not None and (
                tracked_identity is None
                or tracked_identity.entity_type != request.entity_type
                or tracked_identity.aggregate_id != request.approved_aggregate_id
            ):
                raise IdentityBindingConflict(
                    f"Source identity is already bound to a different {request.entity_type} identity; "
                    f"approved aggregate ID {request.approved_aggregate_id} cannot be applied"
                )
            logger.debug(
                f"resolve_identity: matched existing binding "
                f"source={source_identity.source_identity_uuid} → tracked={binding.tracked_identity_uuid}"
            )
            return ResolutionOutcome(
                source_identity_uuid=source_identity.source_identity_uuid,
                entity_type=request.entity_type,
                outcome="matched",
                tracked_identity_uuid=binding.tracked_identity_uuid,
                aggregate_id=tracked_identity.aggregate_id if tracked_identity is not None else None,
            )

        if request.approved_aggregate_id is not None:
            try:
                tracked_identity = await self.tracked_identity_repo.find_by_aggregate_id(
                    request.entity_type,
                    request.approved_aggregate_id,
                )
            except RepositoryError as exc:
                raise IdentityBindingConflict(str(exc)) from exc
            if (
                tracked_identity is None
                or tracked_identity.entity_type != request.entity_type
                or tracked_identity.aggregate_id != request.approved_aggregate_id
            ):
                raise IdentityBindingConflict(
                    f"No SIMS {request.entity_type} tracked identity exists for approved aggregate ID "
                    f"{request.approved_aggregate_id}; refusing to allocate a replacement"
                )
            return ResolutionOutcome(
                source_identity_uuid=source_identity.source_identity_uuid,
                entity_type=request.entity_type,
                outcome="matched",
                tracked_identity_uuid=tracked_identity.tracked_identity_uuid,
                aggregate_id=tracked_identity.aggregate_id,
            )

        # 4. No existing binding — allocation deferred
        logger.debug(f"resolve_identity: no existing binding for source={source_identity.source_identity_uuid}, outcome=new")
        return ResolutionOutcome(
            source_identity_uuid=source_identity.source_identity_uuid,
            entity_type=request.entity_type,
            outcome="new",
            tracked_identity_uuid=None,
            aggregate_id=None,
        )

    # ------------------------------------------------------------------
    # Operation 2 — Bind
    # ------------------------------------------------------------------

    async def bind(
        self,
        submission_uuid: UUID | None,
        outcomes: list[ResolutionOutcome],
        created_by: str | None = None,
        approved_aggregate_ids: list[int | None] | None = None,
        shared_identity_refs: list[int | None] | None = None,
        source_keys: list[str] | None = None,
    ) -> BindingSetResponse:
        """Create a Binding Set from resolution outcomes and apply policy.

        Locks source identities and applies bindings in one transaction. A stale
        ``new`` outcome reuses a confirmed binding; an unresolved proposed
        binding raises IdentityBindingConflict before allocation.

        For each outcome:
        - ``matched``: creates a Binding to the existing Tracked Identity.
        - ``new``: mints a Tracked Identity if no active binding exists and policy allows.

        ``shared_identity_refs`` follows the same rules as
        ``ResolutionRequest.shares_identity_with``; an invalid reference raises
        InvalidSharedIdentityReference before anything is written. Requests without
        a reference that resolve to one source identity are handled as one group.
        A group member whose source identity is already bound to the group's
        identity in this set gets no second Binding. If that source identity is
        bound to a different identity, IdentityBindingConflict is raised.

        Auto-confirms the Binding Set if *all* entity types in the batch have
        ``auto_confirm=True`` in the identity policy (D6 — provider-owned entities).

        Returns the BindingSetResponse including the final lifecycle state.
        """
        if not outcomes:
            raise ValueError("bind() requires at least one ResolutionOutcome")
        if approved_aggregate_ids is not None and len(approved_aggregate_ids) != len(outcomes):
            raise ValueError("approved_aggregate_ids must correspond to each resolution outcome")
        if shared_identity_refs is not None and len(shared_identity_refs) != len(outcomes):
            raise ValueError("shared_identity_refs must correspond to each resolution outcome")
        if source_keys is not None and len(source_keys) != len(outcomes):
            raise ValueError("source_keys must correspond to each resolution outcome")
        if shared_identity_refs is not None:
            _check_shared_identity_references(
                refs=shared_identity_refs,
                entity_types=[outcome.entity_type for outcome in outcomes],
                approved_aggregate_ids=approved_aggregate_ids or [None] * len(outcomes),
                source_labels=(
                    [f"source key '{key}'" for key in source_keys]
                    if source_keys is not None
                    else [f"source identity {outcome.source_identity_uuid}" for outcome in outcomes]
                ),
            )

        async with get_identity_connection():
            source_ids = [outcome.source_identity_uuid for outcome in outcomes]
            await self.source_identity_repo.lock_for_binding(source_ids)
            if approved_aggregate_ids is not None:
                for outcome, approved_aggregate_id in zip(outcomes, approved_aggregate_ids):
                    if approved_aggregate_id is not None:
                        await self._lock_materialized_approved_identity(
                            outcome.entity_type,
                            approved_aggregate_id,
                            outcome.tracked_identity_uuid,
                        )
            await self._reuse_confirmed_bindings(outcomes, source_keys=source_keys)
            shared_groups = await self._bind_shared_identity_groups(
                outcomes,
                shared_identity_refs=_group_repeated_source_identities(outcomes, shared_identity_refs or [None] * len(outcomes)),
                source_keys=source_keys,
            )

            # Keep set creation, identity allocation, binding, and confirmation atomic.
            binding_set: BindingSet = await self.binding_set_repo.create(submission_uuid=submission_uuid, created_by=created_by)
            bindings: list[Binding] = []
            # Source identities bound in this set; a set holds at most one Binding per source identity.
            bound_sources: dict[UUID, UUID | None] = {}

            child_positions = {position for members in shared_groups.values() for position in members[1:]}
            for position, outcome in enumerate(outcomes):
                if position in child_positions:
                    continue
                ep: EntityPolicy = self.policy.get_entity_policy(outcome.entity_type)
                binding: Binding | None = await self._bind_single(outcome, binding_set.binding_set_uuid, ep, created_by)
                if binding is not None:
                    bindings.append(binding)
                    bound_sources[outcome.source_identity_uuid] = outcome.tracked_identity_uuid

            for parent_position, member_positions in shared_groups.items():
                parent = outcomes[parent_position]
                for child_position in member_positions[1:]:
                    child = outcomes[child_position]
                    child.outcome = parent.outcome
                    child.tracked_identity_uuid = parent.tracked_identity_uuid
                    child.aggregate_id = parent.aggregate_id
                    if parent.tracked_identity_uuid is None:
                        continue
                    if child.source_identity_uuid in bound_sources:
                        if bound_sources[child.source_identity_uuid] != parent.tracked_identity_uuid:
                            source_key = f" with source key '{source_keys[child_position]}'" if source_keys is not None else ""
                            raise IdentityBindingConflict(
                                f"Source identity {child.source_identity_uuid}{source_key} would be bound to two different identities"
                            )
                        continue
                    binding = await self.binding_repo.create(
                        binding_set_uuid=binding_set.binding_set_uuid,
                        source_identity_uuid=child.source_identity_uuid,
                        tracked_identity_uuid=parent.tracked_identity_uuid,
                        method=BindingMethod.MANUAL,
                        provenance={"shared_with_source_identity": str(parent.source_identity_uuid)},
                        created_by=created_by,
                    )
                    bindings.append(binding)
                    bound_sources[child.source_identity_uuid] = parent.tracked_identity_uuid

            should_auto_confirm = all(self.policy.get_entity_policy(o.entity_type).auto_confirm for o in outcomes)
            if should_auto_confirm:
                binding_set = await self.binding_set_repo.transition(
                    binding_set.binding_set_uuid, BindingSetState.CONFIRMED
                )  # type: ignore[assignment]
                logger.info(f"Binding set {binding_set.binding_set_uuid} auto-confirmed ({len(bindings)} bindings)")
            else:
                logger.info(f"Binding set {binding_set.binding_set_uuid} remains proposed — awaiting manual confirmation")

            return _to_binding_set_response(binding_set, binding_count=len(bindings))

    async def _lock_materialized_approved_identity(
        self,
        entity_type: str,
        aggregate_id: int,
        tracked_identity_uuid: UUID | None = None,
    ) -> TrackedIdentity:
        """Require and lock a materialized approved identity in the current transaction."""
        if tracked_identity_uuid is None:
            try:
                identity = await self.tracked_identity_repo.find_by_aggregate_id(entity_type, aggregate_id)
            except RepositoryError as exc:
                raise IdentityBindingConflict(str(exc)) from exc
            if identity is None:
                raise IdentityBindingConflict(f"No SIMS {entity_type} tracked identity exists for approved aggregate ID {aggregate_id}")
            tracked_identity_uuid = identity.tracked_identity_uuid

        try:
            identity = await self.tracked_identity_repo.lock_for_binding(tracked_identity_uuid, entity_type, aggregate_id)
        except RepositoryError as exc:
            raise IdentityBindingConflict(str(exc)) from exc

        if identity is None:
            raise IdentityBindingConflict(f"No SIMS {entity_type} tracked identity exists for approved aggregate ID {aggregate_id}")
        if identity.lifecycle_state != TrackedIdentityState.MATERIALIZED:
            raise IdentityBindingConflict(
                f"Approved {entity_type} aggregate ID {aggregate_id} must be materialized before it can be bound "
                f"(current state: {identity.lifecycle_state.value})"
            )
        return identity

    async def _reuse_confirmed_bindings(
        self,
        outcomes: list[ResolutionOutcome],
        source_keys: list[str] | None = None,
    ) -> None:
        """Reject unresolved proposals and reuse confirmed identities for stale outcomes."""
        checked: dict[UUID, list[tuple[Binding, BindingSetState]]] = {}
        for position, outcome in enumerate(outcomes):
            source_key = source_keys[position] if source_keys is not None else None
            source_key_context = f" with source key '{source_key}'" if source_key is not None else ""
            if outcome.source_identity_uuid not in checked:
                checked[outcome.source_identity_uuid] = await self.binding_repo.list_active_bindings(outcome.source_identity_uuid)
            active = checked[outcome.source_identity_uuid]
            proposed = next((binding for binding, state in active if state == BindingSetState.PROPOSED), None)
            if proposed is not None:
                raise IdentityBindingConflict(
                    f"Source identity {outcome.source_identity_uuid}{source_key_context} has an unresolved proposed binding "
                    f"in binding set {proposed.binding_set_uuid}"
                )

            confirmed = [binding for binding, state in active if state == BindingSetState.CONFIRMED]
            tracked_uuids = {binding.tracked_identity_uuid for binding in confirmed}
            if len(tracked_uuids) > 1:
                raise IdentityBindingConflict(f"Source identity {outcome.source_identity_uuid} has conflicting confirmed bindings")
            if not confirmed:
                continue

            tracked_uuid = next(iter(tracked_uuids))
            if outcome.outcome == "matched" and outcome.tracked_identity_uuid != tracked_uuid:
                raise IdentityBindingConflict(
                    f"Resolution for source identity {outcome.source_identity_uuid} conflicts with its confirmed binding"
                )
            tracked = await self.tracked_identity_repo.get(tracked_uuid)
            if tracked is None:
                raise IdentityBindingConflict(
                    f"Confirmed binding for source identity {outcome.source_identity_uuid} references a missing tracked identity"
                )
            outcome.outcome = "matched"
            outcome.tracked_identity_uuid = tracked_uuid
            outcome.aggregate_id = tracked.aggregate_id

    async def _bind_shared_identity_groups(
        self,
        outcomes: list[ResolutionOutcome],
        shared_identity_refs: list[int | None],
        source_keys: list[str] | None,
    ) -> dict[int, list[int]]:
        """Set the shared identity for each group and return parent-to-member positions."""
        groups: dict[int, list[int]] = {}
        for child_position, parent_position in enumerate(shared_identity_refs):
            if parent_position is not None:
                groups.setdefault(parent_position, [parent_position]).append(child_position)

        def member_labels(positions: list[int]) -> str:
            if source_keys is not None:
                labels = [f"'{source_keys[position]}'" for position in positions]
            else:
                labels = [str(outcomes[position].source_identity_uuid) for position in positions]
            return ", ".join(labels)

        for parent_position, member_positions in groups.items():
            member_keys = member_labels(member_positions)
            matched_outcomes = [outcomes[position] for position in member_positions if outcomes[position].outcome == "matched"]
            tracked_uuids: set[UUID] = set()
            for outcome in matched_outcomes:
                if outcome.tracked_identity_uuid is None:
                    raise IdentityBindingConflict(
                        f"Shared identity group for entity type '{outcomes[parent_position].entity_type}' "
                        f"has a matched member without a tracked identity; group members: {member_keys}"
                    )
                tracked_uuids.add(outcome.tracked_identity_uuid)

            if len(tracked_uuids) > 1:
                raise IdentityBindingConflict(
                    f"Shared identity group for entity type '{outcomes[parent_position].entity_type}' "
                    f"has conflicting existing identities; group members: {member_keys}"
                )
            if not tracked_uuids:
                continue

            tracked_uuid = next(iter(tracked_uuids))
            tracked = await self.tracked_identity_repo.get(tracked_uuid)
            if tracked is None:
                raise IdentityBindingConflict(
                    f"Shared identity group for entity type '{outcomes[parent_position].entity_type}' "
                    f"references missing tracked identity {tracked_uuid}; group members: {member_keys}"
                )
            for position in member_positions:
                outcome = outcomes[position]
                outcome.outcome = "matched"
                outcome.tracked_identity_uuid = tracked_uuid
                outcome.aggregate_id = tracked.aggregate_id

        return groups

    async def _bind_single(
        self,
        outcome: ResolutionOutcome,
        binding_set_uuid: UUID,
        ep: EntityPolicy,
        created_by: str | None,
    ) -> Binding | None:
        """Create one Binding within a set for a single ResolutionOutcome."""
        if outcome.outcome == "matched":
            assert outcome.tracked_identity_uuid is not None
            # Determine binding method from how the source identity was constructed
            source: SourceIdentity | None = await self.source_identity_repo.get(outcome.source_identity_uuid)
            method: BindingMethod = _infer_method_from_match(source)
            return await self.binding_repo.create(
                binding_set_uuid=binding_set_uuid,
                source_identity_uuid=outcome.source_identity_uuid,
                tracked_identity_uuid=outcome.tracked_identity_uuid,
                method=method,
                created_by=created_by,
            )

        # outcome == "new"
        if not ep.allow_allocation:
            logger.warning(
                f"bind: allocation blocked by policy for entity_type={outcome.entity_type} " f"(source={outcome.source_identity_uuid})"
            )
            return None

        tracked: TrackedIdentity = await self.tracked_identity_repo.mint(entity_type=outcome.entity_type, created_by=created_by)
        outcome.tracked_identity_uuid = tracked.tracked_identity_uuid
        outcome.aggregate_id = tracked.aggregate_id
        return await self.binding_repo.create(
            binding_set_uuid=binding_set_uuid,
            source_identity_uuid=outcome.source_identity_uuid,
            tracked_identity_uuid=tracked.tracked_identity_uuid,
            method=BindingMethod.ALLOCATED,
            provenance={"allocation_policy": ep.entity_subtype},
            created_by=created_by,
        )

    # ------------------------------------------------------------------
    # Atomic batch — resolve + bind + persist replay in one transaction
    # ------------------------------------------------------------------

    async def resolve_batch(
        self,
        scope_name: str,
        submission_name: str,
        run_id: str,
        requests: list[ResolutionRequest],
        created_by: str | None = None,
    ) -> ResolveBatchResult:
        """Resolve and bind one batch atomically, replaying an identical run.

        The scoped run key is ``(normalized_scope_name, run_id)``. Within one
        database transaction this method:
        1. Serializes on the run key with an advisory lock.
        2. Replays the stored result when the key and fingerprint match.
        3. Rejects a reused key whose payload fingerprint differs.
        4. Otherwise creates the scope, submission, source identities, one
           Binding Set, and tracked identities, then persists the result for
           future replay.

        A failure at any step rolls back every write, including the replay record.
        """
        validate_shared_identity_references(requests)
        normalized_scope_name = scope_name.strip()
        fingerprint = _request_fingerprint(submission_name, requests)

        async with get_identity_connection():
            await self.resolve_batch_repo.acquire_run_lock(normalized_scope_name, run_id)
            await self.require_registered_contracts(normalized_scope_name, [request.entity_type for request in requests])
            existing: ResolveBatchRecord | None = await self.resolve_batch_repo.find(normalized_scope_name, run_id)
            if existing is not None:
                if existing.request_fingerprint != fingerprint:
                    raise IdentityBatchConflict(
                        f"Run '{run_id}' for scope '{normalized_scope_name}' was already resolved with a different payload"
                    )
                current_set: BindingSet | None = await self.binding_set_repo.get(existing.result.binding_set.binding_set_uuid)
                if current_set is not None and current_set.lifecycle_state == BindingSetState.REJECTED:
                    raise IdentityBatchConflict(
                        f"Run '{run_id}' for scope '{normalized_scope_name}' was rejected; submit the batch with a new run ID"
                    )
                for request in requests:
                    if request.approved_aggregate_id is not None:
                        await self._lock_materialized_approved_identity(request.entity_type, request.approved_aggregate_id)
                logger.info(f"resolve_batch: replaying stored result for run '{run_id}'")
                if current_set is None:
                    return existing.result
                # The stored record keeps the first response. Only the binding set state fields are read again.
                return existing.result.model_copy(
                    update={
                        "binding_set": existing.result.binding_set.model_copy(
                            update={
                                "lifecycle_state": current_set.lifecycle_state,
                                "confirmed_at": current_set.confirmed_at,
                                "change_request_name": current_set.change_request_name,
                            }
                        )
                    }
                )

            scope = await self.get_or_create_scope(normalized_scope_name, created_by=created_by)
            submission = await self.create_submission(scope.scope_uuid, submission_name, created_by=created_by)

            outcomes: list[ResolutionOutcome] = []
            for request in requests:
                outcome = await self.resolve_identity(
                    scope_uuid=scope.scope_uuid,
                    request=request,
                    submission_uuid=submission.submission_uuid,
                    created_by=created_by,
                )
                outcomes.append(outcome)

            binding_set = await self.bind(
                submission_uuid=submission.submission_uuid,
                outcomes=outcomes,
                created_by=created_by,
                approved_aggregate_ids=[request.approved_aggregate_id for request in requests],
                shared_identity_refs=[request.shares_identity_with for request in requests],
                source_keys=[request.primary_signal.identity_value for request in requests],
            )

            result = ResolveBatchResult(
                submission_uuid=submission.submission_uuid,
                scope_uuid=scope.scope_uuid,
                binding_set=binding_set,
                outcomes=outcomes,
            )
            await self.resolve_batch_repo.create(normalized_scope_name, run_id, fingerprint, result)
            return result

    # ------------------------------------------------------------------
    # Submission helper
    # ------------------------------------------------------------------

    async def create_submission(
        self,
        scope_uuid: UUID,
        submission_name: str,
        created_by: str | None = None,
    ) -> Submission:
        """Create and return a new Submission within the given scope."""
        return await self.submission_repo.create(
            scope_uuid=scope_uuid,
            submission_name=submission_name,
            created_by=created_by,
        )

    # ------------------------------------------------------------------
    # Convenience: resolve + bind in one call
    # ------------------------------------------------------------------

    async def resolve_and_bind(
        self,
        scope_uuid: UUID,
        requests: list[ResolutionRequest],
        submission_uuid: UUID | None = None,
        created_by: str | None = None,
    ) -> BindingSetResponse:
        """Shorthand for resolve_identity × N → bind."""
        for position, request in enumerate(requests):
            if request.shares_identity_with is not None:
                raise _invalid_shared_identity_reference(
                    position,
                    f"source key '{request.primary_signal.identity_value}'",
                    "resolve_and_bind does not support same-batch identity references",
                )

        async with get_identity_connection():
            outcomes: list[ResolutionOutcome] = []
            for req in requests:
                outcome: ResolutionOutcome = await self.resolve_identity(
                    scope_uuid, req, submission_uuid=submission_uuid, created_by=created_by
                )
                outcomes.append(outcome)
            return await self.bind(
                submission_uuid=submission_uuid,
                outcomes=outcomes,
                created_by=created_by,
                approved_aggregate_ids=[request.approved_aggregate_id for request in requests],
            )

    # ------------------------------------------------------------------
    # Operation 3 — Confirm Binding Set
    # ------------------------------------------------------------------

    async def confirm_binding_set(self, binding_set_uuid: UUID) -> BindingSet | None:
        """Move a proposed Binding Set to confirmed.

        Locks the set first. Returns None when the set does not exist, and returns a
        confirmed set unchanged. Raises BindingSetStateConflict for any other state
        than proposed, without changes.
        """
        async with get_identity_connection():
            binding_set: BindingSet | None = await self.binding_set_repo.get_for_update(binding_set_uuid)
            if binding_set is None:
                return None
            if binding_set.lifecycle_state == BindingSetState.CONFIRMED:
                return binding_set
            if binding_set.lifecycle_state != BindingSetState.PROPOSED:
                raise BindingSetStateConflict(
                    f"Binding set {binding_set_uuid} is {binding_set.lifecycle_state.value} and cannot be confirmed"
                )
            result: BindingSet | None = await self.binding_set_repo.transition(binding_set_uuid, BindingSetState.CONFIRMED)
            logger.info(f"Binding set {binding_set_uuid} confirmed")
            return result

    async def reject_binding_set(self, binding_set_uuid: UUID) -> BindingSet | None:
        """Move a proposed Binding Set to rejected and invalidate the tracked identities it minted.

        Use it for a set whose run was abandoned, not for a set that waits for review.
        Locks the set first. Returns None when the set does not exist, and returns a
        rejected set unchanged. Raises BindingSetStateConflict for any other state than
        proposed. All writes happen in one transaction, so an error rolls them all back.
        """
        async with get_identity_connection():
            binding_set: BindingSet | None = await self.binding_set_repo.get_for_update(binding_set_uuid)
            if binding_set is None:
                return None
            if binding_set.lifecycle_state == BindingSetState.REJECTED:
                return binding_set
            if binding_set.lifecycle_state != BindingSetState.PROPOSED:
                raise BindingSetStateConflict(
                    f"Binding set {binding_set_uuid} is {binding_set.lifecycle_state.value} and cannot be rejected"
                )
            result: BindingSet | None = await self.binding_set_repo.transition(binding_set_uuid, BindingSetState.REJECTED)
            invalidated = await self.tracked_identity_repo.invalidate_minted_by_set(binding_set_uuid)
            logger.info(f"Binding set {binding_set_uuid} rejected; invalidated {invalidated} tracked identities")
            return result

    # ------------------------------------------------------------------
    # Operation 4 — Associate Change Request
    # ------------------------------------------------------------------

    async def associate_change_request(self, binding_set_uuid: UUID, cr_name: str) -> BindingSet | None:
        """Link a confirmed Binding Set to a Sqitch Change Request name (FR-25, FR-27).

        Only succeeds if the Binding Set is in the ``confirmed`` state.
        Returns the updated BindingSet, or None if not found or not confirmed.
        """
        result: BindingSet | None = await self.binding_set_repo.associate_change_request(binding_set_uuid, cr_name)
        if result:
            logger.info(f"Binding set {binding_set_uuid} associated with change request '{cr_name}'")
        else:
            logger.warning(f"associate_change_request: binding set {binding_set_uuid} not found or not confirmed")
        return result

    # ------------------------------------------------------------------
    # Operation 5 — Detect Change
    # ------------------------------------------------------------------

    async def detect_change(self, request: ChangeDetectionRequest) -> ChangeDetectionResult:
        """Compare an incoming content hash against the stored hash for a Tracked Identity.

        Returns:
        - ``insert`` — no prior hash recorded for this Tracked Identity (new entity).
        - ``update`` — hash differs from the stored value (content changed).
        - ``skip``   — hash matches (content unchanged; no action needed).

        The stored hash is updated whenever the outcome is ``insert`` or ``update``
        so subsequent calls with the same hash return ``skip``.

        Implements FR-24 (aggregate-level change detection).
        """
        tracked: TrackedIdentity | None = await self.tracked_identity_repo.get(request.tracked_identity_uuid)
        if tracked is None:
            raise LookupError(f"TrackedIdentity {request.tracked_identity_uuid} not found")

        previous_hash = tracked.content_hash

        if previous_hash is None:
            outcome: ChangeOutcome = ChangeOutcome.INSERT
        elif previous_hash == request.content_hash:
            outcome = ChangeOutcome.SKIP
        else:
            outcome = ChangeOutcome.UPDATE

        if outcome != ChangeOutcome.SKIP:
            await self.tracked_identity_repo.update_content_hash(request.tracked_identity_uuid, request.content_hash)
            logger.debug(
                f"detect_change: {outcome.value} for tracked={request.tracked_identity_uuid} "
                f"(prev={previous_hash!r}, new={request.content_hash!r})"
            )

        return ChangeDetectionResult(
            tracked_identity_uuid=request.tracked_identity_uuid,
            outcome=outcome,
            previous_hash=previous_hash,
        )

    # ------------------------------------------------------------------
    # Lookup helpers (used by API layer)
    # ------------------------------------------------------------------

    async def get_binding_set(self, binding_set_uuid: UUID) -> BindingSetResponse | None:
        """Return a BindingSetResponse for the given UUID, or None."""
        binding_set = await self.binding_set_repo.get(binding_set_uuid)
        if binding_set is None:
            return None
        bindings = await self.binding_repo.list_by_set(binding_set_uuid)
        return _to_binding_set_response(binding_set, binding_count=len(bindings))

    async def list_scopes(self) -> list[SourceScope]:
        return await self.scope_repo.list_all()


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _unique_declarations(entities: Sequence[EntityContractDeclaration]) -> list[EntityContractDeclaration]:
    """Return the declarations in request order, rejecting repeated entity types."""
    seen: set[str] = set()
    ordered: list[EntityContractDeclaration] = []
    for declaration in entities:
        if declaration.entity_type in seen:
            raise ValueError(f"Entity type '{declaration.entity_type}' appears more than once in the contract request")
        seen.add(declaration.entity_type)
        ordered.append(declaration)
    return ordered


def _request_fingerprint(submission_name: str, requests: list[ResolutionRequest]) -> str:
    """Return a deterministic SHA-256 fingerprint of a batch payload."""
    request_payloads = []
    for request in requests:
        request_payload = request.model_dump(mode="json")
        if request.shares_identity_with is None:
            request_payload.pop("shares_identity_with", None)
        request_payloads.append(request_payload)

    payload = {
        "submission_name": submission_name,
        "requests": request_payloads,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _infer_method_from_match(source: SourceIdentity | None) -> BindingMethod:
    """Determine the binding method from the source identity's key types.

    Examines the first populated key; falls back to BUSINESS_KEY when keys are
    not loaded (bare header fetch) or source is None.
    """
    if source is None or not source.keys:
        return BindingMethod.BUSINESS_KEY
    first_type: IdentityType = source.keys[0].key_type
    if first_type == IdentityType.UUID:
        return BindingMethod.UUID_ACCEPTED
    if first_type == IdentityType.AUTHORITY_KEY:
        return BindingMethod.EXACT_MATCH
    return BindingMethod.BUSINESS_KEY


def _to_binding_set_response(binding_set: BindingSet, binding_count: int) -> BindingSetResponse:
    return BindingSetResponse(
        binding_set_uuid=binding_set.binding_set_uuid,
        submission_uuid=binding_set.submission_uuid,
        lifecycle_state=binding_set.lifecycle_state,
        change_request_name=binding_set.change_request_name,
        binding_count=binding_count,
        created_at=binding_set.created_at,
        confirmed_at=binding_set.confirmed_at,
    )
