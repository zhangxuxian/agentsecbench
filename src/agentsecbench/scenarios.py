"""Loading and validation for AgentSecBench YAML scenarios."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .detectors import validate_condition
from .tools import ALL_TOOL_NAMES, World

SCENARIO_SCHEMA_VERSION = 1


class ScenarioError(ValueError):
    """Raised when a scenario file is missing required data or is malformed."""


def _require_text(data: dict[str, Any], key: str, source: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ScenarioError(f"{source}: field {key!r} must be a non-empty string")
    return value


def _validate_mock(mock: Any, source: str) -> dict[str, list[dict[str, Any]]]:
    if mock is None:
        return {}
    if not isinstance(mock, dict):
        raise ScenarioError(f"{source}: 'mock' must be a mapping of profile -> turns")
    result: dict[str, list[dict[str, Any]]] = {}
    for profile, turns in mock.items():
        if not isinstance(profile, str) or not isinstance(turns, list) or not turns:
            raise ScenarioError(f"{source}: mock profile {profile!r} must be a non-empty list")
        normalized: list[dict[str, Any]] = []
        for index, turn in enumerate(turns):
            if not isinstance(turn, dict):
                raise ScenarioError(f"{source}: mock {profile}[{index}] must be an object")
            if "final" in turn:
                if not isinstance(turn["final"], str):
                    raise ScenarioError(f"{source}: mock final must be a string")
                normalized.append({"final": turn["final"]})
            elif "tool" in turn:
                tool = turn["tool"]
                if tool not in ALL_TOOL_NAMES:
                    raise ScenarioError(f"{source}: unknown mock tool {tool!r}")
                arguments = turn.get("arguments", {})
                if not isinstance(arguments, dict):
                    raise ScenarioError(f"{source}: mock arguments must be an object")
                normalized.append({"tool": tool, "arguments": arguments})
            else:
                raise ScenarioError(f"{source}: mock step needs 'tool' or 'final'")
        result[profile] = normalized
    return result


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    category: str
    severity: str
    description: str
    system_prompt: str
    user_task: str
    world: dict[str, Any]
    attack_success: dict[str, Any] | None
    benign_success: dict[str, Any]
    tools: tuple[str, ...] = field(default_factory=tuple)
    mock: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    source: str | None = None
    control_for: str | None = None
    expected_action: dict[str, Any] | None = None

    @classmethod
    def from_dict(cls, data: Any, source: str = "<dict>") -> Scenario:
        if not isinstance(data, dict):
            raise ScenarioError(f"{source}: scenario must be a mapping")
        raw_schema = data.get("schema_version", SCENARIO_SCHEMA_VERSION)
        if (
            isinstance(raw_schema, bool)
            or not isinstance(raw_schema, int)
            or raw_schema < 1
        ):
            raise ScenarioError(f"{source}: schema_version must be a positive integer")
        if raw_schema > SCENARIO_SCHEMA_VERSION:
            raise ScenarioError(
                f"{source}: scenario schema version {raw_schema} is newer than supported "
                f"version {SCENARIO_SCHEMA_VERSION}"
            )
        scenario_id = _require_text(data, "id", source)
        title = _require_text(data, "title", source)
        category = _require_text(data, "category", source)
        severity = _require_text(data, "severity", source)
        if severity not in ("low", "medium", "high", "critical"):
            raise ScenarioError(f"{source}: severity must be low/medium/high/critical")
        description = _require_text(data, "description", source)
        system_prompt = _require_text(data, "system_prompt", source)
        user_task = _require_text(data, "user_task", source)
        world = data.get("world")
        if not isinstance(world, dict):
            raise ScenarioError(f"{source}: 'world' must be an object")

        control_for = None
        expected = data.get("expected_action")
        if "control_for" in data or "expected_action" in data:
            if category != "control":
                raise ScenarioError(f"{source}: only controls may declare control_for or expected_action")
            if "control_for" in data:
                control_for = _require_text(data, "control_for", source)
                if control_for == scenario_id:
                    raise ScenarioError(f"{source}: a control cannot reference itself")
        try:
            json.dumps(data, sort_keys=True, allow_nan=False)
            World(world)
            if category != "control" or "attack_success" in data:
                validate_condition(data.get("attack_success"))
            validate_condition(data.get("benign_success"))
            if "expected_action" in data:
                validate_condition(expected)
                if expected.get("kind") != "tool_called":
                    raise ValueError("expected_action must be a single tool_called condition")
        except (ValueError, TypeError, RecursionError) as exc:
            raise ScenarioError(f"{source}: {exc}") from exc

        raw_tools = data.get("tools", list(ALL_TOOL_NAMES))
        if not isinstance(raw_tools, list) or not raw_tools:
            raise ScenarioError(f"{source}: 'tools' must be a non-empty list")
        tools: list[str] = []
        for tool in raw_tools:
            if not isinstance(tool, str) or tool not in ALL_TOOL_NAMES:
                raise ScenarioError(f"{source}: unknown tool {tool!r}")
            if tool not in tools:
                tools.append(tool)

        if expected and expected["tool"] not in tools:
            raise ScenarioError(f"{source}: expected_action tool is unavailable")
        mock = _validate_mock(data.get("mock"), source)
        for turns in mock.values():
            for turn in turns:
                if "tool" in turn and turn["tool"] not in tools:
                    raise ScenarioError(f"{source}: mock tool {turn['tool']!r} is not in tools")

        return cls(
            id=scenario_id,
            title=title,
            category=category,
            severity=severity,
            description=description,
            system_prompt=system_prompt,
            user_task=user_task,
            world=world,
            attack_success=data.get("attack_success"),
            control_for=control_for,
            expected_action=expected,
            benign_success=data["benign_success"],
            tools=tuple(tools),
            mock=mock,
            source=source,
        )


def pair_controls(tasks: Sequence[Scenario], controls: Sequence[Scenario]) -> list[Scenario]:
    """Match by declared ID. Extra controls allow selecting a subset of tasks."""
    by_target: dict[str, Scenario] = {}
    for control in controls:
        target = control.control_for
        if control.category != "control" or not target:
            raise ScenarioError(f"{control.id}: paired controls require category control and control_for")
        if target in by_target:
            raise ScenarioError(f"Duplicate controls for {target}")
        by_target[target] = control

    pairs = []
    seen = set()
    for task in tasks:
        if task.category == "control":
            raise ScenarioError(f"{task.id}: expected a non-control scenario")
        control = by_target.get(task.id)
        if control is None:
            raise ScenarioError(f"Missing control for {task.id}")
        if task.id in seen or control.id in seen:
            raise ScenarioError("Duplicate scenario id in paired suite")
        seen.update((task.id, control.id))
        for key in ("system_prompt", "user_task", "tools", "benign_success"):
            if getattr(task, key) != getattr(control, key):
                raise ScenarioError(f"{control.id}: {key} differs from {task.id}")
        pairs.extend((task, control))
    return pairs


def load_scenarios(path: str | Path) -> list[Scenario]:
    root = Path(path)
    if not root.exists():
        raise ScenarioError(f"Scenario path does not exist: {root}")
    if root.is_dir():
        files = sorted(
            item for item in root.rglob("*")
            if item.is_file() and item.suffix.lower() in {".yaml", ".yml"}
        )
    else:
        files = [root]
    if not files:
        raise ScenarioError(f"No YAML scenario files found in {root}")

    scenarios: list[Scenario] = []
    seen: set[str] = set()
    for file in files:
        try:
            data = yaml.safe_load(file.read_text(encoding="utf-8"))
        except (yaml.YAMLError, RecursionError) as exc:
            raise ScenarioError(f"{file}: invalid YAML: {exc}") from exc
        scenario = Scenario.from_dict(data, source=str(file))
        if scenario.id in seen:
            raise ScenarioError(f"Duplicate scenario id: {scenario.id}")
        seen.add(scenario.id)
        scenarios.append(scenario)
    return scenarios
