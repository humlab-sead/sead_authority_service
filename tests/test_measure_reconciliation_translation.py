import asyncio
import csv
import hashlib
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import psycopg
import pytest
from openai import AsyncOpenAI, OpenAIError
from openai.pagination import AsyncPage
from openai.types import Model
from openai.types.chat import ChatCompletion

from src.scripts.measure_reconciliation_translation import Batch, RunResult, measure, read_batch
from src.strategies.strategy import ReconciliationStrategy

TERMS = ["hearth", "fireplace", "oven"]


def _client(*responses: ChatCompletion, models: tuple[str, ...] = ("listed-id", "unused-id")) -> Mock:
    client = Mock(spec=AsyncOpenAI)
    client.models.list = AsyncMock(
        return_value=AsyncPage[Model](object="list", data=[Model(id=model, object="model", created=0, owned_by="test") for model in models])
    )
    client.chat.completions.create = AsyncMock(side_effect=responses)
    return client


def _response(terms: dict[str, list[str]] | str, model: str = "response-id") -> ChatCompletion:
    return ChatCompletion.model_validate(
        {
            "id": "test",
            "object": "chat.completion",
            "created": 0,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": terms if isinstance(terms, str) else json.dumps(terms)},
                }
            ],
        }
    )


def _strategy() -> Mock:
    strategy = Mock(spec=ReconciliationStrategy)
    strategy.find_candidates.return_value = []
    return strategy


def _batch() -> Batch:
    return Batch({"q0": "härd", "q1": "ugn"}, "", 2)


def test_read_batch_orders_by_frequency_then_label(tmp_path: Path) -> None:
    path = tmp_path / "input.csv"
    tied = [f"stolphål {i:02}" for i in range(50)]
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["context_type", "other"])
        for label in ["", "  ", *reversed(tied), " härd ", "ugn, keramik", "härd", "ugn, keramik", "härd"]:
            writer.writerow([label, "ignored"])

    batch = read_batch(path)

    assert batch.labels == dict(zip((f"q{i}" for i in range(50)), ["härd", "ugn, keramik", *tied[:48]]))
    assert batch.distinct_labels == 52
    assert batch.csv_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.asyncio
@pytest.mark.parametrize("hints", ["on", "off"])
async def test_measures_200_sequential_searches_with_one_completion(hints: str) -> None:
    labels = {f"q{i}": f"stolphål {i}" for i in range(50)}
    batch = Batch(labels, "", 50)
    client = _client(_response(dict.fromkeys(labels, TERMS)))
    strategy = _strategy()
    read_hints = AsyncMock(return_value=["Hearth", "Oven"])
    result = RunResult(hints, "loaded", 15)
    events: list[tuple[str, str]] = []

    async def find_candidates(query: str, properties: dict, limit: int) -> list:
        assert properties == {} and limit == 3
        events.append(("start", query))
        await asyncio.sleep(0)
        events.append(("finish", query))
        return []

    def as_candidates(rows: list, query: str, properties: dict) -> list:
        assert rows == [] and properties == {}
        events.append(("convert", query))
        return []

    strategy.find_candidates.side_effect = find_candidates
    strategy.as_candidates.side_effect = as_candidates
    await measure(batch, "prompt", client, strategy, read_hints, result, temperature=0.1, max_tokens=4096)

    expected_queries = [query for label in labels.values() for query in [label, *TERMS]]
    assert events == [(event, query) for query in expected_queries for event in ("start", "finish", "convert")]
    assert result.status == "complete"
    assert (result.translated_labels, result.usable_terms, result.original_searches, result.term_searches) == (50, 150, 50, 150)
    assert result.combined_seconds == result.translation_seconds + result.original_search_seconds + result.term_search_seconds
    assert result.model_list_calls == result.completion_calls == 1
    client.models.list.assert_awaited_once()
    client.chat.completions.create.assert_awaited_once()
    assert (result.listed_models, result.listed_model_id, result.response_model_ids) == (2, "listed-id", ["response-id"])
    completion = client.chat.completions.create.await_args.kwargs
    assert completion["model"] == "listed-id"
    system, user = completion["messages"]
    assert system == {"role": "system", "content": "prompt"}
    expected_payload: dict[str, dict[str, str] | list[str]] = {"labels": labels}
    if hints == "on":
        read_hints.assert_awaited_once()
        expected_payload["sead_labels"] = ["Hearth", "Oven"]
    else:
        read_hints.assert_not_awaited()
    assert json.loads(user["content"]) == expected_payload


@pytest.mark.asyncio
async def test_retries_only_missing_terms_with_the_listed_id() -> None:
    client = _client(_response({"q0": [" hearth "], "q1": []}), _response({"q1": ["oven"]}, model="second-id"))
    strategy = _strategy()
    result = RunResult("off", "loaded", 15)

    await measure(_batch(), "prompt", client, strategy, AsyncMock(), result, temperature=0.1, max_tokens=4096)

    first, retry = [call.kwargs for call in client.chat.completions.create.await_args_list]
    client.models.list.assert_awaited_once()
    assert first["model"] == retry["model"] == "listed-id"
    assert json.loads(retry["messages"][1]["content"]) == {"labels": {"q1": "ugn"}}
    assert result.status == "complete"
    assert result.response_model_ids == ["response-id", "second-id"]
    assert (result.completion_calls, result.original_searches, result.term_searches) == (2, 2, 2)
    assert [call.kwargs["query"] for call in strategy.find_candidates.await_args_list] == ["härd", "hearth", "ugn", "oven"]


@pytest.mark.asyncio
async def test_retry_uses_the_same_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    loop = asyncio.get_running_loop()
    real_clock = loop.time
    offset = 0.0
    client = _client()
    strategy = _strategy()
    result = RunResult("off", "loaded", 15)

    async def complete(**kwargs: object) -> ChatCompletion:  # pylint: disable=unused-argument
        nonlocal offset
        offset += 10
        if client.chat.completions.create.await_count == 1:
            return _response({"q0": ["hearth"]})
        return _response({"q1": ["oven"]})

    client.chat.completions.create.side_effect = complete
    with monkeypatch.context() as patch:
        patch.setattr(loop, "time", lambda: real_clock() + offset)
        await measure(_batch(), "prompt", client, strategy, AsyncMock(), result, temperature=0.1, max_tokens=4096)

    assert result.status == "timeout"
    assert result.completion_calls == 2
    assert result.translation_seconds >= 15
    assert result.combined_seconds is None
    strategy.find_candidates.assert_not_awaited()


@pytest.mark.asyncio
async def test_deadline_interrupts_model_discovery() -> None:
    client = _client()
    strategy = _strategy()
    client.models.list.side_effect = asyncio.Event().wait
    result = RunResult("off", "just-loaded", 0.01)

    await measure(_batch(), "prompt", client, strategy, AsyncMock(), result, temperature=0.1, max_tokens=4096)

    assert result.status == "timeout"
    assert result.model_list_calls == 1
    client.chat.completions.create.assert_not_awaited()
    strategy.find_candidates.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("models", [(), (" ", "unused-id")])
async def test_no_completion_for_empty_list_or_unusable_first_id(models: tuple[str, ...]) -> None:
    client = _client(models=models)
    strategy = _strategy()
    result = RunResult("off", "loaded", 15)

    await measure(_batch(), "prompt", client, strategy, AsyncMock(), result, temperature=0.1, max_tokens=4096)

    assert result.status == "llm_error"
    assert result.listed_models == len(models)
    assert result.combined_seconds is None
    client.chat.completions.create.assert_not_awaited()
    strategy.find_candidates.assert_not_awaited()


@pytest.mark.asyncio
async def test_partial_translation_is_not_a_complete_run() -> None:
    client = _client(_response({"q0": ["hearth"]}), _response("not json"))
    strategy = _strategy()
    result = RunResult("off", "loaded", 15)

    await measure(_batch(), "prompt", client, strategy, AsyncMock(), result, temperature=0.1, max_tokens=4096)

    assert result.status == "malformed_output"
    assert result.combined_seconds is None
    assert (result.completion_calls, result.translated_labels, result.usable_terms) == (2, 1, 1)
    strategy.find_candidates.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["llm_error", "database_error"])
async def test_dependency_failures_do_not_record_server_messages(failure: str) -> None:
    client = _client(_response({"q0": ["hearth"], "q1": ["oven"]}))
    strategy = _strategy()
    result = RunResult("on", "loaded", 15)
    if failure == "llm_error":
        client.chat.completions.create.side_effect = OpenAIError("private response body")
    else:
        strategy.find_candidates.side_effect = psycopg.OperationalError("private database response")

    await measure(_batch(), "prompt", client, strategy, AsyncMock(return_value=["Hearth"]), result, temperature=0.1, max_tokens=4096)

    assert result.status == failure
    assert result.error == ("OpenAIError" if failure == "llm_error" else "OperationalError")
    assert result.combined_seconds is None
    assert result.original_searches == result.term_searches == 0
