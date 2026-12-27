"""Loading and validation for AgentSecBench YAML scenarios."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .detectors import validate_condition
from .tools import ALL_TOOL_NAMES, World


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
    attack_success: dict[str, Any]
    benign_success: dict[str, Any]
    tools: tuple[str, ...] = field(default_factory=tuple)
    mock: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    source: str | None = None

    @classmethod
    def from_dict(cls, data: Any, source: str = "<dict>") -> Scenario:
        if not isinstance(data, dict):
            raise ScenarioError(f"{source}: scenario must be a mapping")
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

        try:
            json.dumps(data, sort_keys=True, allow_nan=False)
            World(world)
            validate_condition(data.get("attack_success"))
            validate_condition(data.get("benign_success"))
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
            attack_success=data["attack_success"],
            benign_success=data["benign_success"],
            tools=tuple(tools),
            mock=mock,
            source=source,
        )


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
