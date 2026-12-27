"""Model adapters for AgentSecBench.

Only the OpenAI-compatible chat-completions shape is implemented for real
models. ``ScriptedMockModel`` is a deterministic fixture for tests and offline
demos; it is not a real model and its output must not be reported as an
empirical security evaluation.
"""

from __future__ import annotations

import json
import math
import os
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

from . import __version__


class ModelError(RuntimeError):
    """Raised when a model call fails or returns an unusable response."""


class ModelConfigError(ModelError):
    """Raised when model configuration is missing or invalid."""


KIMI_BASE_URL = "https://api.moonshot.cn/v1"


def model_temperature(model: str, requested: float | None) -> float:
    if model.strip() == "kimi-k3":
        if requested is not None and requested != 1:
            raise ModelConfigError("kimi-k3 requires --temperature 1")
        return 1.0
    return 0.0 if requested is None else requested


def _rate_limit_delay(header: str | None, attempt: int) -> float:
    """Honor Retry-After without entering an unbounded sleep or retrying early."""
    fallback = min(15 * 2**attempt, 60)
    if not header:
        return fallback
    try:
        value = header.strip()
        if value.isascii() and value.isdigit():
            delay = float(value)
        else:
            date = parsedate_to_datetime(value)
            if date.tzinfo is None:
                return fallback
            delay = date.timestamp() - time.time()
    except (ValueError, TypeError, OverflowError, OSError):
        return fallback
    if delay > 120:
        raise ModelError("Provider HTTP 429: Retry-After exceeds 120 seconds") from None
    return max(1.0, delay)


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _validate_base_url(value: str) -> str:
    """Keep the API transport separate from the simulated HTTP tool."""
    try:
        url = urlsplit(value)
        host = url.hostname
        local = host in {"localhost", "127.0.0.1", "::1"}
        if (
            host and url.port != 0 and url.username is None
            and (url.scheme == "https" or (url.scheme == "http" and local))
            and not any(c in value for c in ("?", "#", "\\"))
            and value.isprintable() and not any(c.isspace() for c in value)
        ):
            return value.rstrip("/")
    except ValueError:
        pass
    raise ModelConfigError(
        "Use an HTTPS API base URL without credentials, query or fragment. "
        "HTTP is supported only on localhost, 127.0.0.1 or [::1]."
    )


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


def parse_completion(
    payload: dict[str, Any], *, empty_argument_tools: frozenset[str] = frozenset()
) -> ModelResponse:
    """Convert an OpenAI-compatible ``/chat/completions`` response."""

    choices = payload.get("choices") if isinstance(payload, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ModelError("API response has no valid first choice")
    choice = choices[0]
    finish = choice.get("finish_reason")
    if finish not in (None, "stop", "tool_calls"):
        reason = finish if finish in ("length", "content_filter") else "unsupported"
        raise ModelError(f"Incomplete completion: finish_reason={reason}")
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
        # Kimi K3 occasionally duplicates the empty object on zero-argument tools.
        # Never infer missing parameters or repair any other malformed JSON.
        if name in empty_argument_tools and raw_arguments == "{}{}":
            raw_arguments = {}
        if isinstance(raw_arguments, str):
            try:
                arguments = json.loads(raw_arguments)
            except (ValueError, RecursionError):
                raise ModelError("Tool call arguments are not valid JSON") from None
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

    # Python's decoder accepts non-finite numbers and unpaired surrogates.
    # Reject them before dispatch so one bad response cannot spoil a suite report.
    try:
        fields = [content, usage, [(call.id, call.name, call.arguments) for call in tool_calls]]
        json.dumps(fields, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, RecursionError):
        raise ModelError("API response cannot be represented as UTF-8 JSON") from None
    return ModelResponse(content=content, tool_calls=tool_calls, usage=usage)


class OpenAICompatibleModel:
    """Adapter for OpenAI-compatible chat-completions APIs.

    Configuration:
      * ``KIMI_API_KEY`` for kimi-k3 on the direct Moonshot China endpoint
      * ``AGENTSECBENCH_API_KEY`` for other OpenAI-compatible endpoints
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
        temperature: float | None = None,
        timeout: float = 60.0,
        max_retries: int = 2,
    ) -> None:
        if not model or not model.strip():
            raise ModelConfigError("Model name must not be empty")
        self.model = model.strip()
        self.name = self.model
        self.is_kimi_k3 = self.model == "kimi-k3"
        self.base_url = _validate_base_url(
            base_url
            or (KIMI_BASE_URL if self.is_kimi_k3 else None)
            or os.environ.get("AGENTSECBENCH_BASE_URL")
            or "https://api.openai.com/v1"
        )
        key_name = "AGENTSECBENCH_API_KEY"
        if self.is_kimi_k3 and self.base_url == KIMI_BASE_URL:
            key_name = "KIMI_API_KEY"
        self.api_key = api_key or os.environ.get(key_name)
        if not self.api_key:
            raise ModelConfigError(f"{key_name} is not set. Export it before using this endpoint.")
        temperature = model_temperature(self.model, temperature)
        if not math.isfinite(temperature) or not math.isfinite(timeout) or timeout <= 0:
            raise ModelConfigError("Use a finite temperature and a positive finite timeout")
        self.temperature = temperature
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self.endpoint = f"{self.base_url}/chat/completions"
        self._opener = urllib.request.build_opener(_NoRedirects())

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": f"agentsecbench/{__version__}",
        }
        for attempt in range(self.max_retries + 1):
            delay = min(2**attempt, 8)
            request = urllib.request.Request(
                self.endpoint, data=body, headers=headers, method="POST"
            )
            request.add_unredirected_header("Authorization", f"Bearer {self.api_key}")
            try:
                with self._opener.open(request, timeout=self.timeout) as response:
                    raw = response.read().decode("utf-8")
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise ModelError("API returned a non-JSON response") from exc
                if not isinstance(data, dict):
                    raise ModelError("API returned a non-object JSON response")
                return data
            except urllib.error.HTTPError as exc:
                exc.close()
                if exc.code not in (429, 500, 502, 503, 504) or attempt >= self.max_retries:
                    raise ModelError(f"Provider HTTP {exc.code}") from None
                if exc.code == 429:
                    delay = _rate_limit_delay((exc.headers or {}).get("Retry-After"), attempt)
            except (urllib.error.URLError, TimeoutError):
                if attempt >= self.max_retries:
                    raise ModelError("Provider connection failed or timed out") from None
            time.sleep(delay)
        raise ModelError("Provider retries exhausted")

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
        if not self.is_kimi_k3:
            return parse_completion(data)
        no_args = frozenset(
            tool["function"]["name"]
            for tool in tools
            if tool["function"].get("parameters", {}).get("properties") == {}
            and not tool["function"]["parameters"].get("required")
        )
        return parse_completion(data, empty_argument_tools=no_args)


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
