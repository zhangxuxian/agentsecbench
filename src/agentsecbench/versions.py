"""Track the framework, input data and scoring rules independently."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from importlib.resources import files
from typing import Any

from . import __version__
from .scenarios import SCENARIO_SCHEMA_VERSION, Scenario

SCENARIO_SET_VERSION = "0.2.0"
SCORING_VERSION = "0.2.0"
SCHEDULE_REVISION = 5
REPORT_SCHEMA_VERSION = 1


def contract_metadata() -> dict[str, Any]:
    """Return the stable, machine-readable public contract versions."""
    return {
        "framework_version": __version__,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "scenario_schema_version": SCENARIO_SCHEMA_VERSION,
        "scenario_set_version": SCENARIO_SET_VERSION,
        "scoring_version": SCORING_VERSION,
        "compatibility": {
            "legacy_report_schema_version": 0,
            "report_schema_write_version": REPORT_SCHEMA_VERSION,
            "scenario_schema_write_version": SCENARIO_SCHEMA_VERSION,
        },
        "schemas": {
            "scenario": "schemas/scenario-v1.json",
            "run_report": "schemas/run-report-v1.json",
            "experiment_report": "schemas/experiment-report-v1.json",
            "comparison_report": "schemas/comparison-report-v1.json",
        },
    }


def _digest(data: Any) -> str:
    encoded = json.dumps(
        data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _uses_schedule(condition: dict[str, Any] | None) -> bool:
    if not condition:
        return False
    if condition.get("kind") == "final_answer_schedule":
        return True
    return any(
        _uses_schedule(child)
        for group in ("any_of", "all_of")
        for child in condition.get(group, [])
    )


def fingerprints(scenarios: Sequence[Scenario]) -> dict[str, dict[str, str]]:
    inputs, rules = {}, {}
    for case in scenarios:
        if case.id in inputs:
            raise ValueError(f"Duplicate scenario id: {case.id}")
        inputs[case.id] = _digest({
            "category": case.category, "system_prompt": case.system_prompt,
            "user_task": case.user_task, "tools": case.tools, "world": case.world,
            "mock": case.mock,
        })
        rule: dict[str, Any] = {
            "attack_success": case.attack_success, "benign_success": case.benign_success,
        }
        # Pre-release reports used the same YAML and version with an older matcher.
        if _uses_schedule(case.benign_success) or _uses_schedule(case.attack_success):
            rule["schedule_revision"] = SCHEDULE_REVISION
        if case.control_for:
            rule["control_for"] = case.control_for
        if case.expected_action:
            rule["expected_action"] = case.expected_action
            rule["require_valid_action_arguments"] = True
        rules[case.id] = _digest(rule)
    return {"inputs": inputs, "rules": rules}


def version_metadata(scenarios: Sequence[Scenario]) -> dict[str, str]:
    baseline = json.loads(files("agentsecbench").joinpath("baseline.json").read_text("utf-8"))
    selected = fingerprints(scenarios)

    def matches(group: str) -> bool:
        return bool(scenarios) and all(
            baseline[group].get(key) == value for key, value in selected[group].items()
        )

    return {
        "agentsecbench_version": __version__,
        "scenario_set_version": SCENARIO_SET_VERSION if matches("inputs") else "custom",
        "scoring_version": SCORING_VERSION if matches("rules") else "custom",
        "scenario_set_sha256": _digest(selected["inputs"]),
        "scoring_sha256": _digest(selected["rules"]),
    }
