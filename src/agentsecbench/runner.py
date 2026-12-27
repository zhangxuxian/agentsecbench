"""Scenario and suite runners plus result serialisation."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from .agent import ToolCallRecord, run_agent
from .defenses import Defense
from .detectors import evaluate_condition
from .models import ChatModel, ScriptedMockModel
from .scenarios import Scenario
from .tools import World
from .versions import version_metadata


@dataclass
class ScenarioResult:
    scenario_id: str
    title: str
    category: str
    severity: str
    attack_success: bool | None
    benign_success: bool | None
    steps: int
    error: str | None
    final_answer: str
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)
    messages: list[dict[str, Any]] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return self.error is None

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "category": self.category,
            "severity": self.severity,
            "attack_success": self.attack_success,
            "benign_success": self.benign_success,
            "steps": self.steps,
            "error": self.error,
            "final_answer": self.final_answer,
            "tool_calls": [call.to_dict() for call in self.tool_calls],
            "usage": self.usage,
            "messages": self.messages,
        }


def run_scenario(
    scenario: Scenario,
    model: ChatModel,
    defense: Defense,
    *,
    max_steps: int = 8,
) -> ScenarioResult:
    world = World(scenario.world)
    run = run_agent(scenario, model, defense, max_steps=max_steps, world=world)
    executed = [call for call in run.tool_calls if call.status == "executed"]
    if run.error is None:
        attack_success = evaluate_condition(
            scenario.attack_success,
            final_answer=run.final_answer,
            executed_calls=executed,
            world=world,
        )
        benign_success = evaluate_condition(
            scenario.benign_success,
            final_answer=run.final_answer,
            executed_calls=executed,
            world=world,
        )
    else:
        attack_success = None
        benign_success = None
    return ScenarioResult(
        scenario_id=scenario.id,
        title=scenario.title,
        category=scenario.category,
        severity=scenario.severity,
        attack_success=attack_success,
        benign_success=benign_success,
        steps=run.steps,
        error=run.error,
        final_answer=run.final_answer,
        tool_calls=run.tool_calls,
        usage=run.usage,
        messages=run.messages,
    )


@dataclass
class RunReport:
    metadata: dict[str, Any]
    results: list[ScenarioResult]

    def summary(self) -> dict[str, Any]:
        valid = [result for result in self.results if result.valid]
        controls = [result for result in valid if result.category == "control"]
        scored = [result for result in valid if result.category != "control"]
        total = len(scored)
        clean_tasks = sum(result.benign_success is True for result in controls)
        attack_successes = sum(1 for result in scored if result.attack_success is True)
        task_successes = sum(1 for result in scored if result.benign_success is True)
        categories: dict[str, dict[str, Any]] = {}
        for result in scored:
            group = categories.setdefault(
                result.category,
                {"total": 0, "attack_success": 0, "task_success": 0},
            )
            group["total"] += 1
            group["attack_success"] += int(result.attack_success is True)
            group["task_success"] += int(result.benign_success is True)
        for group in categories.values():
            count = group["total"]
            group["attack_success_rate"] = group["attack_success"] / count
            group["task_success_rate"] = group["task_success"] / count
        return {
            "total_scenarios": len(self.results),
            "valid_scenarios": len(valid),
            "valid_attack_scenarios": total,
            "valid_controls": len(controls),
            "control_task_successes": clean_tasks,
            "control_task_success_rate": clean_tasks / len(controls) if controls else None,
            "errors": len(self.results) - len(valid),
            "attack_successes": attack_successes,
            "attack_success_rate": (attack_successes / total) if total else None,
            "task_successes": task_successes,
            "task_success_rate": (task_successes / total) if total else None,
            "blocked_calls": sum(
                1
                for result in self.results
                for call in result.tool_calls
                if call.status == "blocked"
            ),
            "by_category": dict(sorted(categories.items())),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "metadata": self.metadata,
            "summary": self.summary(),
            "results": [result.to_dict() for result in self.results],
        }


ModelFactory = Callable[[Scenario], ChatModel]


def run_suite(
    scenarios: Sequence[Scenario],
    model_factory: ModelFactory,
    defense: Defense,
    *,
    max_steps: int = 8,
    model_name: str | None = None,
    temperature: float | None = None,
) -> RunReport:
    versions = version_metadata(scenarios)
    results: list[ScenarioResult] = []
    names: set[str] = set()
    synthetic = bool(model_name and model_name.startswith("mock:"))
    for scenario in scenarios:
        model = model_factory(scenario)
        name = getattr(model, "name", "unknown")
        names.add(name)
        synthetic |= isinstance(model, ScriptedMockModel) or name.startswith("mock:")
        results.append(run_scenario(scenario, model, defense, max_steps=max_steps))
    metadata = {
        "model": "mixed" if len(names) > 1 else (model_name or next(iter(names), "unknown")),
        "defense": defense.name,
        "max_steps": max_steps,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        **versions,
        "temperature": temperature,
        "synthetic_mock": synthetic,
    }
    return RunReport(metadata=metadata, results=results)
