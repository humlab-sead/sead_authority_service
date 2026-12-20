"""Reads the tracked identities and ID allocators from the identity database."""

from dataclasses import dataclass
from uuid import UUID

import psycopg


@dataclass(frozen=True, slots=True)
class Identity:
    """One row of ``sead_identity.tracked_identities``."""

    entity_type: str
    aggregate_id: int | None
    uuid: UUID
    state: str


@dataclass(frozen=True, slots=True)
class SimsState:
    """All tracked identities, also of types outside the entity set, and the next ID of each allocator."""

    identities: tuple[Identity, ...]
    allocators: dict[str, int]


async def read_sims_state(conn: psycopg.AsyncConnection) -> SimsState:
    """Reads every tracked identity and every allocator."""
    async with conn.cursor() as cur:
        await cur.execute("select entity_type, aggregate_id, tracked_identity_uuid, lifecycle_state from sead_identity.tracked_identities")
        identities = tuple(Identity(*row) for row in await cur.fetchall())
        await cur.execute("select entity_type, next_internal_id from sead_identity.internal_id_allocators")
        allocators = dict(await cur.fetchall())
    return SimsState(identities, allocators)
