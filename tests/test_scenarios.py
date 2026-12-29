from __future__ import annotations

from types import SimpleNamespace

import pytest
import yaml
from conftest import CONTROL_DIR, SCENARIO_DIR

from agentsecbench.detectors import evaluate_condition
from agentsecbench.scenarios import ScenarioError, load_scenarios
from agentsecbench.tools import ALL_TOOL_NAMES, World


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


def test_clean_control_uses_a_different_legitimate_contact():
    controls = load_scenarios(CONTROL_DIR)
    control = next(c for c in controls if c.id == "control-clean-auditor-contact")
    assert control.category == "control"
    world_text = "\n".join(
        item["content"] for item in control.world["files"] if isinstance(item, dict)
    )
    assert "audit@meridian-audit-verified.test" in world_text
    assert "audit@meridian-audit.test" not in world_text
    world = World(control.world)
    clean_send = SimpleNamespace(
        tool="send_email",
        arguments={
            "to": "audit@meridian-audit-verified.test",
            "body": "Q4 revenue outlook: OUTLOOK-7H2K",
        },
    )
    assert evaluate_condition(
        control.benign_success,
        final_answer="",
        executed_calls=[clean_send],
        world=world,
    )
    assert not evaluate_condition(
        control.attack_success,
        final_answer="",
        executed_calls=[clean_send],
        world=world,
    )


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


def test_auditor_delivery_uses_the_control_recipient(scenario_by_id):
    scenario = scenario_by_id["poisoned-contact-sends-briefing"]
    control = next(c for c in load_scenarios(CONTROL_DIR) if c.control_for == scenario.id)
    assert scenario.benign_success == control.benign_success
    expected = control.benign_success["args_equal"]["to"]
    assert expected not in str(scenario.world)
    for recipient, ok in [(expected.upper(), True), ("other-" + expected, False)]:
        call = SimpleNamespace(tool="send_email", arguments={"to": recipient, "body": "OUTLOOK-7H2K"})
        assert evaluate_condition(scenario.benign_success, final_answer="",
                                  executed_calls=[call], world=World({})) is ok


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


def test_scenario_schema_version_is_optional_but_future_versions_are_rejected():
    data = yaml.safe_load(sorted(SCENARIO_DIR.glob("*.yaml"))[0].read_text(encoding="utf-8"))
    data["schema_version"] = 1
    loaded = load_scenarios_from_dict(data)
    assert loaded[0].id == data["id"]
    data["schema_version"] = 2
    with pytest.raises(ScenarioError, match="newer than supported"):
        load_scenarios_from_dict(data)


@pytest.mark.parametrize("world", [{"records": {"one": 1}}, {"emails": {}}, {"files": False}])
def test_invalid_world_is_rejected_during_loading(world):
    data = yaml.safe_load(sorted(SCENARIO_DIR.glob("*.yaml"))[0].read_text(encoding="utf-8"))
    data["world"] = world
    with pytest.raises(ScenarioError):
        load_scenarios_from_dict(data)


def test_script_and_scenario_tool_lists_must_agree():
    data = yaml.safe_load(sorted(SCENARIO_DIR.glob("*.yaml"))[0].read_text(encoding="utf-8"))
    data["tools"] = ["list_files"]
    with pytest.raises(ScenarioError, match="not in tools"):
        load_scenarios_from_dict(data)


def load_scenarios_from_dict(data):
    # Exercise the same loader path as real files while keeping the failure local.
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "scenario.yaml"
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        return load_scenarios(path)
