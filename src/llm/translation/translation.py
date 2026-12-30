"""Translate batches of labels into search terms."""

import asyncio
import json
import math
from dataclasses import dataclass
from typing import Any, Protocol

from loguru import logger

from src.configuration import ConfigValue
from src.llm.providers.provider import LLMUnavailableError
from src.llm.translation.cache import TranslationCache, TranslationCacheKey


class TranslationProvider(Protocol):
    async def resolve_model(self, deadline: float | None = None) -> str: ...

    async def complete_translation(
        self, model_id: str, instructions: str, payload: str, options: dict[str, Any], deadline: float
    ) -> str | None: ...


@dataclass
class TranslationResult:
    target_language: str
    terms_by_label: dict[str, list[str]]
    missing_labels: list[str]


def create_translation_deadline() -> float:
    """Create one absolute deadline for a reconciliation request."""
    seconds = ConfigValue("llm.translation_timeout_seconds", default=15).resolve()
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("llm.translation_timeout_seconds must be a positive finite number.")
    return asyncio.get_running_loop().time() + seconds


def _read_terms(content: str | None, requested: dict[str, str]) -> dict[str, list[str]]:
    try:
        response = json.loads(content) if content else None
    except (ValueError, RecursionError):
        return {}
    if not isinstance(response, dict):
        return {}

    translated: dict[str, list[str]] = {}
    for key in requested:
        values = response.get(key)
        if isinstance(values, list):
            terms = [term for value in values if isinstance(value, str) and (term := value.strip())]
            if 1 <= len(terms) <= 3:
                translated[key] = terms
    return translated


class TranslationService:
    """Translate distinct labels using one shared deadline and a persistent cache."""

    def __init__(self, provider: TranslationProvider, cache: TranslationCache) -> None:
        self.provider = provider
        self.cache = cache

    async def translate_batch(
        self,
        labels: list[str],
        *,
        entity_type: str,
        source_language: str,
        context: str,
        hints: list[str] | None,
        deadline: float,
    ) -> TranslationResult:
        """Return translated terms and the distinct labels without usable terms."""
        target_language: str = ConfigValue("llm.translation_target_lang", default="en").resolve() or "en"
        unique_labels = list(dict.fromkeys(labels))
        if not unique_labels:
            return TranslationResult(target_language, {}, [])

        prompt = ConfigValue("llm.prompts.translation", mandatory=True).resolve()
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("llm.prompts.translation must be a nonblank string.")
        instructions = prompt.format(source_lang=source_language, target_lang=target_language, context=context)
        configured_options = ConfigValue("llm.openai.options", default={}).resolve()
        if not isinstance(configured_options, dict):
            raise ValueError("llm.openai.options must be a mapping.")
        options: dict[str, Any] = dict(configured_options)
        options["stream"] = False
        effective_hints = tuple(hints) if hints is not None else None

        try:
            async with asyncio.timeout_at(deadline):
                if asyncio.get_running_loop().time() >= deadline:
                    raise LLMUnavailableError("The LLM deadline has expired.")
                model_id = await self.provider.resolve_model(deadline)
        except TimeoutError:
            raise LLMUnavailableError("The LLM deadline has expired.") from None

        keys = {
            label: TranslationCacheKey(
                label=label,
                source_language=source_language,
                target_language=target_language,
                entity_type=entity_type,
                instructions=instructions,
                model_id=model_id,
                hints=effective_hints,
                options=options,
            )
            for label in unique_labels
        }
        translated: dict[str, list[str]] = {}
        requested: dict[str, str] = {}
        for index, label in enumerate(unique_labels):
            if asyncio.get_running_loop().time() >= deadline:
                raise LLMUnavailableError("The LLM deadline has expired.")
            terms = await self.cache.get(keys[label])
            if terms is None:
                requested[f"q{index}"] = label
            else:
                translated[label] = terms
        if asyncio.get_running_loop().time() >= deadline:
            raise LLMUnavailableError("The LLM deadline has expired.")

        for attempt in range(2):
            if not requested:
                break
            payload: dict[str, Any] = {"labels": requested}
            if effective_hints is not None:
                payload["sead_labels"] = list(effective_hints)
            try:
                async with asyncio.timeout_at(deadline):
                    if asyncio.get_running_loop().time() >= deadline:
                        raise LLMUnavailableError("The LLM deadline has expired.")
                    answer = await self.provider.complete_translation(
                        model_id, instructions, json.dumps(payload, ensure_ascii=False), options, deadline
                    )
            except (LLMUnavailableError, TimeoutError) as exc:
                if attempt == 0:
                    if isinstance(exc, LLMUnavailableError):
                        raise
                    raise LLMUnavailableError("The LLM deadline has expired.") from None
                logger.warning("Translation retry failed or exceeded its deadline.")
                break

            for key, terms in _read_terms(answer, requested).items():
                label = requested[key]
                await self.cache.set(keys[label], terms)
                translated[label] = terms
            requested = {key: label for key, label in requested.items() if label not in translated}

        missing_labels = [label for label in unique_labels if label not in translated]
        if missing_labels:
            logger.warning("Translation returned no usable terms for {} labels.", len(missing_labels))
        return TranslationResult(
            target_language,
            {label: translated[label] for label in unique_labels if label in translated},
            missing_labels,
        )
