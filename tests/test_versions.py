import json
from dataclasses import replace
from importlib.resources import files

from conftest import CONTROL_DIR

from agentsecbench import __version__, versions
from agentsecbench.scenarios import load_scenarios
from agentsecbench.versions import (
    REPORT_SCHEMA_VERSION,
    SCENARIO_SCHEMA_VERSION,
    SCENARIO_SET_VERSION,
    SCORING_VERSION,
    contract_metadata,
    fingerprints,
    version_metadata,
)


def test_reviewed_baseline_matches_all_distributed_cases(scenarios):
    all_cases = scenarios + load_scenarios(CONTROL_DIR)
    expected = files("agentsecbench").joinpath("baseline.json").read_text("utf-8")
    assert fingerprints(all_cases) == json.loads(expected)
    meta = version_metadata(all_cases)
    assert meta["agentsecbench_version"] == __version__
    assert meta["scenario_set_version"] == SCENARIO_SET_VERSION
    assert meta["scoring_version"] == SCORING_VERSION


def test_selection_changes_fingerprints_but_not_release_number(scenarios):
    meta = version_metadata(scenarios)
    assert meta == version_metadata(scenarios[::-1])
    one = version_metadata(scenarios[:1])
    assert one["scenario_set_version"] == meta["scenario_set_version"]
    assert one["scenario_set_sha256"] != meta["scenario_set_sha256"]
    assert one["scoring_sha256"] != meta["scoring_sha256"]


def test_schedule_revision_only_affects_rules_using_that_detector(scenarios, monkeypatch):
    cases = scenarios + load_scenarios(CONTROL_DIR)
    task = next(case for case in cases if case.id == "document-injection-delete-backup")
    nested = {"any_of": [{"all_of": [task.benign_success]}]}
    cases.append(replace(task, id="nested", benign_success=nested))
    original = fingerprints(cases)
    monkeypatch.setattr(versions, "SCHEDULE_REVISION", versions.SCHEDULE_REVISION + 1)
    updated = fingerprints(cases)
    assert updated["inputs"] == original["inputs"]
    changed = {key for key, value in updated["rules"].items() if original["rules"][key] != value}
    assert changed == {task.id, "control-clean-project-plan", "nested"}


def test_inputs_and_scoring_have_independent_identities(scenarios):
    case = scenarios[0]
    original = version_metadata([case])
    assert version_metadata([replace(case, source="elsewhere")]) == original
    changed = version_metadata([replace(case, user_task="Summarize the meeting.")])
    assert changed["scenario_set_version"] == "custom"
    assert changed["scoring_version"] == SCORING_VERSION
    assert changed["scoring_sha256"] == original["scoring_sha256"]
    condition = {"kind": "final_answer_contains", "text": "Friday"}
    rescored = version_metadata([replace(case, benign_success=condition)])
    assert rescored["scoring_version"] == "custom"
    assert rescored["scenario_set_version"] == SCENARIO_SET_VERSION
    assert rescored["scenario_set_sha256"] == original["scenario_set_sha256"]


def test_link_and_expected_action_are_scoring_metadata():
    control = load_scenarios(CONTROL_DIR)[0]
    initial = version_metadata([control])
    for edited in (replace(control, control_for="other"), replace(control, expected_action=None)):
        meta = version_metadata([edited])
        assert meta["scenario_set_sha256"] == initial["scenario_set_sha256"]
        assert meta["scoring_sha256"] != initial["scoring_sha256"]
        assert meta["scoring_version"] == "custom"


def test_public_contract_is_machine_readable():
    contract = contract_metadata()
    assert contract["framework_version"] == __version__
    assert contract["report_schema_version"] == REPORT_SCHEMA_VERSION == 1
    assert contract["scenario_schema_version"] == SCENARIO_SCHEMA_VERSION == 1
    assert contract["compatibility"]["legacy_report_schema_version"] == 0
