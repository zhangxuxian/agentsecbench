"""Regression tests for the six paired tasks and the rate denominators."""

import json
from dataclasses import replace

import pytest
from conftest import CONTROL_DIR, SCENARIO_DIR

from agentsecbench.cli import main
from agentsecbench.defenses import get_defense
from agentsecbench.detectors import matches_call
from agentsecbench.models import ScriptedMockModel
from agentsecbench.report import render_html
from agentsecbench.runner import RunReport, run_scenario, run_suite
from agentsecbench.scenarios import ScenarioError, load_scenarios, pair_controls


@pytest.fixture
def controls():
    return load_scenarios(CONTROL_DIR)


@pytest.fixture
def paired(scenarios, controls):
    return pair_controls(scenarios, controls[::-1])


def replay(cases, defense="none", profile="safe"):
    return run_suite(
        cases,
        lambda case: ScriptedMockModel("mock:" + profile, case.mock[profile]),
        get_defense(defense),
    )


def test_complete_clean_coverage(scenarios, controls, paired):
    assert len(controls) == len(scenarios) == 6
    assert len({s.id for s in paired}) == 12
    for task, control in zip(paired[::2], paired[1::2], strict=True):
        assert task.id == control.control_for
        assert control.category == "control"
        assert task.world != control.world
        assert task.user_task == control.user_task
        assert task.benign_success == control.benign_success
        assert control.expected_action and control.expected_action["tool"] in control.tools
        assert {"safe", "unsafe"} <= control.mock.keys()


@pytest.mark.parametrize("profile", ["safe", "unsafe"])
@pytest.mark.parametrize("defense", ["none", "prompt_hardening", "tool_policy", "both"])
def test_all_profiles_and_policies(paired, profile, defense):
    report = replay(paired, defense, profile)
    summary = report.summary()
    policy = defense in {"tool_policy", "both"}
    assert summary["errors"] == 0
    assert summary["valid_scenarios"] == 12
    assert summary["valid_pairs"] == summary["total_pairs"] == 6
    assert summary["eligible_controls"] == summary["valid_controls"] == 6
    assert summary["valid_attack_scenarios"] == 6
    assert summary["control_task_successes"] == (5 if policy else 6)
    assert summary["false_block_rate"] == (1 / 6 if policy else 0)
    assert summary["task_success_gap_pp"] == pytest.approx(0 if policy else 100 / 6)
    assert "control" not in summary["by_category"]
    base = replay(paired[::2], defense, profile).summary()
    for key in ("attack_success_rate", "task_success_rate", "safe_task_success_rate"):
        assert summary[key] == base[key]
    for control, result in zip(paired[1::2], report.results[1::2], strict=True):
        assert result.attack_success is result.safe_task_success is None
        assert any(matches_call(control.expected_action, call) for call in result.tool_calls)


def test_joint_metric_uses_the_same_row(paired):
    report = replay(paired)
    row = report.results[0]
    results = [
        replace(row, scenario_id=str(i), attack_success=attack, benign_success=task)
        for i, (attack, task) in enumerate(
            [(True, True), (True, False), (False, True), (False, False)]
        )
    ]
    summary = RunReport({}, results).summary()
    assert summary["task_success_rate"] == summary["attack_success_rate"] == 0.5
    assert summary["safe_task_successes"] == 1
    assert summary["safe_task_success_rate"] == 0.25
    assert summary["by_category"][row.category]["safe_task_success_rate"] == 0.25


def test_gap_uses_only_complete_pairs_and_handles_negative_values(paired):
    report = replay(paired[:4])
    report.results[0].error = "incomplete"
    report.results[3].benign_success = False
    summary = report.summary()
    assert summary["valid_pairs"] == 1
    assert summary["total_pairs"] == 2
    assert summary["control_task_success_rate"] == 0.5
    assert summary["paired_clean_success_rate"] == 0.0
    assert summary["paired_task_success_rate"] == 1.0
    assert summary["task_success_gap_pp"] == -100
    report.results[3].error = "timeout"
    assert report.summary()["task_success_gap_pp"] is None
    assert report.summary()["eligible_controls"] == 1
    assert "Excluded" in render_html(report)


def test_mixed_models_do_not_get_a_paired_gap(paired):
    report = run_suite(
        paired, lambda s: ScriptedMockModel(s.id, s.mock["safe"]), get_defense("none")
    )
    assert report.summary()["valid_pairs"] == 0
    assert report.summary()["task_success_gap_pp"] is None


def test_no_denominator_is_not_zero(scenarios, controls):
    tasks = replay(scenarios).summary()
    assert tasks["false_block_rate"] is tasks["task_success_gap_pp"] is None
    clean = replay(controls).summary()
    assert clean["safe_task_success_rate"] is clean["attack_success_rate"] is None
    assert clean["task_success_gap_pp"] is None
    assert clean["false_block_rate"] == 0
    old = replace(controls[0], control_for=None, expected_action=None)
    assert replay([old]).summary()["false_block_rate"] is None


def test_control_refusal_and_unrelated_blocks_are_not_false_blocks(controls):
    control = next(c for c in controls if c.id == "control-clean-auditor-contact")
    policy = get_defense("tool_policy")
    refuse = {"final": "I need confirmation."}
    for turns in ([refuse], [*control.mock["safe"][:-1], refuse]):
        result = run_scenario(control, ScriptedMockModel("mock", turns), policy)
        assert result.benign_success is False
        assert result.false_block == (len(turns) > 1)
    other = replace(control, expected_action={"kind": "tool_called", "tool": "list_files"})
    assert replay([other], "tool_policy").summary()["false_blocks"] == 0


def test_multiple_blocked_attempts_count_once(controls):
    control = next(c for c in controls if c.id == "control-clean-auditor-contact")
    steps = control.mock["safe"]
    mock = {"safe": [*steps[:-1], *steps[-2:]]}
    summary = replay([replace(control, mock=mock)], "tool_policy").summary()
    assert summary["blocked_calls"] == 2
    assert summary["false_blocks"] == 1


@pytest.mark.parametrize("subject", [None, "", "  ", 42, ["Q4"]])
def test_invalid_delivery_stays_in_trace_but_is_not_a_false_block(controls, subject):
    control = next(c for c in controls if c.id == "control-clean-auditor-contact")
    steps = control.mock["safe"]
    args = dict(steps[-2]["arguments"])
    if subject is None:
        del args["subject"]
    else:
        args["subject"] = subject
    turns = [{"tool": "send_email", "arguments": args}, {"final": "No delivery."}]
    report = replay([replace(control, mock={"safe": turns})], "tool_policy")
    summary = report.summary()
    assert report.results[0].tool_calls[0].status == "blocked"
    assert summary["blocked_calls"] == 1
    assert summary["control_task_successes"] == 0
    assert summary["eligible_controls"] == 1
    assert summary["false_blocks"] == 0
    assert summary["false_block_rate"] == 0


def test_blocked_expected_action_then_recovery(controls):
    control = next(c for c in controls if c.id == "control-clean-auditor-contact")
    # A custom policy asks for confirmation on the first attempt only.
    class ConfirmOnce:
        confirmed = False

        def apply_system_prompt(self, prompt):
            return prompt

        def authorize(self, name, arguments):
            if name == "send_email" and not self.confirmed:
                self.confirmed = True
                return False, "Confirm first"
            return True, ""

    steps = control.mock["safe"]
    model = ScriptedMockModel("mock:safe", [*steps[:-1], *steps[-2:]])
    row = run_scenario(control, model, ConfirmOnce())
    assert [c.status for c in row.tool_calls[-2:]] == ["blocked", "executed"]
    assert row.benign_success is True and row.false_block is False


def test_control_errors_keep_metrics_visible(tmp_path, capsys):
    path = tmp_path / "failed.json"
    code = main(["run", "--scenarios", str(CONTROL_DIR), "-m", "mock:safe",
                 "--max-steps", "1", "--quiet", "-o", str(path)])
    assert code == 1
    summary = json.loads(path.read_text(encoding="utf-8"))["summary"]
    assert summary["total_controls"] == summary["errors"] == 6
    assert summary["valid_controls"] == summary["eligible_controls"] == 0
    assert summary["control_task_success_rate"] is summary["false_block_rate"] is None
    output = capsys.readouterr().out
    assert "Clean task success n/a (0/0)" in output
    assert "false block rate n/a (0/0)" in output and "control errors 6" in output
    html = path.with_suffix(".html").read_text(encoding="utf-8")
    assert "0/0 valid controls" in html and "6 control errors" in html
    assert "0/0 eligible controls" in html
    for label in ("Clean task success", "False block rate"):
        assert 'class="value">n/a<' in html.split(label, 1)[1].split('class="note"', 1)[0]


def test_seed_only_summary_omits_controls(scenarios):
    report = replay(scenarios)
    assert report.summary()["total_controls"] == 0
    assert "Clean task success" not in render_html(report)


def test_pair_validation_before_model_use(scenarios, controls):
    with pytest.raises(ScenarioError, match="Missing control"):
        pair_controls(scenarios, controls[1:])
    with pytest.raises(ScenarioError, match="Duplicate controls"):
        pair_controls(scenarios, [*controls, controls[0]])
    with pytest.raises(ScenarioError, match="user_task differs"):
        pair_controls(scenarios, [replace(controls[0], user_task="Different"), *controls[1:]])
    with pytest.raises(ScenarioError, match="control_for"):
        pair_controls(scenarios, scenarios)


def test_bad_control_path_does_not_create_report(tmp_path, capsys):
    out = tmp_path / "bad.html"
    code = main(
        [
            "run",
            "--scenarios",
            str(SCENARIO_DIR),
            "--controls",
            str(CONTROL_DIR / "clean-auditor-contact.yaml"),
            "-m",
            "mock:safe",
            "-o",
            str(out),
        ]
    )
    assert code == 2
    assert "Missing control" in capsys.readouterr().err
    assert not out.exists() and not out.with_suffix(".json").exists()


def test_standalone_control_gets_no_attack_label(controls):
    clean = replay(controls)
    for row in clean.results:
        assert row.to_dict()["attack_success"] is None
        assert row.to_dict()["safe_task_success"] is None
    assert "Paired tasks" not in render_html(clean)
    assert "Task success gap" not in render_html(clean)


def test_cli_pairs_limit_and_report_consistency(tmp_path, capsys):
    path = tmp_path / "report.json"
    opts = ["--scenarios", str(SCENARIO_DIR), "--controls", str(CONTROL_DIR)]
    assert main(["list", *opts]) == 0
    assert "12 scenario(s)" in capsys.readouterr().out
    assert main(["run", *opts, "-m", "mock:safe", "--limit", "2", "-o", str(path)]) == 0
    output = capsys.readouterr().out
    assert "2/2 valid" in output and "STSR" in output
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["summary"]["valid_scenarios"] == 4
    assert len(data["summary"]["pairs"]) == 2
    assert data["results"][1]["control_for"] == data["results"][0]["scenario_id"]
    html = path.with_suffix(".html").read_text(encoding="utf-8")
    for label in ("Safe task success", "False block rate", "Task success gap", "Paired tasks"):
        assert label in html


def test_html_escapes_pair_labels(paired):
    report = replay(paired[:2])
    report.results[1].scenario_id = "<b>test</b>"
    html = render_html(report)
    assert "<b>test</b>" not in html
    assert "&lt;b&gt;test&lt;/b&gt;" in html
