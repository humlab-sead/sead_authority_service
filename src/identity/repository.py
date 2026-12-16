"""Async database repositories for the SIMS identity module.

Each repository handles one table. All use the get_identity_connection()
context manager from src.configuration, which takes connections from the
identity database pool.

Usage:
    repo = SourceScopeRepository()
    scope = await repo.get_by_name("sead://admin")
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, ClassVar, Generic, TypeVar
from uuid import UUID, uuid4

from loguru import logger
from psycopg.rows import dict_row
from psycopg.sql import SQL
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from src.configuration import get_identity_connection
from src.identity.models import (
    Binding,
    BindingSet,
    EntityKeyContract,
    ResolveBatchRecord,
    ResolveBatchResult,
    SourceIdentity,
    SourceScope,
    Submission,
    TrackedIdentity,
)
from src.identity.types import (
    BindingMethod,
    BindingSetState,
    SubmissionStatus,
    TrackedIdentityState,
)

ModelT = TypeVar("ModelT", bound=BaseModel)


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _uuid() -> UUID:
    return uuid4()


class RepositoryError(RuntimeError):
    """Raised when a repository operation fails unexpectedly."""


class BaseRepository(Generic[ModelT]):
    """Generic base repository for Pydantic-backed row models."""

    model: ClassVar[type]
    table_name: ClassVar[str]
    pk_column: ClassVar[str] = "id"
    default_order_by: ClassVar[str | None] = None

    async def get(self, pk: Any) -> ModelT | None:
        return await self.get_by(self.pk_column, pk)

    async def get_by(self, column: str, value: Any) -> ModelT | None:
        row = await self._fetchone(
            f"SELECT * FROM {self.table_name} WHERE {column} = %s",
            (value,),
        )
        return self._to_model(row)

    async def list_all(self) -> list[ModelT]:
        sql = f"SELECT * FROM {self.table_name}"
        if self.default_order_by:
            sql += f" ORDER BY {self.default_order_by}"
        rows = await self._fetchall(sql)
        return [self._to_model_required(row) for row in rows]

    async def _fetchone(
        self,
        sql: str,
        params: tuple[Any, ...] = (),
    ) -> dict[str, Any] | None:
        async with get_identity_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(SQL(sql), params)  # type: ignore
            return await cur.fetchone()

    async def _fetchall(
        self,
        sql: str,
        params: tuple[Any, ...] = (),
    ) -> list[dict[str, Any]]:
        async with get_identity_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(SQL(sql), params)  # type: ignore
            return list(await cur.fetchall())

    async def _execute(
        self,
        sql: str,
        params: tuple[Any, ...] = (),
    ) -> None:
        async with get_identity_connection() as conn, conn.cursor() as cur:
            await cur.execute(SQL(sql), params)  # type: ignore

    def _to_model(self, row: dict[str, Any] | None) -> ModelT | None:
        return self.model.model_validate(row) if row is not None else None

    def _to_model_required(self, row: dict[str, Any] | None) -> ModelT:
        if row is None:
            raise RepositoryError(f"Expected row from {self.table_name}, got no result")
        return self.model.model_validate(row)

    async def _insert_returning(
        self,
        columns: list[str],
        values: tuple[Any, ...],
    ) -> ModelT:
        placeholders: str = ", ".join(["%s"] * len(columns))
        cols: str = ", ".join(columns)
        row = await self._fetchone(
            f"""
            INSERT INTO {self.table_name} ({cols})
            VALUES ({placeholders})
            RETURNING *
            """,
            values,
        )
        return self._to_model_required(row)


# ---------------------------------------------------------------------------
# SourceScopeRepository
# ---------------------------------------------------------------------------


class SourceScopeRepository(BaseRepository[SourceScope]):
    """CRUD for sead_identity.source_scopes."""

    model = SourceScope
    table_name = "sead_identity.source_scopes"
    pk_column = "scope_uuid"
    default_order_by = "scope_name"

    async def get_by_name(self, scope_name: str) -> SourceScope | None:
        return await self.get_by("scope_name", scope_name)

    async def create(
        self,
        scope_name: str,
        description: str | None = None,
        parent_scope_uuid: UUID | None = None,
        created_by: str | None = None,
    ) -> SourceScope:
        row = await self._fetchone(
            """
            INSERT INTO sead_identity.source_scopes
                (scope_uuid, scope_name, parent_scope_uuid, description, created_by)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (scope_name) DO UPDATE
            SET scope_name = EXCLUDED.scope_name
            RETURNING *
            """,
            (_uuid(), scope_name, parent_scope_uuid, description, created_by),
        )
        return self._to_model_required(row)


# ---------------------------------------------------------------------------
# ScopeEntityContractRepository
# ---------------------------------------------------------------------------


class ScopeEntityContractRepository(BaseRepository[EntityKeyContract]):
    """CRUD for sead_identity.scope_entity_contracts.

    One row per (scope_uuid, entity_type). ``business_keys`` keeps the declared
    order, so an exact ordered match is the only accepted re-registration.
    """

    model = EntityKeyContract
    table_name = "sead_identity.scope_entity_contracts"
    pk_column = "contract_uuid"
    default_order_by = "entity_type"

    async def list_by_scope(self, scope_uuid: UUID) -> list[EntityKeyContract]:
        """Return the contracts registered for one scope."""
        rows = await self._fetchall(
            """
            SELECT * FROM sead_identity.scope_entity_contracts
            WHERE scope_uuid = %s
            ORDER BY entity_type
            """,
            (scope_uuid,),
        )
        return [self._to_model_required(row) for row in rows]

    async def list_by_scope_name(self, scope_name: str) -> list[EntityKeyContract]:
        """Return the contracts registered for one scope name."""
        rows = await self._fetchall(
            """
            SELECT c.*
            FROM sead_identity.scope_entity_contracts c
            JOIN sead_identity.source_scopes s
              ON s.scope_uuid = c.scope_uuid
            WHERE s.scope_name = %s
            ORDER BY c.entity_type
            """,
            (scope_name,),
        )
        return [self._to_model_required(row) for row in rows]

    async def create(
        self,
        scope_uuid: UUID,
        entity_type: str,
        business_keys: list[str],
        created_by: str | None = None,
    ) -> EntityKeyContract:
        """Insert one entity contract for a scope."""
        row = await self._fetchone(
            """
            INSERT INTO sead_identity.scope_entity_contracts
                (contract_uuid, scope_uuid, entity_type, business_keys, created_by)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING *
            """,
            (_uuid(), scope_uuid, entity_type, business_keys, created_by),
        )
        return self._to_model_required(row)

    async def lock_scope(self, scope_uuid: UUID) -> None:
        """Lock one scope row for the current transaction.

        Contract registration runs inside this lock so concurrent registrations
        for the same scope serialize and cannot write partial contract sets.
        """
        row = await self._fetchone(
            """
            SELECT scope_uuid FROM sead_identity.source_scopes
            WHERE scope_uuid = %s
            FOR UPDATE
            """,
            (scope_uuid,),
        )
        if row is None:
            raise RepositoryError(f"Source scope {scope_uuid} does not exist")


# ---------------------------------------------------------------------------
# SubmissionRepository
# ---------------------------------------------------------------------------


class SubmissionRepository(BaseRepository[Submission]):
    """CRUD for sead_identity.submissions."""

    model = Submission
    table_name = "sead_identity.submissions"
    pk_column = "submission_uuid"

    async def create(
        self,
        scope_uuid: UUID,
        submission_name: str,
        created_by: str | None = None,
    ) -> Submission:
        row = await self._fetchone(
            """
            INSERT INTO sead_identity.submissions
                (submission_uuid, scope_uuid, submission_name, created_by)
            VALUES (%s, %s, %s, %s)
            RETURNING *
            """,
            (_uuid(), scope_uuid, submission_name, created_by),
        )
        return self._to_model_required(row)

    async def update_status(
        self,
        submission_uuid: UUID,
        status: SubmissionStatus,
    ) -> Submission | None:
        completed_at = _now() if status in (SubmissionStatus.COMPLETED, SubmissionStatus.FAILED) else None
        row = await self._fetchone(
            """
            UPDATE sead_identity.submissions
            SET status = %s, completed_at = %s
            WHERE submission_uuid = %s
            RETURNING *
            """,
            (status.value, completed_at, submission_uuid),
        )
        return self._to_model(row)

    async def list_by_scope(self, scope_uuid: UUID) -> list[Submission]:
        rows = await self._fetchall(
            """
            SELECT * FROM sead_identity.submissions
            WHERE scope_uuid = %s
            ORDER BY created_at DESC
            """,
            (scope_uuid,),
        )
        return [self._to_model_required(r) for r in rows]


# ---------------------------------------------------------------------------
# SourceIdentityRepository
# ---------------------------------------------------------------------------


class SourceIdentityRepository(BaseRepository[SourceIdentity]):
    """CRUD for sead_identity.source_identities and source_identity_keys.

    Idempotency: create_or_get() first tries to find an existing source identity
    by any of the supplied keys; only inserts a new header row (and its key rows)
    when none is found.
    """

    model = SourceIdentity
    table_name = "sead_identity.source_identities"
    pk_column = "source_identity_uuid"

    async def find_by_key(
        self,
        scope_uuid: UUID,
        entity_type: str,
        key_type: str,
        key_value: str,
    ) -> SourceIdentity | None:
        row = await self._fetchone(
            """
            SELECT si.*
            FROM sead_identity.source_identities si
            JOIN sead_identity.source_identity_keys sik
              ON sik.source_identity_uuid = si.source_identity_uuid
            WHERE si.scope_uuid  = %s
              AND si.entity_type = %s
              AND sik.key_type   = %s
              AND sik.key_value  = %s
            LIMIT 1
            """,
            (scope_uuid, entity_type, key_type, key_value),
        )
        return self._to_model(row)

    async def create_or_get(
        self,
        scope_uuid: UUID,
        entity_type: str,
        keys: list[tuple[str, str]],
        created_by: str | None = None,
    ) -> SourceIdentity:
        """Return an existing identity or create one while holding its key locks."""
        async with get_identity_connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            lock_keys = sorted(
                {json.dumps([str(scope_uuid), entity_type, key_type, key_value], separators=(",", ":")) for key_type, key_value in keys}
            )
            for lock_key in lock_keys:
                await cur.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    (lock_key,),
                )

            for key_type, key_value in keys:
                await cur.execute(
                    """
                    SELECT si.*
                    FROM sead_identity.source_identities si
                    JOIN sead_identity.source_identity_keys sik
                      ON sik.source_identity_uuid = si.source_identity_uuid
                    WHERE si.scope_uuid  = %s
                      AND si.entity_type = %s
                      AND sik.key_type   = %s
                      AND sik.key_value  = %s
                    LIMIT 1
                    """,
                    (scope_uuid, entity_type, key_type, key_value),
                )
                row = await cur.fetchone()
                if row:
                    return self._to_model_required(row)

            source_identity_uuid = _uuid()

            await cur.execute(
                """
                INSERT INTO sead_identity.source_identities
                    (source_identity_uuid, scope_uuid, entity_type, created_by)
                VALUES (%s, %s, %s, %s)
                RETURNING *
                """,
                (source_identity_uuid, scope_uuid, entity_type, created_by),
            )
            row = await cur.fetchone()
            model = self._to_model_required(row)

            for key_type, key_value in keys:
                await cur.execute(
                    """
                    INSERT INTO sead_identity.source_identity_keys
                        (source_identity_uuid, key_type, key_value)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (source_identity_uuid, key_type) DO NOTHING
                    """,
                    (source_identity_uuid, key_type, key_value),
                )

            return model

    async def lock_for_binding(self, source_identity_uuids: list[UUID]) -> None:
        """Lock source identity rows in stable order for one binding transaction."""
        async with get_identity_connection() as conn, conn.cursor() as cur:
            for source_identity_uuid in sorted(set(source_identity_uuids)):
                await cur.execute(
                    """
                    SELECT source_identity_uuid
                    FROM sead_identity.source_identities
                    WHERE source_identity_uuid = %s
                    FOR UPDATE
                    """,
                    (source_identity_uuid,),
                )
                if await cur.fetchone() is None:
                    raise RepositoryError(f"Source identity {source_identity_uuid} does not exist")

    async def link_to_submission(
        self,
        submission_uuid: UUID,
        source_identity_uuid: UUID,
    ) -> None:
        await self._execute(
            """
            INSERT INTO sead_identity.submission_source_identities
                (submission_uuid, source_identity_uuid)
            VALUES (%s, %s)
            ON CONFLICT DO NOTHING
            """,
            (submission_uuid, source_identity_uuid),
        )


# ---------------------------------------------------------------------------
# TrackedIdentityRepository
# ---------------------------------------------------------------------------


class TrackedIdentityRepository(BaseRepository[TrackedIdentity]):
    """CRUD for sead_identity.tracked_identities."""

    model = TrackedIdentity
    table_name = "sead_identity.tracked_identities"
    pk_column = "tracked_identity_uuid"

    async def lock_for_binding(
        self,
        tracked_identity_uuid: UUID,
        entity_type: str,
        aggregate_id: int,
    ) -> TrackedIdentity | None:
        """Lock and return the matching tracked identity in the current transaction."""
        row = await self._fetchone(
            """
            SELECT * FROM sead_identity.tracked_identities
            WHERE tracked_identity_uuid = %s AND entity_type = %s AND aggregate_id = %s
            FOR UPDATE
            """,
            (tracked_identity_uuid, entity_type, aggregate_id),
        )
        return self._to_model(row)

    async def find_by_aggregate_id(
        self,
        entity_type: str,
        aggregate_id: int,
    ) -> TrackedIdentity | None:
        rows = await self._fetchall(
            """
            SELECT * FROM sead_identity.tracked_identities
            WHERE entity_type = %s AND aggregate_id = %s
            """,
            (entity_type, aggregate_id),
        )
        if len(rows) > 1:
            raise RepositoryError(f"Multiple tracked identities exist for {entity_type} aggregate ID {aggregate_id}")
        return self._to_model(rows[0] if rows else None)

    async def mint(
        self,
        entity_type: str,
        created_by: str | None = None,
    ) -> TrackedIdentity:
        tracked_identity_uuid = _uuid()
        row = await self._fetchone(
            """
            WITH allocated_id AS (
                UPDATE sead_identity.internal_id_allocators
                SET next_internal_id = next_internal_id + 1
                WHERE entity_type = %s
                RETURNING next_internal_id - 1 AS aggregate_id
            )
            INSERT INTO sead_identity.tracked_identities
                (tracked_identity_uuid, entity_type, aggregate_id, created_by)
            SELECT %s, %s, allocated_id.aggregate_id, %s
            FROM allocated_id
            RETURNING *
            """,
            (entity_type, tracked_identity_uuid, entity_type, created_by),
        )
        if row is None:
            raise RepositoryError(
                f"SIMS {entity_type} ID allocator is not initialized; bootstrap existing {entity_type} IDs before allocation"
            )
        logger.debug(
            "Minted TrackedIdentity {} for entity_type={}",
            tracked_identity_uuid,
            entity_type,
        )
        return self._to_model_required(row)

    async def update_content_hash(
        self,
        tracked_identity_uuid: UUID,
        content_hash: str,
    ) -> TrackedIdentity | None:
        row = await self._fetchone(
            """
            UPDATE sead_identity.tracked_identities
            SET content_hash = %s
            WHERE tracked_identity_uuid = %s
            RETURNING *
            """,
            (content_hash, tracked_identity_uuid),
        )
        return self._to_model(row)

    async def update_lifecycle_state(
        self,
        tracked_identity_uuid: UUID,
        state: TrackedIdentityState,
        aggregate_id: int | None = None,
    ) -> TrackedIdentity | None:
        materialized_at = _now() if state == TrackedIdentityState.MATERIALIZED else None
        row = await self._fetchone(
            """
            UPDATE sead_identity.tracked_identities
            SET lifecycle_state = %s,
                aggregate_id = COALESCE(%s, aggregate_id),
                materialized_at = COALESCE(%s, materialized_at)
            WHERE tracked_identity_uuid = %s
            RETURNING *
            """,
            (state.value, aggregate_id, materialized_at, tracked_identity_uuid),
        )
        return self._to_model(row)

    async def invalidate_minted_by_set(self, binding_set_uuid: UUID) -> int:
        """Set `invalidated` on the tracked identities that a binding set minted.

        An identity counts as minted by the set when it is bound in the set, is still
        `allocated`, and has no binding in another `proposed` or `confirmed` set.
        Does not change `materialized` or `pending_materialization` identities and
        does not delete any row. Returns the number of identities changed.
        """
        rows = await self._fetchall(
            """
            UPDATE sead_identity.tracked_identities ti
            SET lifecycle_state = 'invalidated'
            WHERE ti.lifecycle_state = 'allocated'
              AND EXISTS (
                  SELECT 1 FROM sead_identity.bindings b
                  WHERE b.tracked_identity_uuid = ti.tracked_identity_uuid
                    AND b.binding_set_uuid = %s
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM sead_identity.bindings b
                  JOIN sead_identity.binding_sets bs
                    ON bs.binding_set_uuid = b.binding_set_uuid
                  WHERE b.tracked_identity_uuid = ti.tracked_identity_uuid
                    AND b.binding_set_uuid <> %s
                    AND bs.lifecycle_state IN ('proposed', 'confirmed')
              )
            RETURNING ti.tracked_identity_uuid
            """,
            (binding_set_uuid, binding_set_uuid),
        )
        return len(rows)


# ---------------------------------------------------------------------------
# BindingSetRepository
# ---------------------------------------------------------------------------


class BindingSetRepository(BaseRepository[BindingSet]):
    """CRUD for sead_identity.binding_sets."""

    model = BindingSet
    table_name = "sead_identity.binding_sets"
    pk_column = "binding_set_uuid"

    async def create(
        self,
        submission_uuid: UUID | None,
        created_by: str | None = None,
    ) -> BindingSet:
        row = await self._fetchone(
            """
            INSERT INTO sead_identity.binding_sets
                (binding_set_uuid, submission_uuid, created_by)
            VALUES (%s, %s, %s)
            RETURNING *
            """,
            (_uuid(), submission_uuid, created_by),
        )
        return self._to_model_required(row)

    async def get_for_update(self, binding_set_uuid: UUID) -> BindingSet | None:
        """Lock and return one binding set in the current transaction, or None when it does not exist."""
        row = await self._fetchone(
            """
            SELECT * FROM sead_identity.binding_sets
            WHERE binding_set_uuid = %s
            FOR UPDATE
            """,
            (binding_set_uuid,),
        )
        return self._to_model(row)

    async def transition(
        self,
        binding_set_uuid: UUID,
        new_state: BindingSetState,
    ) -> BindingSet | None:
        confirmed_at = _now() if new_state == BindingSetState.CONFIRMED else None
        row = await self._fetchone(
            """
            UPDATE sead_identity.binding_sets
            SET lifecycle_state = %s,
                confirmed_at = COALESCE(%s, confirmed_at)
            WHERE binding_set_uuid = %s
            RETURNING *
            """,
            (new_state.value, confirmed_at, binding_set_uuid),
        )
        return self._to_model(row)

    async def associate_change_request(
        self,
        binding_set_uuid: UUID,
        change_request_name: str,
    ) -> BindingSet | None:
        row = await self._fetchone(
            """
            UPDATE sead_identity.binding_sets
            SET change_request_name = %s
            WHERE binding_set_uuid = %s
              AND lifecycle_state = 'confirmed'
            RETURNING *
            """,
            (change_request_name, binding_set_uuid),
        )
        return self._to_model(row)

    async def list_by_submission(self, submission_uuid: UUID) -> list[BindingSet]:
        rows = await self._fetchall(
            """
            SELECT * FROM sead_identity.binding_sets
            WHERE submission_uuid = %s
            ORDER BY created_at DESC
            """,
            (submission_uuid,),
        )
        return [self._to_model_required(r) for r in rows]


# ---------------------------------------------------------------------------
# ResolveBatchRepository
# ---------------------------------------------------------------------------


class ResolveBatchRepository(BaseRepository[ResolveBatchRecord]):
    """Idempotency store for one scoped resolve run key.

    A run key is ``(scope_name, run_id)``. Each successful batch persists its
    fingerprint and full result so an identical retry can replay the stored
    response without allocating new identities.
    """

    model = ResolveBatchRecord
    table_name = "sead_identity.resolve_batches"
    pk_column = "scope_name"

    async def find(self, scope_name: str, run_id: str) -> ResolveBatchRecord | None:
        """Return the stored batch for a run key, or None when unknown."""
        row = await self._fetchone(
            """
            SELECT * FROM sead_identity.resolve_batches
            WHERE scope_name = %s AND run_id = %s
            """,
            (scope_name, run_id),
        )
        return self._to_model(row)

    async def create(
        self,
        scope_name: str,
        run_id: str,
        request_fingerprint: str,
        result: ResolveBatchResult,
    ) -> ResolveBatchRecord:
        """Persist one completed batch result for a run key."""
        row = await self._fetchone(
            """
            INSERT INTO sead_identity.resolve_batches
                (scope_name, run_id, request_fingerprint, result)
            VALUES (%s, %s, %s, %s)
            RETURNING *
            """,
            (scope_name, run_id, request_fingerprint, Jsonb(result.model_dump(mode="json"))),
        )
        return self._to_model_required(row)

    async def acquire_run_lock(self, scope_name: str, run_id: str) -> None:
        """Serialize concurrent requests for one run key with a transaction advisory lock."""
        async with get_identity_connection() as conn, conn.cursor() as cur:
            lock_key = json.dumps([scope_name, run_id], separators=(",", ":"))
            await cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (lock_key,),
            )


# ---------------------------------------------------------------------------
# BindingRepository
# ---------------------------------------------------------------------------


class BindingRepository(BaseRepository[Binding]):
    """CRUD for sead_identity.bindings."""

    model = Binding
    table_name = "sead_identity.bindings"
    pk_column = "binding_uuid"

    async def create(  # pylint: disable=too-many-positional-arguments
        self,
        binding_set_uuid: UUID,
        source_identity_uuid: UUID,
        tracked_identity_uuid: UUID,
        method: BindingMethod,
        provenance: dict[str, Any] | None = None,
        created_by: str | None = None,  # pylint: disable=unused-argument
    ) -> Binding:
        row = await self._fetchone(
            """
            INSERT INTO sead_identity.bindings
                (binding_uuid, binding_set_uuid, source_identity_uuid,
                 tracked_identity_uuid, method, provenance)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                _uuid(),
                binding_set_uuid,
                source_identity_uuid,
                tracked_identity_uuid,
                method.value,
                Jsonb(provenance) if provenance is not None else None,
            ),
        )
        return self._to_model_required(row)

    async def list_by_set(self, binding_set_uuid: UUID) -> list[Binding]:
        rows = await self._fetchall(
            """
            SELECT * FROM sead_identity.bindings
            WHERE binding_set_uuid = %s
            """,
            (binding_set_uuid,),
        )
        return [self._to_model_required(r) for r in rows]

    async def find_confirmed_binding(
        self,
        source_identity_uuid: UUID,
    ) -> tuple[Binding, BindingSetState] | None:
        row = await self._fetchone(
            """
            SELECT b.*, bs.lifecycle_state AS set_state
            FROM sead_identity.bindings b
            JOIN sead_identity.binding_sets bs
              ON bs.binding_set_uuid = b.binding_set_uuid
            WHERE b.source_identity_uuid = %s
              AND bs.lifecycle_state = 'confirmed'
            ORDER BY bs.confirmed_at DESC
            LIMIT 1
            """,
            (source_identity_uuid,),
        )
        if row is None:
            return None

        set_state = BindingSetState(row.pop("set_state"))
        binding = self._to_model_required(row)
        return binding, set_state

    async def list_active_bindings(self, source_identity_uuid: UUID) -> list[tuple[Binding, BindingSetState]]:
        """Return proposed and confirmed bindings for one source identity."""
        rows = await self._fetchall(
            """
            SELECT b.*, bs.lifecycle_state AS set_state
            FROM sead_identity.bindings b
            JOIN sead_identity.binding_sets bs
              ON bs.binding_set_uuid = b.binding_set_uuid
            WHERE b.source_identity_uuid = %s
              AND bs.lifecycle_state IN ('proposed', 'confirmed')
            ORDER BY bs.created_at DESC
            """,
            (source_identity_uuid,),
        )
        bindings: list[tuple[Binding, BindingSetState]] = []
        for row in rows:
            set_state = BindingSetState(row.pop("set_state"))
            bindings.append((self._to_model_required(row), set_state))
        return bindings
