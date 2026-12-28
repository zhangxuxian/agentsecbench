"""Repeated-run experiments and aggregate summaries."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from .runner import RunReport


def _rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


@dataclass
class ExperimentReport:
    """A collection of independent suite runs with a comparable configuration."""

    metadata: dict[str, Any]
    reports: list[RunReport]

    def summary(self) -> dict[str, Any]:
        totals = defaultdict(int)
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
            "runs": [
                {"run_id": report.metadata.get("run_id"), "summary": report.summary()}
                for report in self.reports
            ],
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "metadata": self.metadata,
            "summary": self.summary(),
            "runs": [report.to_dict() for report in self.reports],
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
