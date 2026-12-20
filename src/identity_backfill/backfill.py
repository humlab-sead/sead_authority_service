"""Runs the backfill and the coverage check against the two configured databases.

The backfill registers every SEAD row that has no identity and sets up the ID allocators, in one
identity transaction. It writes nothing to SEAD and creates no ID or UUID. The coverage check
writes nothing to either database.
"""

import sys
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

import psycopg

from src.configuration import get_config_provider
from src.configuration.setup import get_connection, get_identity_connection, setup_config_store, shutdown_connection_pool
from src.identity.types import TrackedIdentityState
from src.identity_backfill.checks import Finding, check_conflicts, check_coverage, check_preconditions, highest_ids
from src.identity_backfill.entity_set import EntitySet
from src.identity_backfill.sead_state import SeadState, lock_sead_tables, read_sead_state
from src.identity_backfill.sims_state import SimsState, read_sims_state

CREATED_BY = "sead-backfill"
LOCK_TIMEOUT = "5s"

EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_COULD_NOT_RUN = 2


class SeadLocksLost(RuntimeError):
    """The SEAD transaction that held the table locks ended before the identities were committed."""


@dataclass(frozen=True)
class BackfillResult:
    """Outcome of a backfill run. ``added`` and ``skipped`` count rows for each entity type.

    ``sead_error`` is set when the SEAD connection failed after the identities were committed.
    """

    findings: list[Finding]
    added: dict[str, int] = field(default_factory=dict)
    skipped: dict[str, int] = field(default_factory=dict)
    committed: bool = False
    sead_error: str = ""


def has_problems(findings: list[Finding]) -> bool:
    """Returns True when a finding is more than information."""
    return any(not finding.informational for finding in findings)


async def _lock_identity_tables(conn: psycopg.AsyncConnection) -> None:
    # The SEAD tables are locked while this waits, so the wait is limited.
    await conn.execute(f"set local lock_timeout = '{LOCK_TIMEOUT}'")
    # Allocators first: the service locks them in this order when it allocates.
    await conn.execute("lock table sead_identity.internal_id_allocators in share row exclusive mode")
    await conn.execute("lock table sead_identity.tracked_identities in share row exclusive mode")


async def _insert_identities(conn: psycopg.AsyncConnection, sead: SeadState, sims: SimsState) -> tuple[dict[str, int], dict[str, int]]:
    """Inserts an identity for each SEAD row that has none. Returns rows added and skipped for each type."""
    registered = {(identity.entity_type, identity.aggregate_id) for identity in sims.identities}
    materialized_at = datetime.now(timezone.utc)
    added: dict[str, int] = {}
    skipped: dict[str, int] = {}
    async with conn.cursor() as cur:
        async with cur.copy(
            "copy sead_identity.tracked_identities "
            "(tracked_identity_uuid, entity_type, aggregate_id, lifecycle_state, created_by, materialized_at) from stdin"
        ) as copy:
            for rows in sead.entities:
                entity_type = rows.entity.entity_type
                new = [(row_id, uuid) for row_id, uuid in rows.rows if (entity_type, row_id) not in registered]
                for row_id, uuid in new:
                    await copy.write_row((uuid, entity_type, row_id, TrackedIdentityState.MATERIALIZED.value, CREATED_BY, materialized_at))
                added[entity_type] = len(new)
                skipped[entity_type] = len(rows.rows) - len(new)
    return added, skipped


async def _set_allocators(conn: psycopg.AsyncConnection, sead: SeadState, sims: SimsState) -> None:
    """Sets each allocator above the highest table ID, sequence value and SIMS ID. Never lowers one."""
    highest = highest_ids(sead, sims)
    values: list[tuple[str, int, str]] = []
    for rows in sead.entities:
        entity_type = rows.entity.entity_type
        next_id = max(highest.get(entity_type, 0), rows.sequence_value or 0) + 1
        values.append((entity_type, max(next_id, 1), CREATED_BY))
    async with conn.cursor() as cur:
        await cur.executemany(
            "insert into sead_identity.internal_id_allocators as a (entity_type, next_internal_id, initialized_by) "
            "values (%s, %s, %s) on conflict (entity_type) do update set next_internal_id = excluded.next_internal_id "
            "where a.next_internal_id < excluded.next_internal_id",
            values,
        )


async def _check_sead_locks_held(sead_conn: psycopg.AsyncConnection) -> None:
    """Raises when the SEAD transaction, which holds the table locks, is gone."""
    try:
        await sead_conn.execute("select 1")
    except psycopg.Error as e:
        raise SeadLocksLost(f"The SEAD connection was lost and with it the table locks. Nothing was written: {e}") from e


async def _register(sead_conn: psycopg.AsyncConnection, entity_set: EntitySet, *, execute: bool) -> BackfillResult:
    """Adds the identities and allocators in one identity transaction, while SEAD is locked.

    Returns after that transaction has been committed or rolled back.
    """
    async with get_identity_connection() as identity_conn:
        await _lock_identity_tables(identity_conn)
        sead = await read_sead_state(sead_conn, entity_set, with_sequences=True)
        sims = await read_sims_state(identity_conn)

        if findings := [*check_preconditions(sead), *check_conflicts(sead, sims)]:
            await identity_conn.rollback()
            return BackfillResult(findings)

        added, skipped = await _insert_identities(identity_conn, sead, sims)
        await _set_allocators(identity_conn, sead, sims)
        findings = check_coverage(entity_set, sead, await read_sims_state(identity_conn))

        commit = execute and not has_problems(findings)
        if commit:
            await _check_sead_locks_held(sead_conn)
        else:
            await identity_conn.rollback()
        return BackfillResult(findings, added, skipped, committed=commit)


async def run_backfill(entity_set: EntitySet, *, execute: bool) -> BackfillResult:
    """Registers the SEAD rows in SIMS. Without ``execute``, does all the work and then rolls it back.

    The SEAD tables stay locked against changes until the identity transaction has ended.
    Nothing is committed when a precondition, conflict or coverage finding is reported, or when
    the SEAD connection is lost before the commit. A SEAD failure after the commit is returned
    in ``sead_error``, not raised.

    The lock protects SEAD only while this connection lives. It does not replace the write
    freeze on SEAD during the cutover.
    """
    result: BackfillResult | None = None
    locks_lost: SeadLocksLost | None = None
    try:
        async with get_connection() as sead_conn:
            await sead_conn.execute("set transaction read only")
            await sead_conn.execute(f"set local lock_timeout = '{LOCK_TIMEOUT}'")
            # This connection is idle while SIMS is written. A timeout would end it and release the locks.
            await sead_conn.execute("set local idle_in_transaction_session_timeout = 0")
            await lock_sead_tables(sead_conn, entity_set)
            try:
                result = await _register(sead_conn, entity_set, execute=execute)
            except SeadLocksLost as e:
                locks_lost = e
                raise
    except psycopg.Error as e:
        # Rolling back a lost SEAD connection raises too, which would hide why the run stopped.
        if locks_lost:
            # pylint does not see the assignment in the inner except block.
            raise locks_lost from e  # pylint: disable=raising-bad-type
        if result is None or not result.committed:
            raise
        return replace(result, sead_error=str(e))
    return result


async def run_coverage(entity_set: EntitySet) -> list[Finding]:
    """Compares SEAD with SIMS without writing.

    SEAD is read first, from one snapshot, so that a row deployed during the check is not
    reported as a difference.
    """
    async with get_connection() as sead_conn:
        await sead_conn.execute("set transaction isolation level repeatable read, read only")
        sead = await read_sead_state(sead_conn, entity_set, with_sequences=False)
        async with get_identity_connection() as identity_conn:
            await identity_conn.execute("set transaction read only")
            sims = await read_sims_state(identity_conn)
    return check_coverage(entity_set, sead, sims)


def print_findings(findings: list[Finding]) -> None:
    for finding in findings:
        print(finding.describe())
    problems = sum(not finding.informational for finding in findings)
    print(f"{problems} finding(s)" if problems else "No findings")


def _print_targets() -> None:
    config = get_config_provider().get_config()
    for label, path in (("SEAD database", "options:database"), ("Identity database", "options:identity_database")):
        options = config.get(path) or {}
        print(f"{label}: host={options.get('host')} port={options.get('port')} dbname={options.get('dbname')} user={options.get('user')}")


async def run_command(command: Callable[[], Awaitable[int]]) -> int:
    """Connects to both databases, prints which they are, and runs ``command``.

    Returns the exit status of the command, or 2 when it could not run.
    """
    try:
        await setup_config_store()
        _print_targets()
        sys.stdout.flush()
        return await command()
    except Exception as e:  # pylint: disable=broad-exception-caught
        print(f"Could not run: {e}", file=sys.stderr)
        return EXIT_COULD_NOT_RUN
    finally:
        with suppress(Exception):
            await shutdown_connection_pool()
