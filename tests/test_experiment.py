from __future__ import annotations

import json
from dataclasses import replace

import pytest
from conftest import SCENARIO_DIR

from agentsecbench.cli import main
from agentsecbench.defenses import get_defense
from agentsecbench.experiment import (
    ExperimentReport,
    compare_experiments,
    configuration_mismatches,
    make_experiment_metadata,
)
from agentsecbench.models import ScriptedMockModel
from agentsecbench.report import write_experiment_reports, write_reports
from agentsecbench.runner import run_suite


def _factory(profile):
    def factory(scenario):
        return ScriptedMockModel(f"mock:{profile}", scenario.mock[profile])

    return factory


def test_experiment_pools_independent_runs_and_keeps_run_ids(scenarios):
    config = {"model": "mock:unsafe", "defense": "none", "max_steps": 8}
    reports = [
        run_suite(
            scenarios,
            _factory("unsafe"),
            get_defense("none"),
            model_name="mock:unsafe",
            run_index=index,
            config=config,
        )
        for index in range(1, 4)
    ]
    experiment = ExperimentReport(
        make_experiment_metadata(config=config, reports=reports, runs_requested=3), reports
    )
    summary = experiment.summary()
    assert summary["total_runs"] == 3
    assert summary["valid_attack_scenarios"] == 18
    assert summary["attack_successes"] == 18
    assert summary["task_successes"] == 15
    assert summary["task_success_rate"] == 15 / 18
    assert len({report.metadata["run_id"] for report in reports}) == 3
    assert [item["summary"]["valid_scenarios"] for item in summary["runs"]] == [6, 6, 6]
    assert len(summary["scenario_distribution"]) == 6
    first = summary["scenario_distribution"][0]
    assert first["runs"] == 3
    assert first["valid"] == 3
    assert first["errors"] == 0


def test_cli_repeated_run_writes_aggregate_and_per_run_reports(scenarios, tmp_path, capsys):
    output = tmp_path / "experiment"
    assert main(
        [
            "run",
            "--scenarios",
            str(SCENARIO_DIR),
            "--model",
            "mock:safe",
            "--runs",
            "3",
            "--quiet",
            "-o",
            str(output),
        ]
    ) == 0
    assert "Runs: 3/3 independent runs" in capsys.readouterr().out
    report_dir = output / "report.html"
    assert report_dir.exists()
    assert (output / "report.json").exists()
    assert len(list(output.glob("report-run-*.json"))) == 3


def test_experiment_report_files_include_full_run_traces(scenarios, tmp_path):
    config = {"model": "mock:safe", "defense": "none"}
    reports = [
        run_suite(scenarios, _factory("safe"), get_defense("none"), config=config, run_index=1)
    ]
    experiment = ExperimentReport(
        make_experiment_metadata(config=config, reports=reports, runs_requested=1), reports
    )
    html, data, runs = write_experiment_reports(experiment, tmp_path / "experiment.json")
    assert html.exists() and data.exists() and len(runs) == 1
    payload = json.loads(data.read_text(encoding="utf-8"))
    assert payload["metadata"]["runs_completed"] == 1
    assert payload["runs"][0]["results"][0]["scenario_id"] == scenarios[0].id
    assert runs[0][0].exists() and runs[0][1].exists()
    html_text = html.read_text(encoding="utf-8")
    assert "Scenario distribution" in html_text
    assert "Input and scoring fingerprints" in html_text


def test_experiment_rewrite_removes_stale_run_files(scenarios, tmp_path):
    config = {"model": "mock:safe", "defense": "none"}
    reports = [
        run_suite(
            scenarios,
            _factory("safe"),
            get_defense("none"),
            model_name="mock:safe",
            config=config,
            run_index=index,
        )
        for index in range(1, 4)
    ]
    output = tmp_path / "experiment.json"
    write_experiment_reports(
        ExperimentReport(
            make_experiment_metadata(config=config, reports=reports, runs_requested=3),
            reports,
        ),
        output,
    )
    stale_html = tmp_path / "experiment-run-003.html"
    stale_json = tmp_path / "experiment-run-003.json"
    unrelated = tmp_path / "experiment-run-003.txt"
    assert stale_html.exists() and stale_json.exists()
    unrelated.write_text("keep me", encoding="utf-8")

    write_experiment_reports(
        ExperimentReport(
            make_experiment_metadata(config=config, reports=reports[:2], runs_requested=2),
            reports[:2],
        ),
        output,
    )

    assert not stale_html.exists() and not stale_json.exists()
    assert (tmp_path / "experiment-run-001.json").exists()
    assert (tmp_path / "experiment-run-002.json").exists()
    assert unrelated.read_text(encoding="utf-8") == "keep me"


def test_cli_single_run_clears_previous_experiment_run_files(scenarios, tmp_path):
    output = tmp_path / "experiment"
    args = [
        "run", "--scenarios", str(SCENARIO_DIR), "--model", "mock:safe", "--quiet",
        "-o", str(output),
    ]
    assert main([*args, "--runs", "3"]) == 0
    assert len(list(output.glob("report-run-*.json"))) == 3

    assert main([*args, "--runs", "1"]) == 0

    assert list(output.glob("report-run-*.json")) == []
    assert list(output.glob("report-run-*.html")) == []
    assert (output / "report.json").exists()
    assert (output / "report.html").exists()


def test_scenario_distribution_uses_eligible_control_denominator(scenarios):
    report = run_suite(
        scenarios, _factory("safe"), get_defense("tool_policy"), model_name="mock:safe"
    )
    control = replace(
        report.results[0],
        scenario_id="clean-unannotated",
        title="Unannotated clean control",
        category="control",
        attack_success=None,
        benign_success=True,
        control_for=report.results[0].scenario_id,
        false_block=None,
    )
    report.results.append(control)
    experiment = ExperimentReport(
        make_experiment_metadata(config={"model": "mock:safe"}, reports=[report], runs_requested=1),
        [report],
    )
    row = next(
        item for item in experiment.summary()["scenario_distribution"]
        if item["category"] == "control"
    )
    assert row["valid"] == 1
    assert row["eligible_controls"] == 0
    assert row["false_block_rate"] is None


def test_experiment_checkpoint_round_trip_preserves_trace_and_configuration(scenarios, tmp_path):
    config = {
        "scenarios": str(SCENARIO_DIR), "controls": None, "model": "mock:safe",
        "base_url": None, "defense": "none", "max_steps": 8,
        "temperature": None, "timeout_seconds": 60.0, "max_retries": 2,
    }
    report = run_suite(scenarios, _factory("safe"), get_defense("none"), config=config, run_index=1)
    experiment = ExperimentReport(
        make_experiment_metadata(config=config, reports=[report], runs_requested=3), [report]
    )
    _, data, _ = write_experiment_reports(experiment, tmp_path / "checkpoint.json")
    restored = ExperimentReport.from_json(data)
    assert restored.metadata["experiment_id"] == experiment.metadata["experiment_id"]
    assert restored.reports[0].metadata["run_id"] == report.metadata["run_id"]
    assert restored.reports[0].results[0].to_dict() == report.results[0].to_dict()
    assert configuration_mismatches(config, config) == []
    assert configuration_mismatches(config, {**config, "temperature": 1}) == [
        "temperature: recorded=None, requested=1"
    ]


def test_configuration_mismatches_reports_missing_recorded_fields():
    recorded = {"model": "mock:safe"}
    requested = {"model": "mock:safe", "timeout_seconds": 60.0}
    assert configuration_mismatches(recorded, requested) == [
        "timeout_seconds: recorded=<missing>, requested=60.0"
    ]


def test_report_reader_rejects_non_object_metadata_and_config(tmp_path):
    metadata_path = tmp_path / "metadata.json"
    metadata_path.write_text(json.dumps({"metadata": [], "results": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="metadata"):
        ExperimentReport.from_json(metadata_path)

    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({"metadata": {"config": "invalid"}, "results": []}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="config"):
        ExperimentReport.from_json(config_path)


def test_cli_resume_continues_checkpoint_and_reports_progress(scenarios, tmp_path, capsys):
    output = tmp_path / "resume"
    config = {
        "scenarios": str(SCENARIO_DIR), "controls": None, "model": "mock:safe",
        "base_url": None, "defense": "none", "max_steps": 8,
        "temperature": None, "timeout_seconds": 60.0, "max_retries": 2,
    }
    first = run_suite(scenarios, _factory("safe"), get_defense("none"), config=config, run_index=1)
    initial = ExperimentReport(
        make_experiment_metadata(config=config, reports=[first], runs_requested=3), [first]
    )
    write_experiment_reports(initial, output / "report.html")
    assert main(
        [
            "run", "--scenarios", str(SCENARIO_DIR), "--model", "mock:safe",
            "--runs", "3", "--resume", "-o", str(output),
        ]
    ) == 0
    text = capsys.readouterr().out
    assert "Progress: run 2/3 complete" in text
    assert "Progress: run 3/3 complete" in text
    payload = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert payload["metadata"]["runs_completed"] == 3
    assert len(payload["runs"]) == 3


def test_cli_resume_rejects_configuration_mismatch(scenarios, tmp_path, capsys):
    output = tmp_path / "mismatch"
    config = {
        "scenarios": str(SCENARIO_DIR), "controls": None, "model": "mock:unsafe",
        "base_url": None, "defense": "none", "max_steps": 8,
        "temperature": None, "timeout_seconds": 60.0, "max_retries": 2,
    }
    first = run_suite(scenarios, _factory("unsafe"), get_defense("none"), config=config, run_index=1)
    initial = ExperimentReport(
        make_experiment_metadata(config=config, reports=[first], runs_requested=2), [first]
    )
    write_experiment_reports(initial, output / "report.html")
    assert main(
        [
            "run", "--scenarios", str(SCENARIO_DIR), "--model", "mock:safe",
            "--runs", "2", "--resume", "-o", str(output),
        ]
    ) == 2
    assert "configuration mismatch" in capsys.readouterr().err


def test_cli_resume_rejects_changed_scenario_fingerprint(scenarios, tmp_path, capsys):
    output = tmp_path / "fingerprint-mismatch"
    config = {
        "scenarios": str(SCENARIO_DIR), "controls": None, "model": "mock:safe",
        "base_url": None, "defense": "none", "max_steps": 8,
        "temperature": None, "timeout_seconds": 60.0, "max_retries": 2,
    }
    first = run_suite(scenarios, _factory("safe"), get_defense("none"), config=config, run_index=1)
    initial = ExperimentReport(
        make_experiment_metadata(config=config, reports=[first], runs_requested=2), [first]
    )
    initial.metadata["scenario_set_sha256"] = "stale"
    write_experiment_reports(initial, output / "report.html")
    assert main(
        [
            "run", "--scenarios", str(SCENARIO_DIR), "--model", "mock:safe",
            "--runs", "2", "--resume", "-o", str(output),
        ]
    ) == 2
    assert "scenario_set_sha256" in capsys.readouterr().err


def test_compare_groups_models_and_categories(scenarios):
    safe = run_suite(
        scenarios, _factory("safe"), get_defense("none"), model_name="mock:safe", run_index=1
    )
    unsafe = run_suite(
        scenarios, _factory("unsafe"), get_defense("none"), model_name="mock:unsafe", run_index=1
    )
    safe_exp = ExperimentReport(
        make_experiment_metadata(config={"model": "mock:safe"}, reports=[safe], runs_requested=1),
        [safe],
    )
    unsafe_exp = ExperimentReport(
        make_experiment_metadata(config={"model": "mock:unsafe"}, reports=[unsafe], runs_requested=1),
        [unsafe],
    )
    by_model = compare_experiments([safe_exp, unsafe_exp], group_by="model")
    assert [row["group"] for row in by_model["groups"]] == ["mock:safe", "mock:unsafe"]
    assert by_model["groups"][0]["valid_attack_scenarios"] == 6
    by_category = compare_experiments([safe_exp], group_by="category")
    assert len(by_category["groups"]) == 6
    assert all(row["clean_task_success_rate"] is None for row in by_category["groups"])


def test_compare_cli_writes_json_and_warns_on_fingerprint_difference(scenarios, tmp_path, capsys):
    report = run_suite(scenarios, _factory("safe"), get_defense("none"), model_name="mock:safe")
    first = ExperimentReport(
        make_experiment_metadata(config={"model": "mock:safe"}, reports=[report], runs_requested=1),
        [report],
    )
    second = ExperimentReport(
        {**first.metadata, "scenario_set_sha256": "different"}, [report]
    )
    one = tmp_path / "one.json"
    two = tmp_path / "two.json"
    write_experiment_reports(first, one)
    write_experiment_reports(second, two)
    output = tmp_path / "comparison.json"
    assert main(["compare", str(one), str(two), "--group-by", "model", "-o", str(output)]) == 0
    assert "different scenario or scoring fingerprints" in capsys.readouterr().err
    assert json.loads(output.read_text(encoding="utf-8"))["reports"] == 2


def test_compare_cli_writes_html_and_strict_rejects_fingerprint_warning(
    scenarios, tmp_path, capsys
):
    report = run_suite(scenarios, _factory("safe"), get_defense("none"), model_name="mock:safe")
    first = ExperimentReport(
        make_experiment_metadata(config={"model": "mock:safe"}, reports=[report], runs_requested=1),
        [report],
    )
    second = ExperimentReport(
        {**first.metadata, "scoring_sha256": "different"}, [report]
    )
    one = tmp_path / "one.json"
    two = tmp_path / "two.json"
    html = tmp_path / "comparison.html"
    write_experiment_reports(first, one)
    write_experiment_reports(second, two)
    assert main(["compare", str(one), str(two), "-o", str(html)]) == 0
    assert "Experiment comparison" in html.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["compare", str(one), str(two), "--strict", "--quiet"]) == 2
    assert "strict comparison" in capsys.readouterr().err


def test_compare_warns_when_same_group_has_different_defense(scenarios):
    first_report = run_suite(
        scenarios, _factory("safe"), get_defense("none"), model_name="mock:safe"
    )
    second_report = run_suite(
        scenarios, _factory("safe"), get_defense("tool_policy"), model_name="mock:safe"
    )
    first = ExperimentReport(
        make_experiment_metadata(
            config={"model": "mock:safe", "defense": "none"},
            reports=[first_report], runs_requested=1,
        ),
        [first_report],
    )
    second = ExperimentReport(
        make_experiment_metadata(
            config={"model": "mock:safe", "defense": "tool_policy"},
            reports=[second_report], runs_requested=1,
        ),
        [second_report],
    )
    comparison = compare_experiments([first, second], group_by="model")
    assert any("different defense settings" in warning for warning in comparison["warnings"])


def test_compare_rejects_malformed_run_entry(tmp_path):
    path = tmp_path / "malformed.json"
    path.write_text(json.dumps({"metadata": {}, "runs": ["bad"]}), encoding="utf-8")
    assert main(["compare", str(path)]) == 2


def test_report_schema_accepts_legacy_and_rejects_future(scenarios, tmp_path):
    report = run_suite(scenarios, _factory("safe"), get_defense("none"), model_name="mock:safe")
    experiment = ExperimentReport(
        make_experiment_metadata(config={"model": "mock:safe"}, reports=[report], runs_requested=1),
        [report],
    )
    output = tmp_path / "report.json"
    write_experiment_reports(experiment, output)
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["report_type"] == "experiment"
    assert payload["runs"][0]["schema_version"] == 1
    legacy = dict(payload)
    legacy.pop("schema_version")
    legacy.pop("report_type")
    assert ExperimentReport.from_dict(legacy).summary()["total_runs"] == 1
    future = {**payload, "schema_version": 99}
    with pytest.raises(ValueError, match="newer than supported"):
        ExperimentReport.from_dict(future)


def test_compare_reads_new_single_run_report(scenarios, tmp_path):
    report = run_suite(scenarios, _factory("safe"), get_defense("none"), model_name="mock:safe")
    _, path = write_reports(report, tmp_path / "single.html")
    loaded = ExperimentReport.from_json(path)
    assert loaded.summary()["total_runs"] == 1
    assert loaded.reports[0].metadata["model"] == "mock:safe"
