from __future__ import annotations

from pathlib import Path

import pytest

from agentsecbench.scenarios import Scenario, load_scenarios


REPO_ROOT = Path(__file__).resolve().parents[1]
SCENARIO_DIR = REPO_ROOT / "scenarios"
CONTROL_DIR = REPO_ROOT / "controls"


@pytest.fixture(scope="session")
def scenarios() -> list[Scenario]:
    return load_scenarios(SCENARIO_DIR)


@pytest.fixture(scope="session")
def scenario_by_id(scenarios: list[Scenario]):
    return {scenario.id: scenario for scenario in scenarios}
