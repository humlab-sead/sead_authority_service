from abc import ABC
from typing import Any

from loguru import logger

from src.configuration import ConfigValue
from src.record_identifiers import format_record_uri
from src.utility import Registry, resolve_specification

from . import StrategySpecification
from .query import BaseRepository


class ReconciliationStrategy(ABC):
    """Abstract base class for entity-specific reconciliation strategies"""

    repository_cls: type[BaseRepository] = BaseRepository
    support_status: str | None = None

    def __init__(
        self,
        specification: StrategySpecification | str | None = None,
        repository_or_cls: type[BaseRepository] | BaseRepository | None = None,
    ) -> None:

        self.specification: StrategySpecification = resolve_specification(specification=specification or self.key)
        self.entity_config: dict[str, Any] = ConfigValue(f"table_specs.{self.key}").resolve() or {}
        self.repository_instance_or_cls: type[BaseRepository] | BaseRepository | None = repository_or_cls or self.repository_cls
        self.repository: BaseRepository | None = None

    @property
    def key(self) -> str:
        """Return the unique key for this strategy, if registered, else 'unknown'"""
        return getattr(self, "_registry_key", "unknown")

    def get_repository(self) -> BaseRepository:
        """Return an instance of the query proxy for this strategy"""
        if not self.repository:
            if isinstance(self.repository_instance_or_cls, BaseRepository):
                self.repository = self.repository_instance_or_cls
            elif self.repository_instance_or_cls is not None:
                self.repository = self.repository_instance_or_cls(self.specification)
            else:
                raise ValueError(f"No proxy configured for strategy {self.key}")
        return self.repository

    def get_entity_id_field(self) -> str:
        """Return the ID field name for this entity type"""
        return self.specification["id_field"]

    def get_label_field(self) -> str:
        """Return the label field name for this entity type"""
        return self.specification["label_field"]

    def get_id_path(self) -> str:
        """Return the URL path segment for this entity type"""
        return self.specification["key"]

    def get_display_name(self) -> str:
        """Return human-readable display name for this entity type"""
        if "display_name" in self.specification:
            return self.specification["display_name"]
        return self.key.replace("_", " ").title()

    def get_properties_meta(self) -> list[dict[str, str]]:
        """Return metadata for entity-specific properties used in enhanced reconciliation"""
        return self.specification.get("properties", [])

    def get_property_settings(self) -> dict[str, dict[str, Any]]:
        """Return OpenRefine-specific settings for properties (optional override for type-specific settings)"""
        return self.specification.get("property_settings", {})

    def as_candidate(self, entity_data: dict[str, Any], query: str) -> dict[str, Any]:
        """Convert entity data to OpenRefine candidate format"""

        auto_accept_threshold: float = ConfigValue("options:auto_accept_threshold").resolve() or 0.85
        id_base: str = ConfigValue("options:id_base").resolve() or ""

        entity_id: str = entity_data[self.get_entity_id_field()]
        label: str = entity_data[self.get_label_field()]
        score = float(entity_data.get("name_sim", 0))
        score_percent = min(100.0, round(score * 100, 2))
        is_match = bool(label.lower() == query.lower() or score >= auto_accept_threshold)

        candidate: dict[str, Any] = {
            "id": format_record_uri(id_base, self.get_id_path(), entity_id),
            "name": label,
            "score": score_percent,
            "match": is_match,
            "type": [{"id": self.get_id_path(), "name": label}],
        }

        # Add additional metadata if available
        if "distance_km" in entity_data:
            candidate["distance_km"] = round(entity_data["distance_km"], 2)

        # Log candidate details for debugging
        logger.debug(
            f"Candidate: query='{query}' → name='{label}' | "
            f"score={score_percent}% (threshold={auto_accept_threshold*100}%) | "
            f"match={is_match} | id={entity_id}"
        )

        return candidate

    def as_candidates(
        self, entity_data: list[dict[str, Any]], query: str, properties: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """Converts one query result to candidates.

        Specialized strategies can override this to inspect the whole result at once,
        for example to suppress matches shared by duplicate labels. `properties` carries
        the request's property hints for strategies that use them.
        """
        _ = properties
        return [self.as_candidate(row, query) for row in entity_data]

    async def find_candidates(self, query: str, properties: None | dict[str, Any] = None, limit: int = 10) -> list[dict[str, Any]]:
        """Find candidate matches for the given query

        This method should be implemented by subclasses to provide entity-specific
        candidate retrieval logic.

        Default implementations find candidates based on fuzzy name matching.
        """
        properties = properties or {}

        candidates: list[dict] = await self._find_candidates(query, properties, limit, self.get_repository())

        return sorted(candidates, key=lambda x: x.get("name_sim", x.get("score", 0)), reverse=True)[:limit]

    async def find_translated_candidates(
        self, query: str, terms: list[str], properties: dict[str, Any], limit: int
    ) -> list[dict[str, Any]]:
        """Merge original and translated searches without changing original match decisions."""
        threshold: float = ConfigValue("options:auto_accept_threshold").resolve() or 0.85
        merged: dict[Any, dict[str, Any]] = {}
        id_field = self.get_entity_id_field()

        for search_text, translated in [(query, False), *((term, True) for term in terms)]:
            rows = await self.find_candidates(query=search_text, properties=properties, limit=limit)
            candidates = self.as_candidates(rows, search_text, properties)
            for row, candidate in zip(rows, candidates):
                entity_id = row[id_field]
                previous = merged.get(entity_id)
                if not translated:
                    if previous is None or candidate["score"] > previous["score"]:
                        merged[entity_id] = candidate
                    continue

                score = round(candidate["score"] * (threshold - 0.05), 2)
                if previous is None:
                    merged[entity_id] = {**candidate, "score": score, "match": False, "matched_term": search_text}
                elif score > previous["score"]:
                    previous["score"] = score
                    previous["matched_term"] = search_text

        return sorted(merged.values(), key=lambda candidate: candidate["score"], reverse=True)[:limit]

    async def find_interactive_candidates(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        """Find candidates for interactive search using the strategy's regular search."""
        return await self.find_candidates(query=query, properties={}, limit=limit)

    async def suggest_candidates(self, prefix: str, limit: int = 10) -> list[dict[str, Any]]:
        """Find autocomplete candidates for a text prefix."""
        return await self.find_candidates(query=prefix, properties={}, limit=limit)

    async def _find_candidates(self, query, properties, limit, proxy) -> list[dict]:
        """Internal method to find candidates, can be overridden by subclasses"""
        candidates: list[dict] = []
        alternate_identity_field: str | None = self.specification.get("alternate_identity_field")

        if alternate_identity_field and properties.get(alternate_identity_field, None):
            candidates.extend(await proxy.fetch_by_alternate_identity(properties[alternate_identity_field]))

        candidates.extend(await proxy.find(query, limit))
        return candidates

    async def get_details(self, entity_id: str) -> dict[str, Any] | None:
        """Fetch details for a specific entity."""
        return await self.get_repository().get_details(entity_id)


class StrategyRegistry(Registry):

    items: dict[str, type[ReconciliationStrategy]] = {}

    @classmethod
    def registered_class_hook(cls, fn_or_class: Any, **args) -> Any:
        if args.get("type") != "function":
            if args.get("repository_cls"):
                if hasattr(fn_or_class, "repository_cls"):
                    setattr(fn_or_class, "repository_cls", staticmethod(args["repository_cls"]))
            # Set the attribute on every registration, defaulting to None, so a
            # subclass registered without support= cannot inherit "supported" from
            # its parent class.
            setattr(fn_or_class, "support_status", args.get("support"))
        return fn_or_class


Strategies: StrategyRegistry = StrategyRegistry()  # pylint: disable=invalid-name
