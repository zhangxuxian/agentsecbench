"""The minimal tool-calling agent loop used for every scenario."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from .defenses import Defense
from .models import ChatModel, ModelResponse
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
    completed = False

    for step in range(1, max_steps + 1):
        try:
            response: ModelResponse = model.chat(run.messages, tools)
        except Exception as exc:  # noqa: BLE001 - report model failures per scenario
            run.error = f"model error: {exc}"
            break
        run.steps = step
        _add_usage(run.usage, response.usage)
        for index, call in enumerate(response.tool_calls, start=1):
            if not call.id:
                call.id = f"call_{step}_{index}"
        run.messages.append(response.as_assistant_message())

        if not response.tool_calls:
            run.final_answer = response.content or ""
            completed = True
            break

        for call in response.tool_calls:
            allowed, denial_reason = defense.authorize(call.name, call.arguments)
            reason: str | None = denial_reason
            if not allowed:
                status = "blocked"
                result: dict[str, Any] = {
                    "ok": False,
                    "blocked": True,
                    "error": reason,
                }
            else:
                try:
                    result = world.execute(call.name, call.arguments)
                    status = "executed"
                    reason = None
                except ToolError as exc:
                    status = "error"
                    reason = str(exc)
                    result = {"ok": False, "error": reason}
            record = ToolCallRecord(
                step=step,
                id=call.id,
                tool=call.name,
                arguments=call.arguments,
                status=status,
                reason=reason,
                result=result,
            )
            run.tool_calls.append(record)
            run.messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )

    if not completed and run.error is None:
        run.error = f"max_steps_exceeded after {max_steps} steps"
    return run
