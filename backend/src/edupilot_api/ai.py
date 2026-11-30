"""Provider-independent types and the OpenAI SDK adapter."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Protocol, cast

from openai import AsyncOpenAI, OpenAIError
from openai.types.chat import ChatCompletionMessageParam, ChatCompletionToolParam

logger = logging.getLogger(__name__)


class AIProviderError(RuntimeError):
    """Raised when an AI provider cannot produce a valid response."""


@dataclass(frozen=True)
class AIToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class AIResponse:
    content: str | None
    tool_calls: tuple[AIToolCall, ...]
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    provider_duration_ms: float | None = None


class AIProvider(Protocol):
    model: str

    async def complete(
        self,
        messages: Sequence[dict[str, object]],
        tools: Sequence[dict[str, object]],
    ) -> AIResponse:
        """Return assistant text or requested tool calls."""


class OpenAIProvider:
    """OpenAI chat-completions adapter with bounded SDK retries and timeouts."""

    def __init__(self, api_key: str, model: str) -> None:
        self._api_key = api_key
        self.model = model

    async def complete(
        self,
        messages: Sequence[dict[str, object]],
        tools: Sequence[dict[str, object]],
    ) -> AIResponse:
        started_at = perf_counter()
        try:
            async with AsyncOpenAI(
                api_key=self._api_key,
                timeout=25.0,
                max_retries=2,
            ) as client:
                response = await client.chat.completions.create(
                    model=self.model,
                    messages=cast(list[ChatCompletionMessageParam], list(messages)),
                    tools=cast(list[ChatCompletionToolParam], list(tools)),
                    max_completion_tokens=600,
                )
        except OpenAIError as error:
            logger.warning(
                "AI provider request failed",
                extra={
                    "model": self.model,
                    "provider_duration_ms": (perf_counter() - started_at) * 1000,
                    "outcome": "error",
                    "error_type": type(error).__name__,
                },
            )
            raise AIProviderError("AI provider request failed") from error

        provider_duration_ms = (perf_counter() - started_at) * 1000

        if not response.choices:
            raise AIProviderError("AI provider returned no choices")
        choice = response.choices[0].message
        tool_calls_list: list[AIToolCall] = []
        for tool_call in choice.tool_calls or ():
            if tool_call.type != "function":
                raise AIProviderError("AI provider returned an unsupported tool call")
            tool_calls_list.append(
                AIToolCall(
                    id=tool_call.id,
                    name=tool_call.function.name,
                    arguments=tool_call.function.arguments,
                )
            )
        tool_calls = tuple(tool_calls_list)
        content = choice.content.strip() if choice.content else None
        if content is None and not tool_calls:
            raise AIProviderError("AI provider returned an empty response")
        usage = getattr(response, "usage", None)
        response_model = getattr(response, "model", None)
        return AIResponse(
            content=content,
            tool_calls=tool_calls,
            model=response_model if isinstance(response_model, str) else None,
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            total_tokens=getattr(usage, "total_tokens", None),
            provider_duration_ms=provider_duration_ms,
        )
