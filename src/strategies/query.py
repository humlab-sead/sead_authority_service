from abc import ABC, abstractmethod
from typing import Any, Literal, Mapping, Sequence, TypeAlias, Union, overload

import psycopg
from loguru import logger
from psycopg.rows import dict_row, tuple_row

from src.configuration.resolve import ConfigValue
from src.configuration.setup import get_connection
from src.utility import resolve_specification

from . import StrategySpecification

Params: TypeAlias = Union[Sequence[Any], Mapping[str, Any]]
DictRow: TypeAlias = dict[str, Any]
TupleRow: TypeAlias = tuple[Any, ...]


class AbstractRepository(ABC):
    """Abstract base class for entity-specific query proxies"""

    def __init__(self, specification: StrategySpecification | str, **kwargs) -> None:  # pylint: disable=unused-argument
        self.specification: StrategySpecification = resolve_specification(specification)
        self.config: dict[str, Any] = ConfigValue("table_specs." + self.specification["key"]).resolve() or {}

    @property
    def key(self) -> str:
        """Return the unique key for this query proxy"""
        return self.specification["key"]

    @abstractmethod
    async def find(self, name: str, limit: int = 10, **kwargs) -> list[dict[str, Any]]:
        """Perform (possibly) fuzzy name search"""

    @abstractmethod
    async def get_details(self, entity_id: str, **kwargs) -> dict[str, Any] | None:
        """Fetch details for a specific entity by ID"""

    @abstractmethod
    async def fetch_by_alternate_identity(self, alternate_identity: str, **kwargs) -> list[dict[str, Any]]:
        """Fetch entity by alternate identity"""

    def get_sql_queries(self) -> dict[str, str]:
        """Return the SQL queries defined in the specification"""
        return self.specification.get("sql_queries", {})

    def get_sql_query(self, key: str) -> str:
        """Return the SQL query defined in the specification for a given key."""
        return self.get_sql_queries().get(key, "")

    def get_find_fuzzy_sql(self) -> str:
        """Return the SQL query for fuzzy finding entities"""
        sql: str = self.get_sql_queries().get("fuzzy_find_sql", "")
        if not sql:
            sql = f"select * from authority.fuzzy_{self.key}(%(q)s::text, %(n)s::int);"
        return sql


class BaseRepository(AbstractRepository):

    def __init__(self, specification: StrategySpecification | str, **kwargs) -> None:
        super().__init__(specification, **kwargs)
        self.connection: psycopg.AsyncConnection | None = kwargs.get("connection")
        self.row_factories: dict[str, Any] = {
            "dict": dict_row,
            "tuple": tuple_row,
        }

    # async def __aenter__(self) -> Self:
    #     if not self.connection:
    #         self.connection = await get_connection()
    #     return self

    # async def __aexit__(self, exc_type, exc_value, traceback) -> None:
    #     if self.connection:
    #         await self.connection.close()
    #         self.connection = None

    @overload
    async def fetch_all(self, sql: str, params: Params | None = None, *, row_factory: Literal["dict"] = "dict") -> list[DictRow]: ...

    @overload
    async def fetch_all(self, sql: str, params: Params | None = None, *, row_factory: Literal["tuple"]) -> list[TupleRow]: ...

    async def fetch_all(
        self, sql: str, params: Params | None = None, *, row_factory: Literal["dict", "tuple"] = "dict"
    ) -> list[DictRow] | list[TupleRow]:
        async with get_connection() as connection:
            async with connection.cursor(row_factory=self.row_factories[row_factory]) as cursor:
                await cursor.execute(sql.strip(), params)  # type: ignore
                rows: list[Any] = await cursor.fetchall()
                if row_factory == "tuple":
                    return list(rows)
                return [d if isinstance(d, dict) else dict(d) for d in rows]

    @overload
    async def fetch_one(self, sql: str, params: Params | None = None, *, row_factory: Literal["dict"] = "dict") -> DictRow | None: ...

    @overload
    async def fetch_one(self, sql: str, params: Params | None = None, *, row_factory: Literal["tuple"]) -> TupleRow | None: ...

    async def fetch_one(
        self, sql: str, params: Params | None = None, *, row_factory: Literal["dict", "tuple"] = "dict"
    ) -> DictRow | TupleRow | None:
        async with get_connection() as connection:
            async with connection.cursor(row_factory=self.row_factories[row_factory]) as cursor:
                await cursor.execute(sql.strip(), params)  # type: ignore
                row: Any = await cursor.fetchone()
                if not row:
                    return None
                if row_factory == "tuple":
                    return row
                return row if isinstance(row, dict) else dict(row)

    def get_details_sql(self) -> str:
        """Return the SQL query for fetching detailed information for a given entity ID."""
        return self.get_sql_query("details_sql")

    async def get_details(self, entity_id: str, **kwargs) -> dict[str, Any] | None:  # pylint: disable=unused-argument
        """Fetch the details of one entity.

        Returns None when the ID is not a number or no row has it. Database errors are raised,
        so callers do not report a failed query as a missing record.
        """
        try:
            return await self.fetch_one(self.get_details_sql(), {"id": int(entity_id)})
        except ValueError as e:
            logger.warning(f"Invalid entity_id {entity_id}: {e}")
            return None

    async def find(self, name: str, limit: int = 10, **kwargs) -> list[dict[str, Any]]:
        """Perform fuzzy name search, binding optional parent context when the query uses it."""
        sql: str = self.get_find_fuzzy_sql()
        params: dict[str, Any] = {"q": name, "n": limit}
        if self.specification.get("reconciliation") in ("simple", "lookup"):
            params["label_threshold"] = ConfigValue("options:reconciliation:label_threshold").resolve()
            params["description_threshold"] = ConfigValue("options:reconciliation:description_threshold").resolve()
        if "%(context)s" in sql:
            params["context"] = _bound_context(kwargs.get("context"))
        return await self.fetch_all(sql, params)

    async def find_by_prefix(self, prefix: str, limit: int = 10) -> list[dict[str, Any]]:
        """Find rows whose normalized label starts with a prefix."""
        query = self.get_sql_query("prefix_find_sql")
        if not query:
            raise ValueError(f"No prefix search query is configured for '{self.key}'")
        return await self.fetch_all(query, {"q": prefix, "n": limit})

    def get_find_label_substring_sql(self) -> str:
        """Return SQL that finds configured-view labels containing normalized query text."""
        return f"""
            with params as (
                select authority.immutable_unaccent(lower(btrim(%(q)s::text)))::text as q
            ),
            matches as (
                select
                    s.*,
                    greatest(
                        case when s.norm_label = pq.q then 1.0
                             else similarity(s.norm_label, pq.q)
                        end,
                        0.0001
                    ) as label_sim,
                    greatest(
                        case when s.norm_label = pq.q then 1.0
                             else similarity(s.norm_label, pq.q)
                        end,
                        0.0001
                    ) as name_sim
                from authority.{self.key} as s
                cross join params as pq
                where s.norm_label like (
                    '%%' || replace(
                        replace(
                            replace(pq.q, chr(92), chr(92) || chr(92)),
                            '%%', chr(92) || '%%'
                        ),
                        '_', chr(92) || '_'
                    ) || '%%'
                ) escape chr(92)
            )
            select
                matches.*,
                count(*) over (partition by matches.norm_label) > 1 as label_ambiguous
            from matches
            order by name_sim desc, label
            limit %(n)s
        """

    async def find_by_label_substring(self, substring: str, limit: int = 10) -> list[dict[str, Any]]:
        """Find configured-view rows whose normalized labels contain the query text."""
        if not substring.strip():
            raise ValueError("A label substring is required")
        return await self.fetch_all(self.get_find_label_substring_sql(), {"q": substring, "n": limit})

    async def fetch_by_alternate_identity(self, alternate_identity: str, **kwargs) -> list[dict[str, Any]]:
        """Fetch entity by alternate identity, binding optional parent context when the query uses it."""
        sql: str = self.get_sql_query("alternate_identity_sql")
        if not sql:
            return []
        params: dict[str, Any] = {"alternate_identity": alternate_identity}
        if "%(context)s" in sql:
            params["context"] = _bound_context(kwargs.get("context"))
        return await self.fetch_all(sql, params)


def _bound_context(value: Any) -> str | None:
    """Returns a non-blank context value for a bound SQL parameter, or None."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None
