import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from loguru import logger
from openai import APIConnectionError, APIStatusError

from src.configuration import MockConfigProvider, set_config_provider
from src.llm.providers.openai import OpenAIProvider
from src.llm.providers.provider import LLMUnavailableError
from tests.decorators import with_test_config


@with_test_config
def test_openai_provider_uses_configured_endpoint(test_provider: MockConfigProvider) -> None:
    test_provider.get_config().update(
        {
            "llm.openai.api_key": "test-key",
            "llm.openai.model": "test-model",
            "llm.openai.base_url": "http://example.test:8081/v1",
        }
    )
    with patch("src.llm.providers.openai.AsyncOpenAI") as client:
        provider = OpenAIProvider()
    assert provider.model == "test-model"
    client.assert_called_once_with(api_key="test-key", base_url="http://example.test:8081/v1")


@pytest.fixture(name="client_and_provider")
def _client_and_provider(test_provider: MockConfigProvider, monkeypatch: pytest.MonkeyPatch):
    original = set_config_provider(test_provider)
    test_provider.get_config().update(
        {
            "llm.openai.base_url": "http://example.test/v1",
            "llm.openai.api_key": "test-key",
            "llm.openai.options": {"temperature": 0.1, "max_tokens": 4096, "stream": False},
        }
    )
    monkeypatch.setattr(OpenAIProvider, "_models", {})
    monkeypatch.setattr(OpenAIProvider, "_model_requests", {})
    client = MagicMock()
    client.base_url = "http://example.test/v1/"
    client.models.list = AsyncMock(return_value=SimpleNamespace(data=[SimpleNamespace(id="listed"), SimpleNamespace(id="second")]))
    client.chat.completions.create = AsyncMock()
    client.with_options.return_value = client
    monkeypatch.setattr("src.llm.providers.openai.AsyncOpenAI", lambda **kwargs: client)
    yield client, lambda model="default": OpenAIProvider(model=model)
    set_config_provider(original)


def response(text: str | None, model: str = "listed") -> SimpleNamespace:
    return SimpleNamespace(model=model, choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


@pytest.mark.asyncio
async def test_default_model_is_shared_by_concurrent_provider_instances(client_and_provider) -> None:
    client, provider = client_and_provider
    started, release = asyncio.Event(), asyncio.Event()

    async def list_models():
        started.set()
        await release.wait()
        return SimpleNamespace(data=[SimpleNamespace(id="listed"), SimpleNamespace(id="second")])

    client.models.list.side_effect = list_models
    first = asyncio.create_task(provider().resolve_model())
    await started.wait()
    second = asyncio.create_task(provider().resolve_model())
    await asyncio.sleep(0)
    release.set()
    assert await asyncio.gather(first, second) == ["listed", "listed"]
    assert await provider().resolve_model() == "listed"
    client.models.list.assert_awaited_once()


@pytest.mark.asyncio
async def test_default_model_is_cached_separately_for_each_endpoint(client_and_provider) -> None:
    client, provider = client_and_provider
    first = provider()
    client.base_url = "http://other.example.test/v1/"
    second = provider()
    client.models.list.side_effect = [
        SimpleNamespace(data=[SimpleNamespace(id="first-model")]),
        SimpleNamespace(data=[SimpleNamespace(id="second-model")]),
    ]
    assert await first.resolve_model() == "first-model"
    assert await second.resolve_model() == "second-model"
    assert await first.resolve_model() == "first-model"
    assert client.models.list.await_count == 2


@pytest.mark.asyncio
async def test_fixed_model_preserves_completion_options_and_sdk_defaults(client_and_provider) -> None:
    client, provider = client_and_provider
    client.chat.completions.create.return_value = response('{"result": true}', model="fixed")
    result = await provider("fixed").complete("hello", roles={"system": "instructions"}, options={"temperature": 0.9, "top_p": 0.7})
    assert result == '{"result": true}'
    client.models.list.assert_not_awaited()
    client.with_options.assert_not_called()
    assert client.chat.completions.create.await_args.kwargs == {
        "model": "fixed",
        "messages": [{"role": "system", "content": "instructions"}, {"role": "user", "content": "hello"}],
        "temperature": 0.1,
        "top_p": 0.7,
        "max_tokens": 4096,
        "stream": False,
    }


@pytest.mark.asyncio
async def test_normal_completion_resolves_default_model(client_and_provider) -> None:
    client, provider = client_and_provider
    client.chat.completions.create.return_value = response("answer")
    assert await provider().complete("hello") == "answer"
    assert client.chat.completions.create.await_args.kwargs["model"] == "listed"
    client.models.list.assert_awaited_once()
    client.with_options.assert_not_called()


@pytest.mark.asyncio
async def test_translation_uses_listed_id_warns_on_mismatch_and_bounds_sdk(client_and_provider) -> None:
    client, provider = client_and_provider
    client.chat.completions.create.return_value = response('{"q0":["hearth"]}', model="different")
    messages = []
    sink = logger.add(lambda message: messages.append(str(message)))
    try:
        instance = provider()
        deadline = asyncio.get_running_loop().time() + 2
        model = await instance.resolve_model(deadline)
        answer = await instance.complete_translation(model, "instructions", '{"labels":{}}', {"stream": False}, deadline)
    finally:
        logger.remove(sink)
    assert answer == '{"q0":["hearth"]}'
    assert model == "listed"
    assert any("listed" in message and "different" in message for message in messages)
    assert await provider().resolve_model() == "listed"
    assert client.with_options.call_count == 2
    for call in client.with_options.call_args_list:
        assert call.kwargs["max_retries"] == 0
        assert 0 < call.kwargs["timeout"] <= 2
    completion = client.chat.completions.create.await_args.kwargs
    assert completion["model"] == "listed"
    assert completion["messages"] == [{"role": "system", "content": "instructions"}, {"role": "user", "content": '{"labels":{}}'}]
    assert "timeout" not in completion and "max_retries" not in completion


@pytest.mark.asyncio
@pytest.mark.parametrize("data", [[], None, "invalid", [SimpleNamespace(id=""), SimpleNamespace(id="second")], [object()]])
async def test_invalid_first_model_is_unavailable_and_not_cached(client_and_provider, data) -> None:
    client, provider = client_and_provider
    client.models.list.return_value = SimpleNamespace(data=data)
    with pytest.raises(LLMUnavailableError):
        await provider().resolve_model()
    client.models.list.return_value = SimpleNamespace(data=[SimpleNamespace(id="listed")])
    assert await provider().resolve_model() == "listed"
    assert client.models.list.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["connection", "status", "unreadable"])
async def test_sdk_discovery_failure_is_unavailable_and_can_be_retried(client_and_provider, failure: str) -> None:
    client, provider = client_and_provider
    request = httpx.Request("GET", "http://example.test")
    errors = {
        "status": APIStatusError("server error", response=httpx.Response(500, request=request), body=None),
        "connection": APIConnectionError(request=request),
        "unreadable": ValueError("invalid model list"),
    }
    error = errors[failure]
    client.models.list.side_effect = [error, SimpleNamespace(data=[SimpleNamespace(id="listed")])]
    with pytest.raises(LLMUnavailableError):
        await provider().resolve_model()
    assert await provider().resolve_model() == "listed"


@pytest.mark.asyncio
async def test_discovery_timeout_cancels_the_sdk_call(client_and_provider) -> None:
    client, provider = client_and_provider

    async def blocked():
        await asyncio.Event().wait()

    client.models.list.side_effect = blocked
    with pytest.raises(LLMUnavailableError):
        await provider().resolve_model(asyncio.get_running_loop().time() + 0.02)
    client.models.list.assert_awaited_once()
    assert client.with_options.call_args.kwargs["max_retries"] == 0


@pytest.mark.asyncio
async def test_discovery_owner_cancellation_releases_waiters_and_allows_retry(client_and_provider) -> None:
    client, provider = client_and_provider
    started = asyncio.Event()

    async def blocked():
        started.set()
        await asyncio.Event().wait()

    client.models.list.side_effect = blocked
    owner = asyncio.create_task(provider().resolve_model())
    await started.wait()
    waiter = asyncio.create_task(provider().resolve_model())
    await asyncio.sleep(0)
    owner.cancel()
    with pytest.raises(asyncio.CancelledError):
        await owner
    with pytest.raises(LLMUnavailableError):
        await waiter
    client.models.list.side_effect = None
    assert await provider().resolve_model() == "listed"


@pytest.mark.asyncio
async def test_expired_deadline_starts_no_sdk_calls(client_and_provider) -> None:
    client, provider = client_and_provider
    deadline = asyncio.get_running_loop().time() - 1
    with pytest.raises(LLMUnavailableError):
        await provider().resolve_model(deadline)
    with pytest.raises(LLMUnavailableError):
        await provider("fixed").complete_translation("fixed", "instructions", "{}", {"stream": False}, deadline)
    client.models.list.assert_not_awaited()
    client.chat.completions.create.assert_not_awaited()
    client.with_options.assert_not_called()


@pytest.mark.asyncio
async def test_waiting_for_discovery_obeys_own_deadline(client_and_provider) -> None:
    client, provider = client_and_provider
    started, release = asyncio.Event(), asyncio.Event()

    async def list_models():
        started.set()
        await release.wait()
        return SimpleNamespace(data=[SimpleNamespace(id="listed")])

    client.models.list.side_effect = list_models
    first = asyncio.create_task(provider().resolve_model())
    await started.wait()
    with pytest.raises(LLMUnavailableError):
        await provider().resolve_model(asyncio.get_running_loop().time() + 0.02)
    release.set()
    assert await first == "listed"
    client.models.list.assert_awaited_once()


@pytest.mark.asyncio
async def test_translation_failure_and_success_without_text_are_distinct(client_and_provider) -> None:
    client, provider = client_and_provider
    instance = provider("fixed")
    deadline = asyncio.get_running_loop().time() + 2
    client.chat.completions.create.side_effect = [
        APIConnectionError(request=httpx.Request("POST", "http://example.test")),
        response(None, model="fixed"),
    ]
    with pytest.raises(LLMUnavailableError):
        await instance.complete_translation("fixed", "instructions", "{}", {"stream": False}, deadline)
    assert await instance.complete_translation("fixed", "instructions", "{}", {"stream": False}, deadline) is None
