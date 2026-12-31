from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import psycopg
import pytest

import src.reconcile as reconcile_module
from src.api.model import ReconBatchResponse
from src.configuration import set_config_provider
from src.llm.providers.provider import LLMUnavailableError
from src.llm.translation import TranslationCache
from src.strategies.configured_classifier import ConfiguredClassifierStrategy, initialize_classifiers


class _ConfigProvider:
    def __init__(self, config: dict[str, Any]):
        self._config = config

    def get_config(self) -> dict[str, Any]:
        return self._config


class _RecordingStrategy:
    calls: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []

    async def find_candidates(self, *, query: str, properties: dict[str, Any], limit: int) -> list[dict[str, Any]]:
        self.calls.append({"query": query, "properties": properties, "limit": limit})
        return list(self.candidates)

    def as_candidate(self, data: dict[str, Any], query: str) -> dict[str, Any]:
        return {
            "id": data.get("id"),
            "name": data.get("name"),
            "score": data.get("score", 85.0),
            "match": data.get("match", False),
            "type": data.get("type", []),
            "query": query,
        }

    def as_candidates(
        self,
        entity_data: list[dict[str, Any]],
        query: str,
        properties: dict[str, Any] | None = None,  # pylint: disable=unused-argument
    ) -> list[dict[str, Any]]:
        return [self.as_candidate(data, query) for data in entity_data]


@pytest.mark.asyncio
async def test_reconcile_queries_empty_query_short_circuits(monkeypatch: pytest.MonkeyPatch):
    async def _fake_get_connection():
        return object()

    monkeypatch.setattr(reconcile_module, "get_config_provider", lambda: _ConfigProvider({"options:default_query_limit": 10}))
    monkeypatch.setattr(reconcile_module.Strategies, "items", {"site": _RecordingStrategy}, raising=False)

    _RecordingStrategy.calls = []
    results = await reconcile_module.reconcile_queries({"q0": {"query": "   ", "type": "site"}})
    assert results == {"q0": {"result": []}}
    assert not _RecordingStrategy.calls


@pytest.mark.asyncio
async def test_reconcile_queries_missing_type_raises(monkeypatch: pytest.MonkeyPatch):
    async def _fake_get_connection():
        return object()

    monkeypatch.setattr(reconcile_module, "get_config_provider", lambda: _ConfigProvider({}))
    monkeypatch.setattr(reconcile_module.Strategies, "items", {"site": _RecordingStrategy}, raising=False)

    with pytest.raises(ValueError, match="Missing 'type' in query"):
        await reconcile_module.reconcile_queries({"q0": {"query": "abc"}})


@pytest.mark.asyncio
async def test_reconcile_queries_unknown_type_raises(monkeypatch: pytest.MonkeyPatch):
    async def _fake_get_connection():
        return object()

    monkeypatch.setattr(reconcile_module, "get_config_provider", lambda: _ConfigProvider({}))
    monkeypatch.setattr(reconcile_module.Strategies, "items", {"site": _RecordingStrategy}, raising=False)

    with pytest.raises(ValueError, match="Unknown query type 'nope' in query"):
        await reconcile_module.reconcile_queries({"q0": {"query": "abc", "type": "nope"}})


@pytest.mark.asyncio
async def test_reconcile_queries_builds_properties_and_candidates(monkeypatch: pytest.MonkeyPatch):
    async def _fake_get_connection():
        return object()

    monkeypatch.setattr(reconcile_module, "get_config_provider", lambda: _ConfigProvider({"options:default_query_limit": 7}))
    monkeypatch.setattr(reconcile_module.Strategies, "items", {"site": _RecordingStrategy}, raising=False)

    _RecordingStrategy.calls = []
    _RecordingStrategy.candidates = [{"id": "1", "name": "Site A"}, {"id": "2", "name": "Site B"}]

    queries = {
        "q0": {
            "query": "upp",
            "type": "site",
            "properties": [
                {"pid": "country", "v": "Sweden"},
                {"pid": "missing_v"},
                {"v": "missing_pid"},
            ],
        }
    }

    results = await reconcile_module.reconcile_queries(queries)
    assert results["q0"]["result"] == [
        {"id": "1", "name": "Site A", "score": 85.0, "match": False, "type": [], "query": "upp"},
        {"id": "2", "name": "Site B", "score": 85.0, "match": False, "type": [], "query": "upp"},
    ]
    assert _RecordingStrategy.calls == [{"query": "upp", "properties": {"country": "Sweden"}, "limit": 7}]


@pytest.mark.asyncio
async def test_reconcile_queries_fallback_default_limit(monkeypatch: pytest.MonkeyPatch):
    async def _fake_get_connection():
        return object()

    monkeypatch.setattr(reconcile_module, "get_config_provider", lambda: _ConfigProvider({}))
    monkeypatch.setattr(reconcile_module.Strategies, "items", {"site": _RecordingStrategy}, raising=False)

    _RecordingStrategy.calls = []
    _RecordingStrategy.candidates = []

    await reconcile_module.reconcile_queries({"q0": {"query": "ab", "type": "site"}})
    assert _RecordingStrategy.calls[0]["limit"] == 10


@pytest.mark.asyncio
async def test_reconcile_queries_uses_each_validated_limit(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(reconcile_module, "get_config_provider", lambda: _ConfigProvider({"options:default_query_limit": 10}))
    monkeypatch.setattr(reconcile_module.Strategies, "items", {"site": _RecordingStrategy}, raising=False)

    _RecordingStrategy.calls = []
    _RecordingStrategy.candidates = []

    await reconcile_module.reconcile_queries(
        {
            "q0": {"query": "first", "type": "site", "limit": 1},
            "q1": {"query": "second", "type": "site", "limit": 500},
        }
    )

    assert [call["limit"] for call in _RecordingStrategy.calls] == [1, 500]


@pytest.mark.asyncio
async def test_reconcile_queries_covers_strategy_cls_none_branch(monkeypatch: pytest.MonkeyPatch):
    class _FlakyItems:
        def __init__(self):
            self._calls = 0

        def get(self, key: str, default: Any = None) -> Any:  # pylint: disable=unused-argument
            self._calls += 1
            if self._calls == 1:
                return _RecordingStrategy
            return None

        def keys(self):
            return ["site"]

    async def _fake_get_connection():
        return object()

    monkeypatch.setattr(reconcile_module, "get_config_provider", lambda: _ConfigProvider({}))
    monkeypatch.setattr(reconcile_module.Strategies, "items", _FlakyItems(), raising=False)

    with pytest.raises(ValueError, match="Unknown entity type: site"):
        await reconcile_module.reconcile_queries({"q0": {"query": "ab", "type": "site"}})


@pytest.mark.asyncio
async def test_reconcile_queries_accepts_candidate_description_at_limit(monkeypatch: pytest.MonkeyPatch):
    class _DescriptionStrategy:  # pylint: disable=unused-argument
        async def find_candidates(self, *, query: str, properties: dict[str, Any], limit: int) -> list[dict[str, Any]]:
            return [{"feature_type_id": 1, "label": "Flint", "name_sim": 1.0}]

        def as_candidates(
            self, entity_data: list[dict[str, Any]], query: str, properties: dict[str, Any] | None = None
        ) -> list[dict[str, Any]]:
            return [
                {
                    "id": "https://w3id.org/sead/id/feature_type/1",
                    "name": "Flint",
                    "score": 100.0,
                    "match": True,
                    "type": [{"id": "feature_type", "name": "Flint"}],
                    "description": "d" * 500,
                }
            ]

    monkeypatch.setattr(reconcile_module, "get_config_provider", lambda: _ConfigProvider({"options:default_query_limit": 10}))
    monkeypatch.setattr(reconcile_module.Strategies, "items", {"feature_type": _DescriptionStrategy}, raising=False)

    results = await reconcile_module.reconcile_queries({"q0": {"query": "flint", "type": "feature_type"}})

    response = ReconBatchResponse.model_validate(results)
    assert len(response.root["q0"].result[0].description or "") == 500


@pytest.fixture(name="translation_request_setup")
def _translation_request_setup(test_provider, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    previous = set_config_provider(test_provider)
    test_provider.get_config().update(
        {
            "llm.prompts.translation": "Translate from {source_lang} to {target_lang}: {context}",
            "table_specs.colour.translation": {
                "source_languages": ["sv"],
                "context": "colour names",
                "label_hints": False,
            },
        }
    )
    initialize_classifiers()

    class FakeProvider:
        def __init__(self) -> None:
            self.resolve_model = AsyncMock(return_value="test-model")
            self.complete_translation = AsyncMock(side_effect=self.answer)

        @staticmethod
        async def answer(model, instructions, payload, options, deadline):  # pylint: disable=unused-argument
            labels = json.loads(payload)["labels"]
            return json.dumps({key: [f"term {value}"] for key, value in labels.items()})

    provider = FakeProvider()
    search = AsyncMock(return_value=[])
    hints = AsyncMock(return_value=["Hearth", "Pit"])
    monkeypatch.setattr(reconcile_module, "OpenAIProvider", lambda: provider)
    monkeypatch.setattr(reconcile_module, "TranslationCache", lambda _: TranslationCache(tmp_path))
    monkeypatch.setattr(reconcile_module, "_read_label_hints", hints)
    monkeypatch.setattr(ConfiguredClassifierStrategy, "find_candidates", search)
    yield provider, search, hints, test_provider
    set_config_provider(previous)


def translated_query(label: str, entity_type: str = "feature_type") -> dict[str, Any]:
    return {"query": label, "type": entity_type, "properties": [{"pid": "source_language", "v": "sv"}]}


@pytest.mark.asyncio
async def test_translation_batches_fifty_labels_and_reuses_cache(translation_request_setup):
    provider, search, hints, _ = translation_request_setup
    queries = {f"q{i}": translated_query(f"label {i}") for i in range(50)}
    queries["duplicate"] = translated_query("label 0")

    result = await reconcile_module.reconcile_queries(queries)

    assert len(result) == 51
    assert result["q0"] == {
        "result": [],
        "translation": {"source_language": "sv", "target_language": "en", "terms": ["term label 0"]},
    }
    provider.complete_translation.assert_awaited_once()
    payload = json.loads(provider.complete_translation.await_args.args[2])
    assert len(payload["labels"]) == 50
    assert payload["sead_labels"] == ["Hearth", "Pit"]
    hints.assert_awaited_once_with("feature_type")
    assert search.await_count == 102
    assert all("source_language" not in call.kwargs["properties"] for call in search.await_args_list)

    provider.complete_translation.reset_mock()
    assert await reconcile_module.reconcile_queries(queries) == result
    provider.complete_translation.assert_not_awaited()


@pytest.mark.asyncio
async def test_translation_groups_share_deadline_before_any_search(translation_request_setup):
    provider, search, hints, _ = translation_request_setup
    original_answer = provider.answer

    async def answer_before_search(*args):
        search.assert_not_awaited()
        return await original_answer(*args)

    provider.complete_translation.side_effect = answer_before_search
    result = await reconcile_module.reconcile_queries({"q0": translated_query("härd"), "q1": translated_query("röd", "colour")})

    assert set(result) == {"q0", "q1"}
    assert provider.complete_translation.await_count == 2
    first, second = provider.complete_translation.await_args_list
    assert first.args[4] == second.args[4]
    assert "sead_labels" in json.loads(first.args[2])
    assert "sead_labels" not in json.loads(second.args[2])
    hints.assert_awaited_once_with("feature_type")


@pytest.mark.asyncio
async def test_translation_missing_labels_omit_all_matching_query_ids(translation_request_setup):
    provider, search, _, _ = translation_request_setup
    provider.complete_translation.side_effect = ['{"q0":["hearth"],"q1":[]}', "{}"]
    result = await reconcile_module.reconcile_queries(
        {
            "good": translated_query("härd"),
            "missing1": translated_query("grop"),
            "missing2": translated_query("grop"),
            "ordinary": {"query": "pit", "type": "feature_type"},
        }
    )

    assert set(result) == {"good", "ordinary"}
    assert result["good"]["translation"]["terms"] == ["hearth"]
    assert [call.kwargs["query"] for call in search.await_args_list] == ["härd", "hearth", "pit"]
    assert provider.complete_translation.await_count == 2


@pytest.mark.asyncio
async def test_initial_translation_failure_never_searches_any_query(translation_request_setup):
    provider, search, _, _ = translation_request_setup
    provider.complete_translation.side_effect = ['{"q0":["hearth"]}', LLMUnavailableError("unavailable")]

    with pytest.raises(LLMUnavailableError):
        await reconcile_module.reconcile_queries(
            {
                "ordinary": {"query": "pit", "type": "feature_type"},
                "q0": translated_query("härd"),
                "q1": translated_query("röd", "colour"),
            }
        )
    search.assert_not_awaited()


@pytest.mark.asyncio
async def test_ordinary_and_english_queries_skip_translation(translation_request_setup):
    provider, search, hints, _ = translation_request_setup
    result = await reconcile_module.reconcile_queries(
        {
            "ordinary": {"query": "pit", "type": "feature_type"},
            "english": {
                "query": "pit",
                "type": "feature_type",
                "properties": [{"pid": "source_language", "v": "en"}],
            },
        }
    )

    assert result == {"ordinary": {"result": []}, "english": {"result": []}}
    provider.resolve_model.assert_not_awaited()
    provider.complete_translation.assert_not_awaited()
    hints.assert_not_awaited()
    assert all(call.kwargs["properties"] == {} for call in search.await_args_list)


@pytest.mark.asyncio
async def test_unsupported_language_and_provider_fail_before_search(translation_request_setup):
    provider, search, _, test_provider = translation_request_setup
    with pytest.raises(reconcile_module.UnsupportedSourceLanguageError):
        await reconcile_module.reconcile_queries(
            {"q0": {"query": "pit", "type": "feature_type", "properties": [{"pid": "source_language", "v": "de"}]}}
        )
    test_provider.get_config().update({"llm.provider": "ollama"})
    with pytest.raises(ValueError, match="requires the openai"):
        await reconcile_module.reconcile_queries({"q0": translated_query("härd")})
    provider.complete_translation.assert_not_awaited()
    search.assert_not_awaited()


@pytest.mark.asyncio
async def test_hint_database_failure_is_not_an_llm_failure(translation_request_setup):
    provider, search, hints, _ = translation_request_setup
    hints.side_effect = psycopg.OperationalError("database unavailable")
    with pytest.raises(psycopg.OperationalError):
        await reconcile_module.reconcile_queries({"q0": translated_query("härd")})
    provider.complete_translation.assert_not_awaited()
    search.assert_not_awaited()


@pytest.mark.asyncio
async def test_hint_timeout_is_not_reported_as_an_llm_failure(translation_request_setup, monkeypatch: pytest.MonkeyPatch):
    provider, search, hints, _ = translation_request_setup

    async def delayed_hints(entity_type: str) -> list[str]:  # pylint: disable=unused-argument
        await asyncio.sleep(1)
        return []

    hints.side_effect = delayed_hints
    monkeypatch.setattr(reconcile_module, "create_translation_deadline", lambda: asyncio.get_running_loop().time())
    with pytest.raises(TimeoutError):
        await reconcile_module.reconcile_queries({"q0": translated_query("härd")})
    provider.complete_translation.assert_not_awaited()
    search.assert_not_awaited()


@pytest.mark.asyncio
async def test_label_hints_quote_the_view_identifier(
    test_provider,
    monkeypatch: pytest.MonkeyPatch,  # pylint: disable=unused-argument
):
    previous = set_config_provider(test_provider)
    try:
        test_provider.create_connection_mock(fetchall=[("Hearth",), ("Pit",)])
        hints = await reconcile_module._read_label_hints('a"view')  # pylint: disable=protected-access
        statement = test_provider.cursor_mock.execute.await_args.args[0]
        assert statement.as_string() == (
            'select distinct label from "authority"."a""view" ' "where label is not null and btrim(label) <> '' order by label"
        )
        assert hints == ["Hearth", "Pit"]
    finally:
        set_config_provider(previous)
