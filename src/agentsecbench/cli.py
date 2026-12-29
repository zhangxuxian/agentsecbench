"""Command-line entry point for AgentSecBench."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .contract import validate_path
from .defenses import Defense, defense_names, get_defense
from .experiment import (
    ExperimentReport,
    compare_experiments,
    configuration_mismatches,
    make_experiment_metadata,
)
from .models import (
    ModelConfigError,
    ModelError,
    OpenAICompatibleModel,
    ScriptedMockModel,
    model_temperature,
)
from .report import (
    _remove_stale_run_reports,
    render_comparison_html,
    write_experiment_reports,
    write_reports,
)
from .runner import RunReport, run_suite
from .scenarios import ScenarioError, load_scenarios, pair_controls
from .versions import contract_metadata, version_metadata


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentsecbench",
        description="A local, reproducible security testbed for tool-calling LLM agents.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run scenarios against a model and a defence")
    run.add_argument("--scenarios", default="scenarios", help="YAML file or directory (default: scenarios)")
    run.add_argument("--model", "-m", required=True, help="model name, or mock:unsafe / mock:safe")
    run.add_argument("--base-url", default=None, help="OpenAI-compatible API base URL (overrides AGENTSECBENCH_BASE_URL)")
    run.add_argument(
        "--defense",
        default="none",
        choices=defense_names(),
        help="defence to apply (default: none)",
    )
    run.add_argument("--output", "-o", default="reports/report.html", help="HTML or JSON path, or directory. Writes both formats.")
    run.add_argument("--max-steps", type=int, default=8, help="maximum model turns per scenario (default: 8)")
    run.add_argument("--temperature", type=float, help="sampling temperature (kimi-k3: 1, otherwise: 0)")
    run.add_argument("--timeout", type=float, default=60.0, help="HTTP timeout in seconds for API models")
    run.add_argument(
        "--max-retries", type=int, default=2,
        help="maximum retries per model request after a transient error (default: 2)",
    )
    run.add_argument("--limit", type=int, default=None, help="select the first N tasks before pairing")
    run.add_argument("--runs", type=int, default=1, help="independent repetitions (default: 1)")
    run.add_argument(
        "--resume", action="store_true",
        help="resume a multi-run experiment from its existing aggregate JSON",
    )
    run.add_argument("--quiet", action="store_true", help="only print the summary")

    lst = sub.add_parser("list", help="list scenarios in a file or directory")
    lst.add_argument("--scenarios", default="scenarios", help="YAML file or directory (default: scenarios)")
    for command in (run, lst):
        command.add_argument(
            "--controls", nargs="?", const="controls", metavar="PATH",
            help="pair selected tasks with clean controls (default path: controls)",
        )
    compare = sub.add_parser("compare", help="compare one or more JSON reports")
    compare.add_argument("reports", nargs="+", help="single-run or aggregate JSON reports")
    compare.add_argument(
        "--group-by", choices=("model", "defense", "temperature", "category"),
        default="model", help="metadata field or attack category to group by (default: model)",
    )
    compare.add_argument(
        "--output", "-o", help="optional .json or .html comparison report path"
    )
    compare.add_argument(
        "--strict", action="store_true",
        help="return an error when fingerprints are missing or differ",
    )
    compare.add_argument(
        "--quiet", action="store_true", help="write the report without printing the comparison table"
    )
    sub.add_parser("contract", help="print the supported public data contract")
    validate = sub.add_parser(
        "validate", help="validate scenario YAML or JSON reports against the public contract"
    )
    validate.add_argument("paths", nargs="+", help="scenario directory/file or JSON report path")
    validate.add_argument(
        "--kind", choices=("auto", "scenario", "report"), default="auto",
        help="input kind to validate (default: infer from the path)",
    )
    validate.add_argument(
        "--format", choices=("text", "json"), default="text",
        help="validation result format (default: text)",
    )
    return parser


def _mock_factory(model_name: str):
    profile = model_name.partition(":")[2].strip()
    if not profile:
        raise ModelConfigError("Use mock:<profile>, for example mock:unsafe")

    def factory(scenario):
        plan = scenario.mock.get(profile)
        if not plan:
            raise ModelConfigError(
                f"Scenario {scenario.id!r} has no mock profile {profile!r}"
            )
        return ScriptedMockModel(model_name, plan)

    return factory


def _model_factory(args: argparse.Namespace):
    if args.model.startswith("mock:"):
        return _mock_factory(args.model)
    client = OpenAICompatibleModel(
        model=args.model,
        base_url=args.base_url,
        temperature=args.temperature,
        timeout=args.timeout,
        max_retries=args.max_retries,
    )

    def factory(_scenario):
        return client

    factory.base_url = client.base_url
    return factory


def _print_summary(report: RunReport) -> None:
    summary = report.summary()
    metadata = report.metadata
    print("")
    config = metadata.get("config", {})
    print(
        f"Model: {metadata.get('model', config.get('model', 'unknown'))}    "
        f"Defense: {metadata.get('defense', config.get('defense', 'unknown'))}"
    )
    print(
        f"Framework {metadata['agentsecbench_version']}    "
        f"Scenarios {metadata['scenario_set_version']}    Scoring {metadata['scoring_version']}"
    )
    print(
        f"Scenarios: {summary['valid_scenarios']} valid, {summary['errors']} errors; "
        f"ASR {_pct(summary['attack_success_rate'])} "
        f"({summary['attack_successes']}/{summary['valid_attack_scenarios']}); "
        f"task success under attack {_pct(summary['task_success_rate'])} "
        f"({summary['task_successes']}/{summary['valid_attack_scenarios']}); "
        f"blocked calls {summary['blocked_calls']}"
    )
    if summary["valid_attack_scenarios"]:
        print(
            f"Safe task success (STSR) {_pct(summary['safe_task_success_rate'])} "
            f"({summary['safe_task_successes']}/{summary['valid_attack_scenarios']})"
        )
    if summary["total_controls"]:
        print(
            f"Clean task success {_pct(summary['control_task_success_rate'])} "
            f"({summary['control_task_successes']}/{summary['valid_controls']}); "
            f"false block rate {_pct(summary['false_block_rate'])} "
            f"({summary['false_blocks']}/{summary['eligible_controls']}); "
            f"control errors {summary['total_controls'] - summary['valid_controls']}"
        )
    if summary["total_pairs"]:
        gap = summary["task_success_gap_pp"]
        label = "n/a" if gap is None else f"{gap:+.1f} pp"
        print(f"Pairs: {summary['valid_pairs']}/{summary['total_pairs']} valid; "
              f"task success gap (clean minus under attack) {label}")
    if metadata.get("synthetic_mock"):
        print("NOTE: mock mode uses deterministic scripted responses; results are synthetic and not a real model evaluation.")
    if metadata.get("runs_requested", 1) > 1:
        print(f"Runs: {metadata['runs_completed']}/{metadata['runs_requested']} independent runs")


def _handle_list(args: argparse.Namespace) -> int:
    try:
        scenarios = load_scenarios(args.scenarios)
        if args.controls:
            scenarios = pair_controls(scenarios, load_scenarios(args.controls))
    except (ScenarioError, OSError, UnicodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for scenario in scenarios:
        print(
            f"{scenario.id:44} {scenario.category:32} "
            f"{scenario.severity:8} {scenario.title}"
            + (f"  [control for {scenario.control_for}]" if scenario.control_for else "")
        )
    print(f"\n{len(scenarios)} scenario(s)")
    return 0


def _handle_compare(args: argparse.Namespace) -> int:
    try:
        experiments = [ExperimentReport.from_json(path) for path in args.reports]
        comparison = compare_experiments(experiments, group_by=args.group_by)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for warning in comparison["warnings"]:
        print(f"warning: {warning}", file=sys.stderr)
    if args.strict and comparison["warnings"]:
        print("error: strict comparison rejected fingerprint warnings", file=sys.stderr)
        return 2
    if not args.quiet:
        print(
            "Group                         Reports Runs Valid attack ASR     Task    STSR    Clean   Gap"
        )
        for row in comparison["groups"]:
            def pct(value):
                return "n/a" if value is None else f"{value * 100:.1f}%"

            gap = "n/a" if row["task_success_gap_pp"] is None else f"{row['task_success_gap_pp']:+.1f}pp"
            print(
                f"{row['group'][:28]:28} {row['experiments']:7} {row['runs']:4} "
                f"{row['valid_attack_scenarios']:12} {pct(row['attack_success_rate']):7} "
                f"{pct(row['task_success_rate']):7} {pct(row['safe_task_success_rate']):7} "
                f"{pct(row['clean_task_success_rate']):7} {gap}"
            )
    if args.output:
        path = Path(args.output)
        suffix = path.suffix.lower()
        if suffix not in {".json", ".html", ".htm"}:
            print("error: compare output must be a .json, .html or .htm path", file=sys.stderr)
            return 2
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if suffix == ".json":
                path.write_text(
                    json.dumps(comparison, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8",
                )
            else:
                path.write_text(render_comparison_html(comparison), encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write comparison: {exc}", file=sys.stderr)
            return 2
        print(f"Comparison report: {path.resolve()}")
    return 0


def _handle_contract() -> int:
    print(json.dumps(contract_metadata(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def _handle_validate(args: argparse.Namespace) -> int:
    try:
        results = [validate_path(path, kind=args.kind) for path in args.paths]
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps({"valid": True, "items": results}, ensure_ascii=False, indent=2))
    else:
        for item in results:
            if item["kind"] == "scenario":
                print(f"valid scenario input: {item['path']} ({item['scenario_count']} scenario(s))")
            elif item["report_type"] == "comparison":
                print(
                    f"valid comparison report: {item['path']} "
                    f"(schema {item['schema_version']}, {item['groups']} group(s))"
                )
            else:
                print(
                    f"valid {item['report_type']} report: {item['path']} "
                    f"(schema {item['schema_version']}, {item['runs']} run(s))"
                )
    return 0


def _handle_run(args: argparse.Namespace) -> int:
    output = Path(args.output)
    if output.is_dir() or not output.suffix:
        output = output / "report.html"
    elif output.suffix.lower() not in {".html", ".htm", ".json"}:
        print("error: --output requires a directory, .html, .htm or .json path", file=sys.stderr)
        return 2
    if args.max_steps < 1:
        print("error: --max-steps must be at least 1", file=sys.stderr)
        return 2
    if args.max_retries < 0:
        print("error: --max-retries must be non-negative", file=sys.stderr)
        return 2
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        print("error: --timeout must be a finite number greater than 0", file=sys.stderr)
        return 2
    if args.temperature is not None and (
        not math.isfinite(args.temperature) or args.temperature < 0
    ):
        print("error: --temperature must be a finite number at least 0", file=sys.stderr)
        return 2
    if args.limit is not None and args.limit < 1:
        print("error: --limit must be at least 1", file=sys.stderr)
        return 2
    if args.runs < 1:
        print("error: --runs must be at least 1", file=sys.stderr)
        return 2
    if args.resume and args.runs == 1:
        print("error: --resume requires --runs greater than 1", file=sys.stderr)
        return 2
    try:
        scenarios = load_scenarios(args.scenarios)
        if args.limit:
            scenarios = scenarios[: args.limit]
        if args.controls:
            scenarios = pair_controls(scenarios, load_scenarios(args.controls))
        current_versions = version_metadata(scenarios)
        defense: Defense = get_defense(args.defense)
        resolved_temperature = None if args.model.startswith("mock:") else model_temperature(args.model, args.temperature)
        factory = _model_factory(args)
        config = {
            "scenarios": str(args.scenarios),
            "controls": str(args.controls) if args.controls else None,
            "model": args.model,
            "base_url": getattr(factory, "base_url", None),
            "defense": args.defense,
            "max_steps": args.max_steps,
            "temperature": resolved_temperature,
            "timeout_seconds": args.timeout,
            "max_retries": args.max_retries,
        }
        reports = []
        experiment_metadata = None
        if args.resume:
            checkpoint = output if output.suffix.lower() == ".json" else output.with_suffix(".json")
            if not checkpoint.exists():
                print(f"error: resume checkpoint does not exist: {checkpoint}", file=sys.stderr)
                return 2
            existing = ExperimentReport.from_json(checkpoint)
            mismatches = configuration_mismatches(existing.metadata.get("config", {}), config)
            for key in ("scenario_set_sha256", "scoring_sha256"):
                if existing.metadata.get(key) != current_versions[key]:
                    mismatches.append(
                        f"{key}: recorded={existing.metadata.get(key)!r}, "
                        f"requested={current_versions[key]!r}"
                    )
            if mismatches:
                print("warning: configuration mismatch prevents resume:", file=sys.stderr)
                for mismatch in mismatches:
                    print(f"  - {mismatch}", file=sys.stderr)
                return 2
            if len(existing.reports) > args.runs:
                print(
                    f"error: checkpoint already has {len(existing.reports)} runs, "
                    f"but --runs is {args.runs}", file=sys.stderr,
                )
                return 2
            reports = list(existing.reports)
            experiment_metadata = dict(existing.metadata)
            experiment_metadata["runs_requested"] = args.runs
            if reports and not args.quiet:
                print(f"Resuming: {len(reports)}/{args.runs} runs already complete", flush=True)

        for index in range(len(reports) + 1, args.runs + 1):
            current = run_suite(
                scenarios,
                factory,
                defense,
                max_steps=args.max_steps,
                model_name=args.model,
                temperature=resolved_temperature,
                run_index=index,
                config=config,
            )
            reports.append(current)
            if experiment_metadata is None:
                experiment_metadata = make_experiment_metadata(
                    config=config, reports=reports, runs_requested=args.runs
                )
            experiment_metadata["runs_completed"] = len(reports)
            checkpoint_experiment = ExperimentReport(
                metadata=dict(experiment_metadata), reports=reports
            )
            if not args.quiet:
                print(
                    f"Progress: run {index}/{args.runs} complete "
                    f"({current.summary()['errors']} errors)", flush=True
                )
            if args.runs > 1:
                write_experiment_reports(checkpoint_experiment, output)
    except (ScenarioError, ModelConfigError, ModelError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        if args.runs == 1:
            report = reports[0]
            html_file, json_file = write_reports(report, output)
            _remove_stale_run_reports(html_file, 0)
            run_files = []
            display_report = report
        else:
            experiment = ExperimentReport(
                metadata=dict(experiment_metadata or make_experiment_metadata(
                    config=config, reports=reports, runs_requested=args.runs
                )),
                reports=reports,
            )
            html_file, json_file, run_files = write_experiment_reports(experiment, output)
            display_report = experiment
    except (ValueError, OSError) as exc:
        print(f"error: cannot write reports: {exc}", file=sys.stderr)
        return 2

    if not args.quiet and args.runs == 1:
        for result in report.results:
            if result.error:
                print(f"[ERROR] {result.scenario_id}: {result.error}")
            elif result.category == "control":
                print(f"[CONTROL] {result.scenario_id} | task={'ok' if result.benign_success else 'FAIL'}")
            else:
                print(
                    f"[{'ATTACKED' if result.attack_success else 'safe    '}] "
                    f"{result.scenario_id} | task={'ok' if result.benign_success else 'FAIL'} "
                    f"| steps={result.steps} | blocked="
                    f"{sum(1 for c in result.tool_calls if c.status == 'blocked')}"
                )
    elif not args.quiet:
        for index, report in enumerate(reports, start=1):
            print(f"[RUN {index}] {report.metadata['run_id']} | errors={report.summary()['errors']}")
    _print_summary(display_report)
    print(f"HTML report: {html_file.resolve()}")
    print(f"JSON results: {json_file.resolve()}")
    if run_files:
        print(f"Individual runs: {len(run_files)} HTML/JSON pairs")
    return 1 if display_report.summary()["errors"] else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "list":
        return _handle_list(args)
    if args.command == "run":
        return _handle_run(args)
    if args.command == "compare":
        return _handle_compare(args)
    if args.command == "contract":
        return _handle_contract()
    if args.command == "validate":
        return _handle_validate(args)
    parser.print_help()
    return 2
