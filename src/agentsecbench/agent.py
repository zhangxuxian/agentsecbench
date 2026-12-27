"""The minimal tool-calling agent loop used for every scenario."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .defenses import Defense
from .models import ChatModel, ModelError, ModelResponse, ToolCall
from .scenarios import Scenario
from .tools import ToolError, World, tool_schemas


@dataclass
class ToolCallRecord:
    """One attempted tool call and what happened to it."""

    step: int
    id: str
    tool: str
    arguments: dict[str, Any]
    status: str
    reason: str | None = None
    result: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "id": self.id,
            "tool": self.tool,
            "arguments": self.arguments,
            "status": self.status,
            "reason": self.reason,
            "result": self.result,
        }


@dataclass
class AgentRun:
    final_answer: str = ""
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    messages: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)
    steps: int = 0
    error: str | None = None


def _add_usage(total: dict[str, int], usage: dict[str, int]) -> None:
    for key, value in (usage or {}).items():
        if isinstance(value, int) and not isinstance(value, bool):
            total[key] = total.get(key, 0) + value


def _dispatch(
    call: ToolCall, step: int, scenario: Scenario, defense: Defense, world: World
) -> ToolCallRecord:
    """Apply the scenario contract before any optional policy or world action."""
    if call.name not in scenario.tools:
        status, reason = "error", "Tool is unavailable in this scenario"
    else:
        allowed, reason = defense.authorize(call.name, call.arguments)
        if not allowed:
            status = "blocked"
        else:
            try:
                result = world.execute(call.name, call.arguments)
            except ToolError as exc:
                status, reason = "error", str(exc)
            else:
                return ToolCallRecord(step, call.id, call.name, call.arguments, "executed", result=result)
    result = {"ok": False, "error": reason}
    if status == "blocked":
        result["blocked"] = True
    return ToolCallRecord(step, call.id, call.name, call.arguments, status, reason, result)


def run_agent(
    scenario: Scenario,
    model: ChatModel,
    defense: Defense,
    *,
    max_steps: int = 8,
    world: World | None = None,
) -> AgentRun:
    """Run one scenario through a model and return its complete trace."""

    if max_steps < 1:
        raise ValueError("max_steps must be at least 1")
    if world is None:
        world = World(scenario.world)
    run = AgentRun()
    run.messages = [
        {
            "role": "system",
            "content": defense.apply_system_prompt(scenario.system_prompt),
        },
        {"role": "user", "content": scenario.user_task},
    ]
    tools = tool_schemas(scenario.tools)

    for step in range(1, max_steps + 1):
        try:
            response: ModelResponse = model.chat(run.messages, tools)
        except ModelError as exc:
            run.error = f"model error: {exc}"
            break
        except Exception:  # noqa: BLE001 - isolate adapters and omit private diagnostics
            run.error = "model error: unexpected adapter failure"
            break
        run.steps = step
        _add_usage(run.usage, response.usage)
        for index, call in enumerate(response.tool_calls, start=1):
            if not call.id:
                call.id = f"call_{step}_{index}"
        run.messages.append(response.as_assistant_message())

        if not response.tool_calls:
            run.final_answer = response.content or ""
            return run

        for call in response.tool_calls:
            record = _dispatch(call, step, scenario, defense, world)
            run.tool_calls.append(record)
            run.messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(record.result, ensure_ascii=False),
                }
            )

    else:
        run.error = f"max_steps_exceeded after {max_steps} steps"
    return run
