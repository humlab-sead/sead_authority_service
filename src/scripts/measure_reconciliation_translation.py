"""Time a 50-label translation batch and its sequential feature-type searches."""

import argparse
import asyncio
import csv
import hashlib
import io
import json
import logging
import math
import os
import sys
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from loguru import logger
from openai import APITimeoutError, AsyncOpenAI, DefaultAsyncHttpxClient, OpenAIError

from src.configuration import ConfigValue, get_connection, setup_config_store, shutdown_connection_pool
from src.strategies.configured_classifier import ClassifierSchemaError, initialize_classifiers
from src.strategies.strategy import ReconciliationStrategy, Strategies

BATCH_SIZE = 50
SEARCH_LIMIT = 3


class MeasurementError(ValueError):
    """Reports a benchmark failure without including private inputs or server responses."""


@dataclass(frozen=True)
class Batch:
    labels: dict[str, str]
    csv_sha256: str
    distinct_labels: int


@dataclass
class RunResult:  # pylint: disable=too-many-instance-attributes
    hints: str
    model_state: str
    translation_limit_seconds: float
    status: str = "not_run"
    error: str | None = None
    csv_sha256: str | None = None
    source_distinct_labels: int = 0
    input_labels: int = 0
    label_threshold: float | None = None
    description_threshold: float | None = None
    auto_accept_threshold: float | None = None
    model_list_calls: int = 0
    listed_models: int = 0
    listed_model_id: str | None = None
    completion_calls: int = 0
    response_model_ids: list[str | None] = field(default_factory=list)
    hint_labels: int = 0
    translated_labels: int = 0
    usable_terms: int = 0
    original_searches: int = 0
    term_searches: int = 0
    model_lookup_seconds: float = 0.0
    hints_seconds: float = 0.0
    completion_seconds: float = 0.0
    translation_seconds: float = 0.0
    original_search_seconds: float = 0.0
    term_search_seconds: float = 0.0
    combined_seconds: float | None = None


def read_batch(path: Path) -> Batch:
    """Select the 50 most frequent trimmed labels and break ties by label."""
    data = path.read_bytes()
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if "context_type" not in (reader.fieldnames or []):
        raise MeasurementError("CSV has no context_type column.")
    counts = Counter(label for row in reader if (label := (row["context_type"] or "").strip()))
    if len(counts) < BATCH_SIZE:
        raise MeasurementError("CSV must contain at least 50 distinct nonblank context_type labels.")
    selected = sorted(counts, key=lambda label: (-counts[label], label))[:BATCH_SIZE]
    return Batch({f"q{index}": label for index, label in enumerate(selected)}, hashlib.sha256(data).hexdigest(), len(counts))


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


async def _translate(
    batch: Batch,
    prompt: str,
    client: AsyncOpenAI,
    read_hints: Callable[[], Awaitable[list[str]]],
    result: RunResult,
    *,
    temperature: float,
    max_tokens: int,
) -> dict[str, list[str]]:
    clock = asyncio.get_running_loop().time
    started = clock()
    deadline = started + result.translation_limit_seconds
    translated: dict[str, list[str]] = {}
    try:
        async with asyncio.timeout_at(deadline):
            result.model_list_calls += 1
            step = clock()
            try:
                models = (await client.models.list()).data
            finally:
                result.model_lookup_seconds = clock() - step
            result.listed_models = len(models)
            if not isinstance(models, list):
                raise MeasurementError("Model list did not contain a list of models.")
            if not models:
                raise MeasurementError("Model list is empty.")
            model_id = getattr(models[0], "id", None)
            result.listed_model_id = model_id if isinstance(model_id, str) else None
            if not isinstance(model_id, str) or not model_id.strip():
                raise MeasurementError("First listed model has no usable ID.")

            vocabulary: list[str] | None = None
            if result.hints == "on":
                step = clock()
                try:
                    vocabulary = await read_hints()
                finally:
                    result.hints_seconds = clock() - step
                result.hint_labels = len(vocabulary)

            for _ in range(2):
                requested = {key: label for key, label in batch.labels.items() if key not in translated}
                if not requested:
                    break
                payload = {"labels": requested} if vocabulary is None else {"labels": requested, "sead_labels": vocabulary}
                messages = json.dumps(payload, ensure_ascii=False)
                step = clock()
                if step >= deadline:
                    raise TimeoutError
                result.completion_calls += 1
                try:
                    response = await client.chat.completions.create(
                        model=model_id,
                        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": messages}],
                        temperature=temperature,
                        max_tokens=max_tokens,
                        stream=False,
                    )
                finally:
                    result.completion_seconds += clock() - step
                response_id = getattr(response, "model", None)
                result.response_model_ids.append(response_id if isinstance(response_id, str) else None)
                if not isinstance(response_id, str) or not response_id.strip():
                    result.status = "malformed_output"
                    result.error = "Completion did not return a usable model ID."
                    break
                choices = getattr(response, "choices", None)
                message = getattr(choices[0], "message", None) if isinstance(choices, list) and choices else None
                content = getattr(message, "content", None)
                translated.update(_read_terms(content if isinstance(content, str) else None, requested))
            if clock() >= deadline:
                raise TimeoutError
    finally:
        result.translation_seconds = clock() - started
        result.translated_labels = len(translated)
        result.usable_terms = sum(map(len, translated.values()))
    return translated


async def _time_searches(batch: Batch, translated: dict[str, list[str]], strategy: ReconciliationStrategy, result: RunResult) -> None:
    clock = asyncio.get_running_loop().time
    for key, label in batch.labels.items():
        for index, query in enumerate([label, *translated[key]]):
            started = clock()
            try:
                rows = await strategy.find_candidates(query=query, properties={}, limit=SEARCH_LIMIT)
                strategy.as_candidates(rows, query, {})
            finally:
                elapsed = clock() - started
                if index == 0:
                    result.original_search_seconds += elapsed
                else:
                    result.term_search_seconds += elapsed
            if index == 0:
                result.original_searches += 1
            else:
                result.term_searches += 1


async def measure(
    batch: Batch,
    prompt: str,
    client: AsyncOpenAI,
    strategy: ReconciliationStrategy,
    read_hints: Callable[[], Awaitable[list[str]]],
    result: RunResult,
    *,
    temperature: float,
    max_tokens: int,
) -> None:
    """Record translation and successful searches; mark incomplete runs as failures."""
    try:
        translated = await _translate(batch, prompt, client, read_hints, result, temperature=temperature, max_tokens=max_tokens)
        if result.status == "malformed_output":
            return
        if result.translated_labels != len(batch.labels):
            result.status = "malformed_output"
            result.error = "Some labels had no usable terms after one retry."
            return
        await _time_searches(batch, translated, strategy, result)
    except (TimeoutError, APITimeoutError):
        result.status = "timeout"
        result.error = "Translation deadline expired."
    except MeasurementError as exc:
        result.status = "llm_error"
        result.error = str(exc)
    except OpenAIError as exc:
        result.status = "llm_error"
        result.error = type(exc).__name__
    except (psycopg.Error, ClassifierSchemaError) as exc:
        result.status = "database_error"
        result.error = type(exc).__name__
    else:
        result.status = "complete"
        result.combined_seconds = result.translation_seconds + result.original_search_seconds + result.term_search_seconds


async def _read_sead_labels() -> list[str]:
    async with get_connection() as connection, connection.cursor() as cursor:
        await cursor.execute(
            """SELECT DISTINCT label COLLATE "C" AS label FROM authority.feature_type
               WHERE label ~ '[^[:space:]]' ORDER BY label"""
        )
        return [label for (label,) in await cursor.fetchall()]


async def _check_database(label_threshold: float, description_threshold: float) -> None:
    async with get_connection() as connection, connection.cursor() as cursor:
        await cursor.execute("SELECT EXISTS (SELECT 1 FROM authority.feature_type WHERE label ~ '[^[:space:]]')")
        row = await cursor.fetchone()
        if row != (True,):
            raise ClassifierSchemaError("authority.feature_type has no nonblank labels.")
        await cursor.execute(
            "SELECT * FROM authority.fuzzy_feature_type('hearth'::text, 3, %s::double precision, %s::double precision)",
            (label_threshold, description_threshold),
        )
        if not any(column.name == "label_ambiguous" for column in (cursor.description or ())):
            raise ClassifierSchemaError("authority.fuzzy_feature_type is missing label_ambiguous.")


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise MeasurementError(f"Set {name} in the private benchmark environment.")
    return value


def _runtime_settings() -> tuple[str, str]:
    if _require_env("LLM_PROVIDER") != "openai" or _require_env("OPENAI_MODEL") != "default":
        raise MeasurementError("Set LLM_PROVIDER=openai and OPENAI_MODEL=default.")
    url = _require_env("OPENAI_BASE_URL")
    endpoint = urlsplit(url)
    if endpoint.scheme not in ("http", "https") or not endpoint.hostname or endpoint.username is not None:
        raise MeasurementError("OPENAI_BASE_URL must name the intended local HTTP(S) endpoint without credentials.")
    if endpoint.query or endpoint.fragment:
        raise MeasurementError("OPENAI_BASE_URL must not contain a query or fragment.")
    api_key = _require_env("OPENAI_API_KEY")
    for field_name in ("HOST", "PORT", "DBNAME", "USER"):
        _require_env(f"SEAD_AUTHORITY_OPTIONS_DATABASE_{field_name}")
    if os.environ["SEAD_AUTHORITY_OPTIONS_DATABASE_HOST"] != "127.0.0.1":
        raise MeasurementError("Use the disposable database on 127.0.0.1.")
    return url, api_key


def _required_value[T](setting: ConfigValue[T]) -> T:
    value = setting.resolve()
    if value is None:
        raise MeasurementError(f"Missing benchmark setting: {setting.key}")
    return value


async def _run_live(batch: Batch, prompt: str, result: RunResult, url: str, api_key: str) -> None:
    try:
        await setup_config_store(filename=os.getenv("CONFIG_FILE", "config/config.yml"), identity_db_opts_path=None)
        try:
            initialize_classifiers()
            strategy = Strategies.items["feature_type"]()
            strategy.get_repository()
            result.label_threshold = _required_value(ConfigValue[float]("options:reconciliation:label_threshold"))
            result.description_threshold = _required_value(ConfigValue[float]("options:reconciliation:description_threshold"))
            result.auto_accept_threshold = float(ConfigValue("options:auto_accept_threshold").resolve() or 0.85)
            temperature = _required_value(ConfigValue[float]("llm.openai.options.temperature"))
            max_tokens = _required_value(ConfigValue[int]("llm.openai.options.max_tokens"))
            await _check_database(result.label_threshold, result.description_threshold)
            async with AsyncOpenAI(
                base_url=url,
                api_key=api_key,
                max_retries=0,
                timeout=result.translation_limit_seconds,
                http_client=DefaultAsyncHttpxClient(trust_env=False, follow_redirects=False),
            ) as client:
                await measure(
                    batch,
                    prompt,
                    client,
                    strategy,
                    _read_sead_labels,
                    result,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
        finally:
            await shutdown_connection_pool()
    except (psycopg.Error, ClassifierSchemaError) as exc:
        result.status = "database_error"
        result.error = str(exc) if isinstance(exc, ClassifierSchemaError) else type(exc).__name__


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, type=Path)
    parser.add_argument("--prompt", required=True, type=Path)
    parser.add_argument("--hints", required=True, choices=["on", "off"])
    parser.add_argument("--model-state", required=True, choices=["loaded", "just-loaded"], help="Model state confirmed by the operator")
    parser.add_argument("--translation-seconds", type=float, default=15)
    parser.add_argument("--output", required=True, type=Path, help="New JSON report file; existing files are not overwritten")
    args = parser.parse_args(argv)
    if not math.isfinite(args.translation_seconds) or args.translation_seconds <= 0:
        parser.error("--translation-seconds must be positive and finite")

    result = RunResult(args.hints, args.model_state, args.translation_seconds)
    # The service's debug log includes candidate queries, including translated terms.
    logger.disable("src")
    for name in ("openai", "httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)

    try:
        with args.output.open("x", encoding="utf-8") as output:
            try:
                batch = read_batch(args.csv)
                result.csv_sha256 = batch.csv_sha256
                result.source_distinct_labels = batch.distinct_labels
                result.input_labels = len(batch.labels)
                prompt = args.prompt.read_text(encoding="utf-8").strip()
                if not prompt:
                    raise MeasurementError("Prompt file is empty.")
                url, api_key = _runtime_settings()
                asyncio.run(_run_live(batch, prompt, result, url, api_key))
            except (OSError, ValueError, csv.Error, KeyError) as exc:
                result.status = "setup_error"
                result.error = str(exc) if isinstance(exc, MeasurementError) else type(exc).__name__
            json.dump(asdict(result), output, ensure_ascii=False, indent=2)
            output.write("\n")
    except OSError as exc:
        print(f"Cannot write report: {exc.strerror}", file=sys.stderr)
        return 2
    if result.status != "complete":
        print(f"{result.status}: {result.error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
