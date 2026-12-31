import asyncio
from typing import Any, Type

from loguru import logger
from psycopg import sql

from src.configuration import ConfigValue, get_config_provider, get_connection
from src.llm.providers.openai import OpenAIProvider
from src.llm.translation import TranslationCache, TranslationResult, TranslationService, create_translation_deadline
from src.strategies.strategy import ReconciliationStrategy, Strategies
from src.utility import SOURCE_LANGUAGE_PROPERTY_ID, is_marked_for_reconciliation


class UnsupportedReconciliationTypeError(ValueError):
    """Raised when a query names an unregistered reconciliation type."""


class UnsupportedSourceLanguageError(ValueError):
    """Raised when a type does not support a requested source language."""


def _query_properties(query: dict[str, Any]) -> dict[str, Any]:
    return {p["pid"]: p["v"] for p in query.get("properties", []) if "pid" in p and "v" in p}


async def _read_label_hints(entity_type: str) -> list[str]:
    """Read distinct, nonblank labels from the type's generated authority view."""
    statement = sql.SQL("select distinct label from {} where label is not null and btrim(label) <> '' order by label").format(
        sql.Identifier("authority", entity_type)
    )
    async with get_connection() as connection:
        async with connection.cursor() as cursor:
            await cursor.execute(statement)
            rows = await cursor.fetchall()
    return [row[0] for row in rows]


async def _translate_queries(queries: dict[str, Any]) -> dict[tuple[str, str], TranslationResult]:
    groups: dict[tuple[str, str], list[str]] = {}
    settings: dict[tuple[str, str], dict[str, Any]] = {}
    for query in queries.values():
        label = query.get("query") or ""
        if not label.strip():
            continue
        properties = _query_properties(query)
        if SOURCE_LANGUAGE_PROPERTY_ID not in properties or properties[SOURCE_LANGUAGE_PROPERTY_ID] == "en":
            continue
        source_language = properties[SOURCE_LANGUAGE_PROPERTY_ID]
        entity_type = query.get("type")
        if not entity_type:
            raise ValueError("Missing 'type' in query")
        strategy_cls = Strategies.items.get(entity_type)
        if not strategy_cls:
            raise UnsupportedReconciliationTypeError(f"Unknown query type '{entity_type}' in query")
        entity_config = getattr(strategy_cls(), "entity_config", {})
        translation = entity_config.get("translation") if is_marked_for_reconciliation(entity_config) else None
        if (
            not isinstance(source_language, str)
            or not isinstance(translation, dict)
            or source_language not in translation["source_languages"]
        ):
            raise UnsupportedSourceLanguageError(f"Source language is not supported for reconciliation type '{entity_type}'")
        group = (entity_type, source_language)
        groups.setdefault(group, []).append(label)
        settings[group] = translation

    if not groups:
        return {}
    deadline = create_translation_deadline()
    if ConfigValue("llm.provider").resolve() != "openai":
        raise ValueError("Query translation requires the openai LLM provider")
    service = TranslationService(OpenAIProvider(), TranslationCache("cache/translations"))
    results: dict[tuple[str, str], TranslationResult] = {}
    for (entity_type, source_language), labels in groups.items():
        translation = settings[(entity_type, source_language)]
        hints = None
        if translation["label_hints"]:
            async with asyncio.timeout_at(deadline):
                hints = await _read_label_hints(entity_type)
        results[(entity_type, source_language)] = await service.translate_batch(
            list(dict.fromkeys(labels)),
            entity_type=entity_type,
            source_language=source_language,
            context=translation["context"],
            hints=hints,
            deadline=deadline,
        )
    return results


async def reconcile_queries(queries: dict[str, Any]) -> dict[str, Any]:

    default_query_limit: int = get_config_provider().get_config().get("options:default_query_limit") or 10

    results: dict[str, Any] = {}
    translations = await _translate_queries(queries)

    logger.info(f"Processing {len(queries)} reconciliation queries")

    for query_id, query in queries.items():
        logger.info(f"Processing query {query_id}: type={query.get('type')}, limit={query.get('limit')}")

        if not (query.get("query") or "").strip():
            logger.info(f"Empty query for {query_id}, returning empty results")
            results[query_id] = {"result": []}
            continue

        if not query.get("type"):
            logger.error(f"Missing 'type' in query {query_id}")
            raise ValueError("Missing 'type' in query")

        entity_type: str = query.get("type")
        logger.info(f"Query {query_id} entity type: {entity_type}")

        if not Strategies.items.get(entity_type):
            logger.error(f"Unknown query type '{entity_type}' in query {query_id}. Available types: {list(Strategies.items.keys())}")
            raise UnsupportedReconciliationTypeError(f"Unknown query type '{entity_type}' in query")

        strategy_cls: Type[ReconciliationStrategy] | None = Strategies.items.get(entity_type)
        if not strategy_cls:
            raise UnsupportedReconciliationTypeError(f"Unknown entity type: {entity_type}")
        strategy: ReconciliationStrategy = strategy_cls()
        logger.info(f"Created strategy for {entity_type}: {type(strategy).__name__}")

        properties = _query_properties(query)
        source_language = properties.pop(SOURCE_LANGUAGE_PROPERTY_ID, None)
        limit = query.get("limit") if query.get("limit") is not None else default_query_limit
        translation = translations.get((entity_type, source_language))
        if translation is not None:
            label = query["query"]
            if label in translation.missing_labels:
                logger.warning("Omitting query {} because translation returned no usable terms.", query_id)
                continue
            terms = translation.terms_by_label[label]
            candidates = await strategy.find_translated_candidates(label, terms, properties, limit)
            results[query_id] = {
                "result": candidates,
                "translation": {
                    "source_language": source_language,
                    "target_language": translation.target_language,
                    "terms": terms,
                },
            }
        else:
            candidate_data = await strategy.find_candidates(query=query.get("query"), properties=properties, limit=limit)
            candidates = strategy.as_candidates(candidate_data, query.get("query", ""), properties)
            results[query_id] = {"result": candidates}

        # Log summary with match counts and score ranges
        if candidates:
            match_count = sum(1 for c in candidates if c.get("match"))
            scores = [c["score"] for c in candidates]
            logger.info(
                f"Found {len(candidates)} candidates for query {query_id}: "
                f"{match_count} auto-matches, scores: {min(scores):.1f}%-{max(scores):.1f}%"
            )
        else:
            logger.info(f"Found 0 candidates for query {query_id}")

    logger.info(f"Reconciliation completed with {len(results)} results")
    return results
