"""Validation helpers for the public CLI and report contract."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .experiment import ExperimentReport
from .scenarios import load_scenarios

_REPORT_GROUP_FIELDS = {"model", "defense", "temperature", "category"}


def _validate_comparison(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("comparison report root must be an object")
    schema_version = data.get("schema_version", 0)
    if (
        isinstance(schema_version, bool)
        or not isinstance(schema_version, int)
        or schema_version < 0
    ):
        raise ValueError("comparison schema_version must be a non-negative integer")
    if schema_version > 1:
        raise ValueError(
            f"comparison schema version {schema_version} is newer than supported version 1"
        )
    if data.get("report_type") not in (None, "comparison"):
        raise ValueError(f"expected comparison report, got {data.get('report_type')!r}")
    group_by = data.get("group_by")
    if group_by not in _REPORT_GROUP_FIELDS:
        raise ValueError("comparison report group_by must be model, defense, temperature or category")
    reports = data.get("reports")
    if not isinstance(reports, int) or isinstance(reports, bool) or reports < 1:
        raise ValueError("comparison report reports must be a positive integer")
    warnings = data.get("warnings", [])
    if not isinstance(warnings, list) or not all(isinstance(item, str) for item in warnings):
        raise ValueError("comparison report warnings must be a list of strings")
    groups = data.get("groups")
    if not isinstance(groups, list) or not all(isinstance(item, dict) for item in groups):
        raise ValueError("comparison report groups must be a list of objects")
    return {
        "report_type": "comparison",
        "schema_version": schema_version,
        "groups": len(groups),
        "reports": reports,
    }


def validate_report(path: str | Path) -> dict[str, Any]:
    """Validate a run, experiment, or comparison JSON report."""
    report_path = Path(path)
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read report {report_path}: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError("report JSON root must be an object")
    if data.get("report_type") == "comparison":
        result = _validate_comparison(data)
    else:
        experiment = ExperimentReport.from_dict(data)
        result = {
            "report_type": "experiment" if "runs" in data else "run",
            "schema_version": data.get("schema_version", 0),
            "runs": len(experiment.reports),
        }
    return {"path": str(report_path), "kind": "report", **result}


def validate_path(path: str | Path, *, kind: str = "auto") -> dict[str, Any]:
    """Validate one scenario path or report path and return a stable summary."""
    target = Path(path)
    if kind not in {"auto", "scenario", "report"}:
        raise ValueError(f"unsupported validation kind: {kind}")
    resolved_kind = kind
    if resolved_kind == "auto":
        resolved_kind = (
            "scenario"
            if target.is_dir() or target.suffix.lower() in {".yaml", ".yml"}
            else "report"
        )
    if resolved_kind == "scenario":
        scenarios = load_scenarios(target)
        return {
            "path": str(target),
            "kind": "scenario",
            "scenario_count": len(scenarios),
            "scenario_ids": [scenario.id for scenario in scenarios],
        }
    return validate_report(target)
