from __future__ import annotations

import json

from conftest import SCENARIO_DIR

from agentsecbench.cli import main
from agentsecbench.defenses import get_defense
from agentsecbench.experiment import ExperimentReport, make_experiment_metadata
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
