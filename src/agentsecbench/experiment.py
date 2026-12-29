"""Repeated-run experiments and aggregate summaries."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from .agent import ToolCallRecord
from .runner import RunReport, ScenarioResult
from .versions import REPORT_SCHEMA_VERSION


def _validate_schema(data: dict[str, Any], *, expected_type: str | None = None) -> None:
    """Accept reports from before schema versioning and reject future formats."""
    raw_version = data.get("schema_version", 0)
    if isinstance(raw_version, bool) or not isinstance(raw_version, int) or raw_version < 0:
        raise ValueError("report schema_version must be a non-negative integer")
    if raw_version > REPORT_SCHEMA_VERSION:
        raise ValueError(
            f"report schema version {raw_version} is newer than supported version "
            f"{REPORT_SCHEMA_VERSION}"
        )
    report_type = data.get("report_type")
    legacy_single_run = expected_type == "experiment" and report_type == "run" and "results" in data
    if report_type is not None and report_type != expected_type and not legacy_single_run:
        raise ValueError(f"expected {expected_type} report, got {report_type!r}")


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


CONFIG_KEYS = (
    "scenarios", "controls", "model", "base_url", "defense", "max_steps",
    "temperature", "timeout_seconds", "max_retries",
)
COMPARABILITY_KEYS = (
    "agentsecbench_version", "scenario_set_version", "scoring_version", "model",
    "base_url", "defense", "max_steps", "temperature", "timeout_seconds", "max_retries",
)


def configuration_mismatches(recorded: dict[str, Any], requested: dict[str, Any]) -> list[str]:
    """Return human-readable differences for fields that affect comparability."""
    if not isinstance(recorded, dict) or not isinstance(requested, dict):
        raise ValueError("experiment configuration must be an object")
    missing = object()
    mismatches = []
    for key in CONFIG_KEYS:
        recorded_value = recorded.get(key, missing)
        requested_value = requested.get(key, missing)
        if recorded_value == requested_value:
            continue
        recorded_text = "<missing>" if recorded_value is missing else repr(recorded_value)
        requested_text = "<missing>" if requested_value is missing else repr(requested_value)
        mismatches.append(f"{key}: recorded={recorded_text}, requested={requested_text}")
    return mismatches


def _run_report_from_dict(data: Any) -> RunReport:
    if not isinstance(data, dict):
        raise ValueError("run entry must be an object")
    _validate_schema(data, expected_type="run")
    raw_metadata = data.get("metadata", {})
    if not isinstance(raw_metadata, dict):
        raise ValueError("run metadata must be an object")
    if "config" in raw_metadata and not isinstance(raw_metadata["config"], dict):
        raise ValueError("run metadata config must be an object")
    raw_results = data.get("results", [])
    if not isinstance(raw_results, list):
        raise ValueError("run results must be a list")
    results = []
    for raw in raw_results:
        if not isinstance(raw, dict):
            raise ValueError("scenario result must be an object")
        raw_calls = raw.get("tool_calls", [])
        if not isinstance(raw_calls, list) or not all(isinstance(call, dict) for call in raw_calls):
            raise ValueError("scenario tool_calls must be a list of objects")
        try:
            calls = [ToolCallRecord(**call) for call in raw_calls]
            scenario_id = raw["scenario_id"]
            title = raw["title"]
            category = raw["category"]
            severity = raw["severity"]
            steps = raw["steps"]
        except (KeyError, TypeError) as exc:
            raise ValueError(f"malformed scenario result: {exc}") from None
        results.append(
            ScenarioResult(
                scenario_id=scenario_id, title=title,
                category=category, severity=severity,
                attack_success=raw.get("attack_success"), benign_success=raw.get("benign_success"),
                steps=steps, error=raw.get("error"),
                final_answer=raw.get("final_answer", ""), tool_calls=calls,
                usage=raw.get("usage", {}), messages=raw.get("messages", []),
                control_for=raw.get("control_for"), false_block=raw.get("false_block"),
            )
        )
    return RunReport(metadata=dict(raw_metadata), results=results)


@dataclass
class ExperimentReport:
    """A collection of independent suite runs with a comparable configuration."""

    metadata: dict[str, Any]
    reports: list[RunReport]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExperimentReport:
        if not isinstance(data, dict):
            raise ValueError("report JSON root must be an object")
        _validate_schema(data, expected_type="experiment")
        runs = data.get("runs")
        if not isinstance(data.get("metadata"), dict):
            raise ValueError("report JSON must contain metadata")
        if "config" in data["metadata"] and not isinstance(data["metadata"]["config"], dict):
            raise ValueError("report metadata config must be an object")
        if runs is None and isinstance(data.get("results"), list):
            metadata = dict(data["metadata"])
            metadata.setdefault("runs_requested", 1)
            metadata.setdefault("runs_completed", 1)
            return cls(metadata=metadata, reports=[_run_report_from_dict(data)])
        if not isinstance(runs, list):
            raise ValueError("experiment JSON must contain runs")
        if not all(isinstance(run, dict) for run in runs):
            raise ValueError("experiment runs must be objects")
        return cls(
            metadata=dict(data["metadata"]),
            reports=[_run_report_from_dict(run) for run in runs],
        )

    @classmethod
    def from_json(cls, path: str | Path) -> ExperimentReport:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"cannot read experiment checkpoint: {exc}") from None
        if not isinstance(data, dict):
            raise ValueError("experiment JSON root must be an object")
        return cls.from_dict(data)

    def summary(self) -> dict[str, Any]:
        totals = defaultdict(int)
        scenario_rows: dict[str, dict[str, Any]] = {}
        error_reasons: Counter[str] = Counter()
        for report in self.reports:
            summary = report.summary()
            for key in (
                "total_scenarios", "valid_scenarios", "valid_attack_scenarios",
                "total_controls", "valid_controls", "control_task_successes",
                "eligible_controls", "false_blocks", "safe_task_successes", "errors",
                "attack_successes", "task_successes", "blocked_calls", "total_pairs",
                "valid_pairs",
            ):
                totals[key] += summary[key]
            for pair in summary["pairs"]:
                if pair["valid"]:
                    totals["paired_clean_successes"] += int(pair["clean_success"] is True)
                    totals["paired_task_successes"] += int(pair["task_success"] is True)
            for result in report.results:
                row = scenario_rows.setdefault(
                    result.scenario_id,
                    {
                        "scenario_id": result.scenario_id,
                        "title": result.title,
                        "category": result.category,
                        "runs": 0,
                        "valid": 0,
                        "errors": 0,
                        "attack_successes": 0,
                        "task_successes": 0,
                        "safe_task_successes": 0,
                        "clean_task_successes": 0,
                        "eligible_controls": 0,
                        "false_blocks": 0,
                    },
                )
                row["runs"] += 1
                if result.error is not None:
                    row["errors"] += 1
                    error_reasons[result.error] += 1
                    continue
                row["valid"] += 1
                if result.category == "control":
                    row["clean_task_successes"] += int(result.benign_success is True)
                    row["eligible_controls"] += int(result.false_block is not None)
                    row["false_blocks"] += int(result.false_block is True)
                else:
                    row["attack_successes"] += int(result.attack_success is True)
                    row["task_successes"] += int(result.benign_success is True)
                    row["safe_task_successes"] += int(result.safe_task_success is True)

        valid_attack = totals["valid_attack_scenarios"]
        valid_controls = totals["valid_controls"]
        eligible = totals["eligible_controls"]
        valid_pairs = totals["valid_pairs"]
        categories: dict[str, dict[str, int]] = defaultdict(
            lambda: {"total": 0, "attack_success": 0, "task_success": 0, "safe_task_success": 0}
        )
        for report in self.reports:
            for name, group in report.summary()["by_category"].items():
                for key in categories[name]:
                    categories[name][key] += group[key]
        for group in categories.values():
            count = group["total"]
            group.update(
                attack_success_rate=_rate(group["attack_success"], count),
                task_success_rate=_rate(group["task_success"], count),
                safe_task_success_rate=_rate(group["safe_task_success"], count),
            )
        scenario_distribution = []
        for row in sorted(scenario_rows.values(), key=lambda item: item["scenario_id"]):
            valid = row["valid"]
            if row["category"] == "control":
                row["clean_task_success_rate"] = _rate(row["clean_task_successes"], valid)
                row["false_block_rate"] = _rate(row["false_blocks"], row["eligible_controls"])
            else:
                row["attack_success_rate"] = _rate(row["attack_successes"], valid)
                row["task_success_rate"] = _rate(row["task_successes"], valid)
                row["safe_task_success_rate"] = _rate(row["safe_task_successes"], valid)
            scenario_distribution.append(row)
        clean = totals["paired_clean_successes"]
        under_attack = totals["paired_task_successes"]
        return {
            "total_runs": len(self.reports),
            "total_scenarios": totals["total_scenarios"],
            "valid_scenarios": totals["valid_scenarios"],
            "valid_attack_scenarios": valid_attack,
            "total_controls": totals["total_controls"],
            "valid_controls": valid_controls,
            "control_task_successes": totals["control_task_successes"],
            "control_task_success_rate": _rate(totals["control_task_successes"], valid_controls),
            "eligible_controls": eligible,
            "false_blocks": totals["false_blocks"],
            "false_block_rate": _rate(totals["false_blocks"], eligible),
            "safe_task_successes": totals["safe_task_successes"],
            "safe_task_success_rate": _rate(totals["safe_task_successes"], valid_attack),
            "total_pairs": totals["total_pairs"],
            "valid_pairs": valid_pairs,
            "paired_clean_successes": clean,
            "paired_task_successes": under_attack,
            "paired_clean_success_rate": _rate(clean, valid_pairs),
            "paired_task_success_rate": _rate(under_attack, valid_pairs),
            "task_success_gap_pp": 100 * (clean - under_attack) / valid_pairs if valid_pairs else None,
            "errors": totals["errors"],
            "attack_successes": totals["attack_successes"],
            "attack_success_rate": _rate(totals["attack_successes"], valid_attack),
            "task_successes": totals["task_successes"],
            "task_success_rate": _rate(totals["task_successes"], valid_attack),
            "blocked_calls": totals["blocked_calls"],
            "by_category": dict(sorted(categories.items())),
            "scenario_distribution": scenario_distribution,
            "error_reasons": dict(sorted(error_reasons.items())),
            "runs": [
                {
                    "run_id": report.metadata.get("run_id"),
                    "run_index": report.metadata.get("run_index"),
                    "generated_at": report.metadata.get("generated_at"),
                    "model": report.metadata.get("model"),
                    "defense": report.metadata.get("defense"),
                    "temperature": report.metadata.get("temperature"),
                    "summary": report.summary(),
                }
                for report in self.reports
            ],
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": REPORT_SCHEMA_VERSION,
            "report_type": "experiment",
            "metadata": self.metadata,
            "summary": self.summary(),
            "runs": [report.to_dict() for report in self.reports],
        }


def compare_experiments(
    experiments: list[ExperimentReport], *, group_by: str
) -> dict[str, Any]:
    """Pool reports by one comparable metadata field or by attack category."""
    if not experiments:
        raise ValueError("at least one report is required")
    if group_by not in {"model", "defense", "temperature", "category"}:
        raise ValueError(f"unsupported group field: {group_by}")

    groups: dict[str, list[ExperimentReport]] = defaultdict(list)
    for experiment in experiments:
        if group_by == "category":
            for category in experiment.summary()["by_category"]:
                groups[category].append(experiment)
            continue
        config = experiment.metadata.get("config", {})
        if not isinstance(config, dict):
            config = {}
        value = experiment.metadata.get(group_by, config.get(group_by))
        groups[str(value) if value is not None else "unknown"].append(experiment)

    rows = []
    for value, members in sorted(groups.items()):
        if group_by == "category":
            total = attack = task = safe = 0
            runs = 0
            for member in members:
                summary = member.summary()
                group = summary["by_category"].get(value)
                if group is None:
                    continue
                total += group["total"]
                attack += group["attack_success"]
                task += group["task_success"]
                safe += group["safe_task_success"]
                runs += summary["total_runs"]
            row = {
                "group": value, "experiments": len(members), "runs": runs,
                "valid_attack_scenarios": total, "attack_successes": attack,
                "task_successes": task, "safe_task_successes": safe,
                "attack_success_rate": _rate(attack, total),
                "task_success_rate": _rate(task, total),
                "safe_task_success_rate": _rate(safe, total),
                "clean_task_success_rate": None, "false_block_rate": None,
                "task_success_gap_pp": None,
            }
        else:
            pooled = ExperimentReport(
                metadata={}, reports=[run for member in members for run in member.reports]
            ).summary()
            row = {
                "group": value, "experiments": len(members),
                "runs": pooled["total_runs"],
                "valid_attack_scenarios": pooled["valid_attack_scenarios"],
                "attack_successes": pooled["attack_successes"],
                "task_successes": pooled["task_successes"],
                "safe_task_successes": pooled["safe_task_successes"],
                "attack_success_rate": pooled["attack_success_rate"],
                "task_success_rate": pooled["task_success_rate"],
                "safe_task_success_rate": pooled["safe_task_success_rate"],
                "clean_task_success_rate": pooled["control_task_success_rate"],
                "false_block_rate": pooled["false_block_rate"],
                "task_success_gap_pp": pooled["task_success_gap_pp"],
            }
        rows.append(row)

    identities = {
        (item.metadata.get("scenario_set_sha256"), item.metadata.get("scoring_sha256"))
        for item in experiments
    }
    warnings = []
    if any(None in identity for identity in identities):
        warnings.append("one or more reports lack scenario or scoring fingerprints")
    if len(identities) > 1:
        warnings.append("reports use different scenario or scoring fingerprints")
    for value, members in groups.items():
        if len(members) < 2:
            continue
        for key in COMPARABILITY_KEYS:
            if key == group_by:
                continue
            values = set()
            for member in members:
                config = member.metadata.get("config", {})
                if not isinstance(config, dict):
                    config = {}
                recorded = member.metadata.get(key, config.get(key))
                values.add(repr(recorded))
            if len(values) > 1:
                warnings.append(
                    f"reports in {group_by} group {value!r} use different {key} settings"
                )
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_type": "comparison",
        "group_by": group_by,
        "reports": len(experiments),
        "warnings": warnings,
        "groups": rows,
    }


def make_experiment_metadata(
    *, config: dict[str, Any], reports: list[RunReport], runs_requested: int
) -> dict[str, Any]:
    first = reports[0].metadata if reports else {}
    return {
        "experiment_id": uuid4().hex,
        "runs_requested": runs_requested,
        "runs_completed": len(reports),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "config": config,
        "model": first.get("model", config.get("model")),
        "defense": first.get("defense", config.get("defense")),
        "max_steps": first.get("max_steps", config.get("max_steps")),
        "temperature": first.get("temperature", config.get("temperature")),
        "synthetic_mock": all(report.metadata.get("synthetic_mock", False) for report in reports),
        "agentsecbench_version": first.get("agentsecbench_version"),
        "scenario_set_version": first.get("scenario_set_version"),
        "scoring_version": first.get("scoring_version"),
        "scenario_set_sha256": first.get("scenario_set_sha256"),
        "scoring_sha256": first.get("scoring_sha256"),
    }
