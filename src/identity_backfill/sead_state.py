"""Reads the SEAD rows, columns and sequences that the backfill and coverage check compare with SIMS.

A missing table or column is recorded in the result, not raised as an error. Nothing here writes to SEAD.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from psycopg import sql

from src.identity_backfill.entity_set import EntitySet, TrackedEntity

SCHEMA = "public"
ENTITY_TYPES_TABLE = "tbl_tracked_entity_types"
RECORDS_TABLE = "tbl_submission_tracked_entities"
RECORD_TABLES = (ENTITY_TYPES_TABLE, RECORDS_TABLE)

_COLUMNS_QUERY = """
select c.relname, a.attname, a.atthasdef or a.attidentity <> ''
from pg_attribute a
join pg_class c on c.oid = a.attrelid
join pg_namespace n on n.oid = c.relnamespace
where n.nspname = %s and c.relkind in ('r', 'p') and a.attnum > 0 and not a.attisdropped
"""

_OWNED_SEQUENCES_QUERY = """
select t.relname, a.attname, s.relname, q.seqincrement
from pg_class s
join pg_namespace n on n.oid = s.relnamespace
join pg_sequence q on q.seqrelid = s.oid
join pg_depend d on d.classid = 'pg_class'::regclass and d.objid = s.oid
    and d.refclassid = 'pg_class'::regclass and d.deptype in ('a', 'i')
join pg_class t on t.oid = d.refobjid
join pg_attribute a on a.attrelid = t.oid and a.attnum = d.refobjsubid
where s.relkind = 'S' and n.nspname = %s
order by t.relname, a.attname, s.relname
"""

Columns = dict[str, dict[str, bool]]
"""Whether each column has a default, by table name and column name."""


@dataclass(frozen=True, slots=True)
class EntityRows:
    """The SEAD rows of one entity type.

    ``missing`` names the table (``tbl_x``) or columns (``tbl_x.col``) that do not exist.
    ``rows`` holds (ID, UUID) pairs; the UUID is ``None`` when it is empty or its column is missing.
    ``sequence_value`` is the last value issued by a sequence that the ID column owns.
    """

    entity: TrackedEntity
    rows: tuple[tuple[int, UUID | None], ...] = ()
    missing: tuple[str, ...] = ()
    defaulted: tuple[str, ...] = ()
    sequence_value: int | None = None

    @property
    def is_complete(self) -> bool:
        """True when the table and both columns exist."""
        return not self.missing


@dataclass(frozen=True, slots=True)
class SequenceState:
    """A sequence owned by a column of a table outside the entity set."""

    table_name: str
    column_name: str
    sequence_name: str
    next_value: int
    highest: int | None


@dataclass(frozen=True, slots=True)
class EntityType:
    """A row of ``tbl_tracked_entity_types``."""

    entity_type: str
    table_name: str
    uuid_column: str


@dataclass(frozen=True, slots=True)
class SeadState:
    """What the checks need from SEAD.

    ``records`` holds the (entity type, UUID) pairs of ``tbl_submission_tracked_entities``.
    ``missing_record_tables`` names the two record tables, or their columns, that do not exist.
    """

    entities: tuple[EntityRows, ...]
    sequences: tuple[SequenceState, ...] = ()
    entity_types: tuple[EntityType, ...] = ()
    records: tuple[tuple[str, UUID], ...] = ()
    missing_record_tables: tuple[str, ...] = ()


async def _fetch(conn: psycopg.AsyncConnection, query: str | sql.Composable, params: tuple[Any, ...] | None = None) -> list[tuple]:
    async with conn.cursor() as cur:
        await cur.execute(query, params)
        return await cur.fetchall()


async def _read_columns(conn: psycopg.AsyncConnection) -> Columns:
    columns: Columns = {}
    for table, column, has_default in await _fetch(conn, _COLUMNS_QUERY, (SCHEMA,)):
        columns.setdefault(table, {})[column] = has_default
    return columns


async def lock_sead_tables(conn: psycopg.AsyncConnection, entity_set: EntitySet) -> None:
    """Locks the entity set tables and the two record tables that exist in ``SHARE`` mode.

    Other sessions can read them but not change their rows until the transaction ends.
    """
    columns = await _read_columns(conn)
    tables = [name for name in (*(entity.table_name for entity in entity_set.entities), *RECORD_TABLES) if name in columns]
    if tables:
        identifiers = sql.SQL(", ").join(sql.Identifier(SCHEMA, table) for table in tables)
        await conn.execute(sql.SQL("lock table {} in share mode").format(identifiers))


async def _read_sequence(conn: psycopg.AsyncConnection, name: str) -> tuple[int, bool]:
    query = sql.SQL("select last_value, is_called from {}").format(sql.Identifier(SCHEMA, name))
    [(last_value, is_called)] = await _fetch(conn, query)
    return last_value, is_called


async def _read_entity_rows(
    conn: psycopg.AsyncConnection, entity: TrackedEntity, columns: Columns, sequence_value: int | None
) -> EntityRows:
    table_columns = columns.get(entity.table_name)
    if table_columns is None:
        return EntityRows(entity, missing=(entity.table_name,))

    missing = tuple(f"{entity.table_name}.{name}" for name in (entity.id_column, entity.uuid_column) if name not in table_columns)
    defaulted = tuple(name for name in (entity.id_column, entity.uuid_column) if table_columns.get(name))
    rows: list[tuple] = []
    if entity.id_column in table_columns:
        uuid_column = sql.Identifier(entity.uuid_column) if entity.uuid_column in table_columns else sql.SQL("null::uuid")
        query = sql.SQL("select {}, {} from {} order by 1").format(
            sql.Identifier(entity.id_column), uuid_column, sql.Identifier(SCHEMA, entity.table_name)
        )
        rows = await _fetch(conn, query)
    return EntityRows(entity, rows=tuple(rows), missing=missing, defaulted=defaulted, sequence_value=sequence_value)


async def _read_sequences(
    conn: psycopg.AsyncConnection, entity_set: EntitySet
) -> tuple[tuple[SequenceState, ...], dict[tuple[str, str], int]]:
    """Returns the sequences outside the set, and the last value issued for each column in the set."""
    set_tables = {entity.table_name for entity in entity_set.entities}
    outside: list[SequenceState] = []
    issued: dict[tuple[str, str], int] = {}
    for table, column, sequence, increment in await _fetch(conn, _OWNED_SEQUENCES_QUERY, (SCHEMA,)):
        last_value, is_called = await _read_sequence(conn, sequence)
        if table in set_tables:
            if is_called:
                issued[(table, column)] = max(last_value, issued.get((table, column), last_value))
            continue
        query = sql.SQL("select max({}) from {}").format(sql.Identifier(column), sql.Identifier(SCHEMA, table))
        [(highest,)] = await _fetch(conn, query)
        next_value = last_value + increment if is_called else last_value
        outside.append(SequenceState(table, column, sequence, next_value, highest))
    return tuple(outside), issued


async def read_sead_state(conn: psycopg.AsyncConnection, entity_set: EntitySet, *, with_sequences: bool) -> SeadState:
    """Reads the rows of every entity type and the two record tables.

    ``with_sequences`` also reads the sequences. The backfill needs them; the coverage check
    does not, so a role that may only read tables can run it.
    """
    columns = await _read_columns(conn)
    sequences, issued = await _read_sequences(conn, entity_set) if with_sequences else ((), {})
    entities = [
        await _read_entity_rows(conn, entity, columns, issued.get((entity.table_name, entity.id_column))) for entity in entity_set.entities
    ]

    needed = {
        ENTITY_TYPES_TABLE: ("tracked_entity_type_id", "entity_type", "table_name", "uuid_column_name"),
        RECORDS_TABLE: ("tracked_entity_type_id", "entity_uuid"),
    }
    missing: list[str] = []
    for table, names in needed.items():
        if table in columns:
            missing += [f"{table}.{name}" for name in names if name not in columns[table]]
        else:
            missing.append(table)
    incomplete = {name.split(".")[0] for name in missing}

    entity_types: list[tuple] = []
    records: list[tuple] = []
    if ENTITY_TYPES_TABLE not in incomplete:
        entity_types = await _fetch(conn, "select entity_type, table_name, uuid_column_name from public.tbl_tracked_entity_types")
        if RECORDS_TABLE not in incomplete:
            records = await _fetch(
                conn,
                "select t.entity_type, r.entity_uuid from public.tbl_submission_tracked_entities r "
                "join public.tbl_tracked_entity_types t using (tracked_entity_type_id)",
            )

    return SeadState(
        entities=tuple(entities),
        sequences=sequences,
        entity_types=tuple(EntityType(*row) for row in entity_types),
        records=tuple(records),
        missing_record_tables=tuple(missing),
    )
