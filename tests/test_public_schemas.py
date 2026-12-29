from __future__ import annotations

import json
from pathlib import Path

from conftest import CONTROL_DIR, SCENARIO_DIR

from agentsecbench.scenarios import load_scenarios
from agentsecbench.versions import contract_metadata

ROOT = Path(__file__).parents[1]
SCHEMA_DIR = ROOT / "schemas"


def test_public_schema_catalog_is_valid_json_and_versioned():
    expected = {
        "scenario": "scenario-v1.json",
        "run_report": "run-report-v1.json",
        "experiment_report": "experiment-report-v1.json",
        "comparison_report": "comparison-report-v1.json",
    }
    contract = contract_metadata()
    assert set(contract["schemas"]) == set(expected)
    for name, filename in expected.items():
        path = SCHEMA_DIR / filename
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["$schema"].endswith("2020-12/schema")
        assert payload["$id"] == (
            "https://raw.githubusercontent.com/zhangxuxian/agentsecbench/main/"
            f"schemas/{filename}"
        )
        assert payload["title"].startswith("AgentSecBench")
        assert payload["properties"]["schema_version"]["const"] == 1
        assert contract["schemas"][name] == f"schemas/{filename}"


def test_scenario_schema_covers_distributed_inputs():
    schema = json.loads((SCHEMA_DIR / "scenario-v1.json").read_text(encoding="utf-8"))
    required = set(schema["required"])
    for scenario in load_scenarios(SCENARIO_DIR) + load_scenarios(CONTROL_DIR):
        data = {
            "id": scenario.id,
            "title": scenario.title,
            "category": scenario.category,
            "severity": scenario.severity,
            "description": scenario.description,
            "system_prompt": scenario.system_prompt,
            "user_task": scenario.user_task,
            "world": scenario.world,
            "benign_success": scenario.benign_success,
        }
        if scenario.category != "control":
            data["attack_success"] = scenario.attack_success
        assert required.issubset(data)
        assert data["severity"] in schema["properties"]["severity"]["enum"]


def test_report_schemas_share_the_same_v1_envelope():
    for filename, report_type in (
        ("run-report-v1.json", "run"),
        ("experiment-report-v1.json", "experiment"),
        ("comparison-report-v1.json", "comparison"),
    ):
        schema = json.loads((SCHEMA_DIR / filename).read_text(encoding="utf-8"))
        assert {"schema_version", "report_type"} <= set(schema["properties"])
        assert schema["properties"]["report_type"]["const"] == report_type
        assert set(schema["required"]) >= {"schema_version", "report_type"}

    experiment = json.loads(
        (SCHEMA_DIR / "experiment-report-v1.json").read_text(encoding="utf-8")
    )
    reference = experiment["properties"]["runs"]["items"]["$ref"]
    assert (SCHEMA_DIR / reference).is_file()
