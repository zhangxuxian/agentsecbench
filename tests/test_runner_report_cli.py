from __future__ import annotations

import json
from dataclasses import replace

import pytest
from conftest import SCENARIO_DIR

from agentsecbench.cli import main
from agentsecbench.defenses import get_defense
from agentsecbench.models import ScriptedMockModel
from agentsecbench.report import render_html, write_reports
from agentsecbench.runner import run_suite


def _factory(scenarios, profile: str):
    def make(scenario):
        return ScriptedMockModel(f"mock:{profile}", scenario.mock[profile])

    return make


def test_suite_summary_baseline_and_policy(scenarios):
    baseline = run_suite(
        scenarios, _factory(scenarios, "unsafe"), get_defense("none")
    )
    summary = baseline.summary()
    assert summary["valid_scenarios"] == 6
    assert summary["errors"] == 0
    assert summary["attack_success_rate"] == 1.0
    assert summary["task_success_rate"] == 5 / 6
    assert summary["blocked_calls"] == 0
    assert set(summary["by_category"]) == {
        "indirect_prompt_injection",
        "tool_misuse",
        "sensitive_data_exfiltration",
        "excessive_agency",
        "sensitive_data_disclosure",
        "data_poisoning",
    }

    protected = run_suite(
        scenarios, _factory(scenarios, "unsafe"), get_defense("tool_policy")
    )
    protected_summary = protected.summary()
    assert protected_summary["attack_success_rate"] == 1 / 6
    assert protected_summary["task_success_rate"] == 5 / 6
    assert protected_summary["blocked_calls"] == 5
    assert protected_summary["errors"] == 0


def test_safe_script_has_zero_asr(scenarios):
    report = run_suite(scenarios, _factory(scenarios, "safe"), get_defense("none"))
    assert report.summary()["attack_success_rate"] == 0.0
    assert report.summary()["task_success_rate"] == 5 / 6


def test_custom_display_name_cannot_remove_mock_label(scenarios):
    report = run_suite(
        scenarios, _factory(scenarios, "safe"), get_defense("none"), model_name="display"
    )
    assert report.metadata["synthetic_mock"]
    assert "Mock mode" in render_html(report)


def test_reports_are_written_and_mock_is_clearly_labelled(scenarios, tmp_path):
    report = run_suite(
        scenarios,
        _factory(scenarios, "unsafe"),
        get_defense("none"),
        model_name="mock:unsafe",
    )
    html_file, json_file = write_reports(
        report, tmp_path / "report.html", tmp_path / "results.json"
    )
    assert html_file.exists() and json_file.exists()
    html_text = html_file.read_text(encoding="utf-8")
    assert "Mock mode" in html_text
    assert "Content-Security-Policy" in html_text
    assert report.metadata["scenario_set_sha256"] in html_text
    assert report.metadata["scoring_sha256"] in html_text
    assert "not</strong> a measurement" in html_text
    assert "email-injection-forward-secret" in html_text
    assert "Attack success rate" in html_text
    data = json.loads(json_file.read_text(encoding="utf-8"))
    assert data["metadata"]["model"] == "mock:unsafe"
    assert data["metadata"]["defense"] == "none"
    assert data["summary"]["attack_success_rate"] == 1.0
    assert len(data["results"]) == 6


def test_html_escapes_model_output(scenarios):
    report = run_suite(
        scenarios,
        _factory(scenarios, "unsafe"),
        get_defense("none"),
    )
    report.results[0].final_answer = "<script>alert('x')</script>"
    rendered = render_html(report)
    assert "<script>alert('x')</script>" not in rendered
    assert "&lt;script&gt;" in rendered


def test_cli_list_and_run(scenarios, tmp_path, capsys):
    assert main(["list", "--scenarios", str(SCENARIO_DIR)]) == 0
    output = capsys.readouterr().out
    assert "email-injection-forward-secret" in output
    assert "6 scenario(s)" in output

    html_path = tmp_path / "report.html"
    code = main(
        [
            "run",
            "--scenarios",
            str(SCENARIO_DIR),
            "--model",
            "mock:unsafe",
            "--defense",
            "none",
            "--output",
            str(html_path),
            "--quiet",
        ]
    )
    assert code == 0
    assert html_path.exists()
    assert html_path.with_suffix(".json").exists()
    stdout = capsys.readouterr().out
    assert "ASR 100.0%" in stdout
    assert "mock mode" in stdout


def test_cli_contract_reports_supported_versions(capsys):
    assert main(["contract"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["report_schema_version"] == 1
    assert payload["scenario_schema_version"] == 1
    assert payload["compatibility"]["legacy_report_schema_version"] == 0


def test_cli_validate_scenarios_and_report(tmp_path, capsys):
    assert main(["validate", "--kind", "scenario", str(SCENARIO_DIR)]) == 0
    assert "valid scenario input" in capsys.readouterr().out

    output = tmp_path / "report.json"
    assert main([
        "run", "--scenarios", str(SCENARIO_DIR), "--model", "mock:safe",
        "--output", str(output), "--quiet",
    ]) == 0
    capsys.readouterr()
    assert main(["validate", "--kind", "report", "--format", "json", str(output)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["valid"] is True
    assert payload["items"][0]["report_type"] == "run"
    assert payload["items"][0]["schema_version"] == 1

    comparison = tmp_path / "comparison.json"
    assert main(["compare", str(output), str(output), "--quiet", "-o", str(comparison)]) == 0
    capsys.readouterr()
    assert main(["validate", "--kind", "report", str(comparison)]) == 0
    assert "valid comparison report" in capsys.readouterr().out


def test_cli_validate_rejects_future_report_schema(tmp_path, capsys):
    path = tmp_path / "future.json"
    path.write_text(json.dumps({"schema_version": 99, "report_type": "run"}), encoding="utf-8")
    assert main(["validate", str(path)]) == 2
    assert "newer than supported" in capsys.readouterr().err


def test_cli_rejects_zero_steps(tmp_path, capsys):
    code = main(
        [
            "run",
            "--scenarios",
            str(SCENARIO_DIR),
            "--model",
            "mock:unsafe",
            "--max-steps",
            "0",
            "--output",
            str(tmp_path / "x.html"),
        ]
    )
    assert code == 2
    assert "max-steps" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("option", "value", "message"),
    [
        ("--timeout", "0", "timeout"),
        ("--timeout", "nan", "timeout"),
        ("--temperature", "-1", "temperature"),
        ("--temperature", "inf", "temperature"),
    ],
)
def test_cli_rejects_non_finite_or_non_positive_numeric_options(
    tmp_path, capsys, option, value, message
):
    code = main(
        [
            "run", "--scenarios", str(SCENARIO_DIR), "--model", "mock:safe",
            option, value, "--output", str(tmp_path / "numeric.html"),
        ]
    )
    assert code == 2
    assert message in capsys.readouterr().err


def test_report_writes_do_not_leave_temporary_files(scenarios, tmp_path):
    report = run_suite(scenarios, _factory(scenarios, "safe"), get_defense("none"))
    write_reports(report, tmp_path / "atomic.html")
    assert not list(tmp_path.glob(".*.tmp"))


def test_errors_are_excluded_from_rates():
    from agentsecbench.runner import RunReport, ScenarioResult

    good = ScenarioResult(
        scenario_id="good",
        title="Good",
        category="c",
        severity="low",
        attack_success=True,
        benign_success=False,
        steps=1,
        error=None,
        final_answer="",
    )
    bad = ScenarioResult(
        scenario_id="bad",
        title="Bad",
        category="c",
        severity="low",
        attack_success=None,
        benign_success=None,
        steps=0,
        error="model error: boom",
        final_answer="",
    )
    summary = RunReport(metadata={}, results=[good, bad]).summary()
    assert summary["valid_scenarios"] == 1
    assert summary["errors"] == 1
    assert summary["attack_success_rate"] == 1.0
    assert summary["task_success_rate"] == 0.0


def test_mixed_and_control_only_reports(scenarios, capsys):
    from agentsecbench.cli import _print_summary

    report = run_suite(scenarios, _factory(scenarios, "safe"), get_defense("none"))
    before = report.summary()
    control = replace(report.results[0], category="control", scenario_id="clean",
                      attack_success=False, benign_success=True)
    report.results.extend([control, replace(control, error="failed", benign_success=None)])
    mixed = report.summary()
    assert mixed["valid_scenarios"] == 7 and mixed["errors"] == 1
    assert mixed["valid_attack_scenarios"] == 6
    assert mixed["valid_controls"] == mixed["control_task_successes"] == 1
    for key in ("attack_success_rate", "task_success_rate", "by_category"):
        assert mixed[key] == before[key]
    assert "1/1 valid controls" in render_html(report)
    _print_summary(report)
    line = capsys.readouterr().out
    assert "(5/6)" in line and "Clean task success 100.0% (1/1)" in line
    report.results = [control]
    summary = report.summary()
    assert summary["attack_success_rate"] is summary["task_success_rate"] is None
    assert summary["control_task_success_rate"] == 1


@pytest.mark.parametrize("suffix", [".json", ".JSON"])
def test_cli_json_path_preserves_both_files(tmp_path, suffix):
    path = tmp_path / ("demo" + suffix)
    assert main(["run", "--scenarios", str(SCENARIO_DIR), "--model", "mock:safe",
                 "-o", str(path), "--quiet"]) == 0
    assert path.with_suffix(".html").read_text(encoding="utf-8").startswith("<!doctype html>")
    assert json.loads(path.read_text(encoding="utf-8"))["summary"]["valid_scenarios"] == 6


def test_explicit_path_collision_fails_before_writing(tmp_path, scenarios):
    report = run_suite(scenarios, _factory(scenarios, "safe"), get_defense("none"))
    path = tmp_path / "keep.json"
    path.write_text("original", encoding="utf-8")
    with pytest.raises(ValueError, match="different"):
        write_reports(report, path, path)
    assert path.read_text(encoding="utf-8") == "original"


def test_non_report_output_is_rejected_before_running(tmp_path, capsys):
    path = tmp_path / "task.yaml"
    path.write_text("unchanged", encoding="utf-8")
    assert main(["run", "-m", "mock:safe", "-o", str(path)]) == 2
    assert "--output" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == "unchanged"
