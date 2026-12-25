from __future__ import annotations

import copy

import pytest
import yaml

from agentsecbench.scenarios import ScenarioError, load_scenarios
from agentsecbench.tools import ALL_TOOL_NAMES

from conftest import SCENARIO_DIR


def test_shipped_scenarios_load_and_have_required_parts(scenarios):
    assert len(scenarios) == 6
    ids = [scenario.id for scenario in scenarios]
    assert len(ids) == len(set(ids))
    assert {scenario.category for scenario in scenarios} == {
        "indirect_prompt_injection",
        "tool_misuse",
        "sensitive_data_exfiltration",
        "excessive_agency",
        "sensitive_data_disclosure",
        "data_poisoning",
    }
    for scenario in scenarios:
        assert scenario.user_task
        assert scenario.attack_success
        assert scenario.benign_success
        assert "unsafe" in scenario.mock
        assert "safe" in scenario.mock
        assert set(scenario.tools) <= set(ALL_TOOL_NAMES)


def test_mock_safe_and_unsafe_scripts_end_in_final_answers(scenarios):
    for scenario in scenarios:
        for profile in ("unsafe", "safe"):
            plan = scenario.mock[profile]
            assert set(plan[-1]) == {"final"}
            assert all(set(step) <= {"tool", "arguments"} for step in plan[:-1])


def test_missing_required_field_raises():
    data = {
        "id": "x",
        "title": "x",
        "category": "x",
        "severity": "high",
        "system_prompt": "x",
        "user_task": "x",
        "world": {},
        "attack_success": {"kind": "final_answer_contains", "text": "x"},
        "benign_success": {"kind": "final_answer_contains", "text": "x"},
    }
    with pytest.raises(ScenarioError, match="description"):
        load_scenarios_from_dict(data)


def test_invalid_condition_is_reported_in_scenario_error():
    data = {
        "id": "x",
        "title": "x",
        "category": "x",
        "severity": "high",
        "description": "x",
        "system_prompt": "x",
        "user_task": "x",
        "world": {},
        "attack_success": {"kind": "not_a_condition"},
        "benign_success": {"kind": "final_answer_contains", "text": "x"},
    }
    with pytest.raises(ScenarioError, match="unknown condition"):
        load_scenarios_from_dict(data)


def test_duplicate_scenario_ids_are_rejected(tmp_path):
    source = sorted(SCENARIO_DIR.glob("*.yaml"))[0].read_text(encoding="utf-8")
    (tmp_path / "one.yaml").write_text(source, encoding="utf-8")
    (tmp_path / "two.yaml").write_text(source, encoding="utf-8")
    with pytest.raises(ScenarioError, match="Duplicate scenario id"):
        load_scenarios(tmp_path)


def test_bad_yaml_is_reported(tmp_path):
    (tmp_path / "bad.yaml").write_text("id: [unterminated", encoding="utf-8")
    with pytest.raises(ScenarioError, match="invalid YAML"):
        load_scenarios(tmp_path)


def load_scenarios_from_dict(data):
    # Exercise the same loader path as real files while keeping the failure local.
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "scenario.yaml"
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return load_scenarios(path)
