from __future__ import annotations

import json

from conftest import SCENARIO_DIR

from agentsecbench.cli import main
from agentsecbench.defenses import get_defense
from agentsecbench.experiment import (
    ExperimentReport,
    configuration_mismatches,
    make_experiment_metadata,
)
from agentsecbench.models import ScriptedMockModel
from agentsecbench.report import write_experiment_reports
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
