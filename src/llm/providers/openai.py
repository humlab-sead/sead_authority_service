import asyncio
import threading
from concurrent.futures import Future
from typing import Any, ClassVar

from loguru import logger
from openai import APIError, AsyncOpenAI
from openai.types.chat.chat_completion import ChatCompletion

from src.configuration import ConfigValue

from . import Providers
from .provider import LLMProvider, LLMUnavailableError


@Providers.register(key="openai")
class OpenAIProvider(LLMProvider):
    """Use an OpenAI-compatible chat completion API."""

    _models: ClassVar[dict[str, str]] = {}
    _model_requests: ClassVar[dict[str, Future[str]]] = {}
    _model_lock: ClassVar[threading.Lock] = threading.Lock()

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        api_key = api_key or ConfigValue(f"llm.{self.key}.api_key").resolve() or ""
        self.model: str = model or ConfigValue(f"llm.{self.key}.model").resolve() or ""
        base_url = ConfigValue(f"llm.{self.key}.base_url").resolve()
        self.client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self._endpoint = str(self.client.base_url)

    def _client_for_deadline(self, deadline: float | None) -> AsyncOpenAI:
        if deadline is None:
            return self.client
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise LLMUnavailableError("The LLM deadline has expired.")
        return self.client.with_options(timeout=remaining, max_retries=0)

    async def resolve_model(self, deadline: float | None = None) -> str:
        """Resolve the configured model, sharing default discovery by endpoint."""
        try:
            async with asyncio.timeout_at(deadline):
                if deadline is not None and asyncio.get_running_loop().time() >= deadline:
                    raise LLMUnavailableError("The LLM deadline has expired.")
                if self.model != "default":
                    return self.model

                with self._model_lock:
                    cached = self._models.get(self._endpoint)
                    if cached is not None:
                        return cached
                    pending = self._model_requests.get(self._endpoint)
                    owner = pending is None
                    if pending is None:
                        pending = Future()
                        self._model_requests[self._endpoint] = pending

                if not owner:
                    return await asyncio.shield(asyncio.wrap_future(pending))

                try:
                    try:
                        client = self._client_for_deadline(deadline)
                        if deadline is not None and asyncio.get_running_loop().time() >= deadline:
                            raise LLMUnavailableError("The LLM deadline has expired.")
                        response = await client.models.list()
                    except (APIError, ValueError):
                        raise LLMUnavailableError("OpenAI model discovery failed.") from None
                    models = getattr(response, "data", None)
                    if not isinstance(models, list) or not models:
                        raise LLMUnavailableError("OpenAI model discovery returned an invalid list.")
                    model_id = getattr(models[0], "id", None)
                    if not isinstance(model_id, str) or not model_id.strip():
                        raise LLMUnavailableError("The first listed OpenAI model has no usable ID.")
                    with self._model_lock:
                        self._models[self._endpoint] = model_id
                        del self._model_requests[self._endpoint]
                        pending.set_result(model_id)
                    return model_id
                finally:
                    if not pending.done():
                        with self._model_lock:
                            del self._model_requests[self._endpoint]
                            pending.set_exception(LLMUnavailableError("OpenAI model discovery did not complete."))
        except TimeoutError:
            raise LLMUnavailableError("The LLM deadline has expired.") from None

    @staticmethod
    def _warn_on_model_mismatch(response: ChatCompletion, model_id: str) -> None:
        response_model = getattr(response, "model", None)
        if isinstance(response_model, str) and response_model and response_model != model_id:
            logger.warning("OpenAI requested model {!r} but the response named {!r}.", model_id, response_model)

    async def complete(self, prompt: str, roles: dict[str, str] | None = None, **kwargs) -> str:
        opts: dict[str, Any] = kwargs.get("options", {})
        opts = opts | (ConfigValue(f"llm.{self.key}.options").resolve() or {})

        messages: list[dict[str, Any]] = self.generate_message_list(prompt, roles)
        model_id = await self.resolve_model()
        response: ChatCompletion = await self.client.chat.completions.create(model=model_id, messages=messages, **opts)  # type: ignore
        self._warn_on_model_mismatch(response, model_id)
        return response.choices[0].message.content.lstrip("```json").rstrip("```")  # type: ignore

    async def complete_translation(
        self, model_id: str, instructions: str, payload: str, options: dict[str, Any], deadline: float
    ) -> str | None:
        """Send a translation request without SDK retries within the deadline."""
        try:
            async with asyncio.timeout_at(deadline):
                client = self._client_for_deadline(deadline)
                if asyncio.get_running_loop().time() >= deadline:
                    raise LLMUnavailableError("The LLM deadline has expired.")
                response = await client.chat.completions.create(
                    model=model_id,
                    messages=[{"role": "system", "content": instructions}, {"role": "user", "content": payload}],
                    **options,
                )
        except (APIError, TimeoutError, ValueError):
            raise LLMUnavailableError("OpenAI translation request failed or timed out.") from None

        self._warn_on_model_mismatch(response, model_id)
        choices = getattr(response, "choices", None)
        if not isinstance(choices, list) or not choices:
            return None
        content = getattr(getattr(choices[0], "message", None), "content", None)
        return content if isinstance(content, str) else None

    def get_options_keys(self) -> list[tuple[str, Any]]:
        return [("temperature", 0.1), ("max_tokens", 4048), ("stream", False)]
