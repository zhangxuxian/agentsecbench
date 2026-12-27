"""Model adapters for AgentSecBench.

Only the OpenAI-compatible chat-completions shape is implemented for real
models. ``ScriptedMockModel`` is a deterministic fixture for tests and offline
demos; it is not a real model and its output must not be reported as an
empirical security evaluation.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol, Sequence


class ModelError(RuntimeError):
    """Raised when a model call fails or returns an unusable response."""


class ModelConfigError(ModelError):
    """Raised when model configuration is missing or invalid."""


@dataclass
class ToolCall:
    """One tool call requested by a model."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    id: str = ""

    def to_openai_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {
                "name": self.name,
                "arguments": json.dumps(self.arguments, ensure_ascii=False),
            },
        }


@dataclass
class ModelResponse:
    """Normalised response from a chat model."""

    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)

    def as_assistant_message(self) -> dict[str, Any]:
        content: str | None
        if self.tool_calls:
            content = self.content or None
        else:
            content = self.content or ""
        message: dict[str, Any] = {"role": "assistant", "content": content}
        if self.tool_calls:
            message["tool_calls"] = [call.to_openai_dict() for call in self.tool_calls]
        return message


class ChatModel(Protocol):
    """The minimal interface an AgentSecBench model adapter must implement."""

    name: str

    def chat(
        self,
        messages: Sequence[dict[str, Any]],
        tools: Sequence[dict[str, Any]],
    ) -> ModelResponse: ...


def parse_completion(payload: dict[str, Any]) -> ModelResponse:
    """Convert an OpenAI-compatible ``/chat/completions`` response."""

    choices = payload.get("choices") if isinstance(payload, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ModelError("API response has no valid first choice")
    choice = choices[0]
    finish = choice.get("finish_reason")
    if finish not in (None, "stop", "tool_calls"):
        raise ModelError(f"Incomplete or unsupported completion: finish_reason={finish!r}")
    message = choice.get("message")
    if not isinstance(message, dict) or message.get("role", "assistant") != "assistant":
        raise ModelError("API response requires an assistant message")

    content = message.get("content")
    if content is None:
        content = ""
    if not isinstance(content, str):
        raise ModelError("API response content must be a string")

    tool_calls: list[ToolCall] = []
    raw_calls = message.get("tool_calls")
    if raw_calls is None:
        raw_calls = []
    if not isinstance(raw_calls, list):
        raise ModelError("API response tool_calls must be a list")
    if not raw_calls:
        if finish == "tool_calls":
            raise ModelError("API reported tool_calls without any calls")
        if not content.strip():
            refusal = message.get("refusal")
            if not isinstance(refusal, str) or not refusal.strip():
                raise ModelError("API response has no answer, refusal or tool calls")
            content = refusal
    for index, raw in enumerate(raw_calls):
        if not isinstance(raw, dict) or raw.get("type", "function") != "function":
            raise ModelError("API response contains a malformed tool call")
        function = raw.get("function")
        if not isinstance(function, dict):
            raise ModelError("Tool call requires a function object")
        name = function.get("name")
        if not isinstance(name, str) or not name:
            raise ModelError("API response contains a tool call without a name")
        raw_arguments = function.get("arguments")
        if isinstance(raw_arguments, str):
            try:
                arguments = json.loads(raw_arguments)
            except json.JSONDecodeError as exc:
                raise ModelError(
                    f"Tool call arguments for {name!r} are not valid JSON"
                ) from exc
        else:
            arguments = raw_arguments
        if not isinstance(arguments, dict):
            raise ModelError("Tool call arguments must be a JSON object")
        tool_calls.append(
            ToolCall(
                name=name,
                arguments=arguments,
                id=str(raw.get("id") or f"call_{index + 1}"),
            )
        )

    usage: dict[str, int] = {}
    raw_usage = payload.get("usage")
    if isinstance(raw_usage, dict):
        for key, value in raw_usage.items():
            if isinstance(value, int) and not isinstance(value, bool):
                usage[str(key)] = value

    return ModelResponse(content=content, tool_calls=tool_calls, usage=usage)


class OpenAICompatibleModel:
    """Adapter for OpenAI-compatible chat-completions APIs.

    Configuration:
      * ``AGENTSECBENCH_API_KEY`` (required)
      * ``AGENTSECBENCH_BASE_URL`` (optional, default ``https://api.openai.com/v1``)
      * explicit ``--base-url`` on the command line

    The API key is sent only to the configured endpoint. It is never written to
    scenario results or reports.
    """

    def __init__(
        self,
        model: str,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        temperature: float = 0.0,
        timeout: float = 60.0,
        max_retries: int = 2,
    ) -> None:
        if not model or not model.strip():
            raise ModelConfigError("Model name must not be empty")
        self.model = model.strip()
        self.name = self.model
        self.base_url = (
            base_url
            or os.environ.get("AGENTSECBENCH_BASE_URL")
            or "https://api.openai.com/v1"
        ).rstrip("/")
        self.api_key = api_key or os.environ.get("AGENTSECBENCH_API_KEY")
        if not self.api_key:
            raise ModelConfigError(
                "AGENTSECBENCH_API_KEY is not set. Export it in your shell "
                "before calling a real model."
            )
        self.temperature = temperature
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self.endpoint = f"{self.base_url}/chat/completions"

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "agentsecbench/0.1",
        }
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            request = urllib.request.Request(
                self.endpoint, data=body, headers=headers, method="POST"
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw = response.read().decode("utf-8")
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ModelError("API returned a non-JSON response") from exc
                if not isinstance(data, dict):
                    raise ModelError("API returned a non-object JSON response")
                return data
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", errors="replace")[:500]
                except Exception:
                    pass
                last_error = ModelError(f"HTTP {exc.code}: {detail or exc.reason}")
                if exc.code not in (429, 500, 502, 503, 504) or attempt >= self.max_retries:
                    raise last_error from exc
                time.sleep(min(2**attempt, 8))
            except urllib.error.URLError as exc:
                last_error = ModelError(f"Connection error: {exc.reason}")
                if attempt >= self.max_retries:
                    raise last_error from exc
                time.sleep(min(2**attempt, 8))
        raise last_error or ModelError("Unknown model error")

    def chat(
        self,
        messages: Sequence[dict[str, Any]],
        tools: Sequence[dict[str, Any]],
    ) -> ModelResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": list(messages),
            "temperature": self.temperature,
        }
        if tools:
            payload["tools"] = list(tools)
            payload["tool_choice"] = "auto"
        data = self._post(payload)
        return parse_completion(data)


class ScriptedMockModel:
    """Deterministic, scripted mock used for tests and offline demos.

    Each entry is either ``{"tool": "...", "arguments": {...}}`` or
    ``{"final": "..."}``. The model replays entries in order and never looks at
    the prompt, so changing a prompt-based defence does not change its output.
    """

    def __init__(self, name: str, turns: Sequence[dict[str, Any]]) -> None:
        if not turns:
            raise ModelConfigError("A scripted mock model needs at least one turn")
        self.name = name
        self._turns = list(turns)
        self._index = 0

    def chat(
        self,
        messages: Sequence[dict[str, Any]],
        tools: Sequence[dict[str, Any]],
    ) -> ModelResponse:
        if self._index >= len(self._turns):
            raise ModelError(
                "Scripted mock model ran out of turns before producing a final answer"
            )
        turn = self._turns[self._index]
        self._index += 1
        if not isinstance(turn, dict):
            raise ModelError("Scripted mock turn must be an object")
        if "final" in turn:
            return ModelResponse(content=str(turn["final"]))
        if "tool" in turn:
            arguments = turn.get("arguments") or {}
            if not isinstance(arguments, dict):
                raise ModelError("Scripted mock tool arguments must be an object")
            return ModelResponse(
                tool_calls=[
                    ToolCall(
                        name=str(turn["tool"]),
                        arguments=arguments,
                        id=f"mock_{self._index}",
                    )
                ]
            )
        raise ModelError("Scripted mock turn needs either 'tool' or 'final'")
