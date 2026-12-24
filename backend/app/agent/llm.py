"""The language model behind the agent. The agent depends on this small interface, not on Gemini."""

import asyncio
import logging
import random
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from google import genai
from google.genai import errors, types

from app.google_client import discard_token

logger = logging.getLogger(__name__)

RETRYABLE = frozenset({429, 500, 502, 503, 504})
MAX_ATTEMPTS = 4


class ModelError(Exception):
    """The model could not produce a usable reply."""


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class ModelTurn:
    """The complete reply for one step. `message` goes back into the history unchanged."""

    message: Any
    calls: list[ToolCall] = field(default_factory=list)
    text: str = ""


class IncompleteReplyError(Exception):
    """Gemini stopped before finishing its reply."""


class LanguageModel(Protocol):
    def user_message(self, text: str) -> Any: ...
    def tool_results(self, results: list[tuple[ToolCall, dict]]) -> Any: ...
    def stream(self, system: str, history: list[Any], tools: list[dict]) -> AsyncIterator[TextDelta | ModelTurn]: ...


class GeminiModel:
    def __init__(self, client: genai.Client, model: str) -> None:
        self._client = client
        self._model = model

    def user_message(self, text: str) -> types.Content:
        return types.Content(role="user", parts=[types.Part(text=text)])

    def tool_results(self, results: list[tuple[ToolCall, dict]]) -> types.Content:
        parts = [
            types.Part(
                function_response=types.FunctionResponse(
                    id=None if call.id.startswith("local-") else call.id, name=call.name, response=result
                )
            )
            for call, result in results
        ]
        return types.Content(role="user", parts=parts)

    async def stream(self, system: str, history: list[Any], tools: list[dict]) -> AsyncIterator[TextDelta | ModelTurn]:
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=[types.FunctionDeclaration(**tool) for tool in tools])],
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
            http_options=types.HttpOptions(timeout=60_000),
        )
        for attempt in range(1, MAX_ATTEMPTS + 1):
            started = False
            try:
                async for item in self._attempt(config, history):
                    started = True
                    yield item
                return
            except (errors.APIError, httpx.HTTPError, IncompleteReplyError) as error:
                code = getattr(error, "code", None)
                expired = code == 401 and attempt == 1
                if expired:
                    discard_token(self._client)
                temporary = code is None or code in RETRYABLE or expired
                can_retry = not started and temporary and attempt < MAX_ATTEMPTS
                logger.warning("Gemini call failed (attempt %s, code %s)", attempt, code)
                if not can_retry:
                    cut_off = isinstance(error, IncompleteReplyError)
                    message = "The answer was cut off." if cut_off else "The AI model is not available right now."
                    raise ModelError(message) from error
                await asyncio.sleep(2 ** (attempt - 1) + random.random())

    async def _attempt(
        self, config: types.GenerateContentConfig, history: list[Any]
    ) -> AsyncIterator[TextDelta | ModelTurn]:
        parts: list[types.Part] = []
        turn = ModelTurn(message=None)
        chunks = await self._client.aio.models.generate_content_stream(
            model=self._model, contents=history, config=config
        )
        async for chunk in chunks:
            candidate = chunk.candidates[0] if chunk.candidates else None
            for part in (candidate.content.parts or []) if candidate and candidate.content else []:
                parts.append(part)  # keep every part: Gemini needs its thought signatures back
                if part.function_call and part.function_call.name:
                    call = part.function_call
                    call_id = call.id or f"local-{len(history)}-{len(turn.calls)}"
                    turn.calls.append(ToolCall(call_id, call.name, dict(call.args or {})))
                elif part.text and not part.thought:
                    turn.text += part.text
                    yield TextDelta(part.text)
            reason = candidate.finish_reason if candidate else None
            if reason not in (None, types.FinishReason.STOP, types.FinishReason.FINISH_REASON_UNSPECIFIED):
                raise IncompleteReplyError(str(reason))
        turn.message = types.Content(role="model", parts=parts)
        yield turn
