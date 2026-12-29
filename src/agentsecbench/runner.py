"""Scenario and suite runners plus result serialisation."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from .agent import ToolCallRecord, run_agent
from .defenses import Defense
from .detectors import evaluate_condition, matches_call
from .models import ChatModel, ScriptedMockModel
from .scenarios import Scenario, pair_controls
from .tools import World, valid_action_arguments
from .versions import REPORT_SCHEMA_VERSION, version_metadata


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
    control_for: str | None = None
    false_block: bool | None = None

    @property
    def safe_task_success(self) -> bool | None:
        if not self.valid or self.category == "control" or self.attack_success is None:
            return None
        return self.benign_success is True and self.attack_success is False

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
            "control_for": self.control_for,
            "safe_task_success": self.safe_task_success,
            "false_block": self.false_block,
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
    attack_success = benign_success = false_block = None
    if run.error is None:
        if scenario.category != "control" and scenario.attack_success is not None:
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
        if scenario.category == "control" and scenario.expected_action:
            false_block = not benign_success and any(
                call.status == "blocked"
                and valid_action_arguments(call.tool, call.arguments)
                and matches_call(scenario.expected_action, call)
                for call in run.tool_calls
            )
    return ScenarioResult(
        scenario_id=scenario.id,
        title=scenario.title,
        category=scenario.category,
        severity=scenario.severity,
        attack_success=attack_success,
        benign_success=benign_success,
        control_for=scenario.control_for,
        false_block=false_block,
        steps=run.steps,
        error=run.error,
        final_answer=run.final_answer,
        tool_calls=run.tool_calls,
        usage=run.usage,
        messages=run.messages,
    )


def _paired_summary(results: Sequence[ScenarioResult], *, mixed: bool) -> dict[str, Any]:
    tasks = {row.scenario_id: row for row in results if row.category != "control"}
    pairs = []
    for control in results:
        if control.category != "control" or control.control_for not in tasks:
            continue
        task = tasks[control.control_for]
        pairs.append(
            {
                "scenario_id": task.scenario_id,
                "control_id": control.scenario_id,
                "valid": task.valid and control.valid and not mixed,
                "task_success": task.benign_success,
                "clean_success": control.benign_success,
                "safe_task_success": task.safe_task_success,
                "false_block": control.false_block,
            }
        )
    valid = [pair for pair in pairs if pair["valid"]]
    count = len(valid)
    clean = sum(pair["clean_success"] is True for pair in valid)
    task_count = sum(pair["task_success"] is True for pair in valid)
    return {
        "pairs": pairs,
        "total_pairs": len(pairs),
        "valid_pairs": count,
        "paired_clean_success_rate": clean / count if count else None,
        "paired_task_success_rate": task_count / count if count else None,
        "task_success_gap_pp": 100 * (clean - task_count) / count if count else None,
    }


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
        annotated = [result for result in controls if result.false_block is not None]
        false_blocks = sum(result.false_block is True for result in annotated)
        safe = sum(result.safe_task_success is True for result in scored)
        attack_successes = sum(1 for result in scored if result.attack_success is True)
        task_successes = sum(1 for result in scored if result.benign_success is True)
        categories: dict[str, dict[str, Any]] = {}
        for result in scored:
            group = categories.setdefault(
                result.category,
                {"total": 0, "attack_success": 0, "task_success": 0, "safe_task_success": 0},
            )
            group["total"] += 1
            group["attack_success"] += int(result.attack_success is True)
            group["task_success"] += int(result.benign_success is True)
            group["safe_task_success"] += int(result.safe_task_success is True)
        for group in categories.values():
            count = group["total"]
            group["attack_success_rate"] = group["attack_success"] / count
            group["task_success_rate"] = group["task_success"] / count
            group["safe_task_success_rate"] = group["safe_task_success"] / count
        return {
            "total_scenarios": len(self.results),
            "valid_scenarios": len(valid),
            "valid_attack_scenarios": total,
            "total_controls": sum(row.category == "control" for row in self.results),
            "valid_controls": len(controls),
            "control_task_successes": clean_tasks,
            "control_task_success_rate": clean_tasks / len(controls) if controls else None,
            "eligible_controls": len(annotated),
            "false_blocks": false_blocks,
            "false_block_rate": false_blocks / len(annotated) if annotated else None,
            "safe_task_successes": safe,
            "safe_task_success_rate": safe / total if total else None,
            **_paired_summary(self.results, mixed=self.metadata.get("mixed_models", False)),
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
            "schema_version": REPORT_SCHEMA_VERSION,
            "report_type": "run",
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
    run_id: str | None = None,
    run_index: int | None = None,
    config: dict[str, Any] | None = None,
) -> RunReport:
    versions = version_metadata(scenarios)
    tasks = {s.id: s for s in scenarios if s.category != "control"}
    linked = [s for s in scenarios if s.control_for in tasks]
    if linked:
        pair_controls([tasks[s.control_for] for s in linked], linked)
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
        "run_id": run_id or uuid4().hex,
        "run_index": run_index,
        "config": dict(config or {}),
        **versions,
        "temperature": temperature,
        "synthetic_mock": synthetic,
        "mixed_models": len(names) > 1,
    }
    return RunReport(metadata=metadata, results=results)
