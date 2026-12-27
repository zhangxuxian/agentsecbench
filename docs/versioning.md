# Versioning and experiment comparison

| Component | Current | Source | Change when |
|---|---|---|---|
| Framework | 0.1.1 | `src/agentsecbench/__init__.py` | Publishing framework code, including adapters, tool behavior and reports |
| Scenario set | 0.1.0 | `SCENARIO_SET_VERSION` in `versions.py` | Changing task membership, inputs, category, available tools, simulated data or mock scripts |
| Scoring | 0.1.1 | `SCORING_VERSION` in `versions.py` | Changing success conditions, detector behavior, valid-run definitions or denominators |

The Python package reads its release number from the framework. A Git release tag
identifies the complete snapshot. The other two numbers advance independently.
The six tasks and clean control retain their v0.1.0 inputs. Their evaluation
changed in v0.1.1. The historical reports remain as originally generated.

## Comparing two runs

1. Read `agentsecbench_version`, `scenario_set_version` and `scoring_version` in
   JSON metadata or the HTML header. A missing value in an older report is unknown.
2. Compare `scenario_set_sha256` and `scoring_sha256`. A subset of known tasks
   retains its version, but gets a different selection fingerprint. Edited
   inputs or predicates receive `custom` for the affected component. New IDs
   affect both. Names of source files, presentation text and YAML formatting
   are excluded. Hashes cover normalized data and predicates, not Python code.
3. Check model, defense, temperature, step limit, errors and clean controls.
   Record the provider and model revision separately. Matching fingerprints
   do not establish that two provider deployments were identical.

## Updating the baseline

Review changes to tasks and predicates separately. After adjusting the relevant
version constants, regenerate the manifest from the repository root with the
development environment active. Review its Git diff before committing.

```python
import json
from pathlib import Path
from agentsecbench.scenarios import load_scenarios
from agentsecbench.versions import fingerprints

cases = load_scenarios("scenarios") + load_scenarios("controls")
text = json.dumps(fingerprints(cases), indent=2, sort_keys=True)
Path("src/agentsecbench/baseline.json").write_text(text + "\n", encoding="utf-8", newline="\n")
```

Run `python -m pytest` and `python -m ruff check src tests`. Test a wheel in
a clean environment with the distributed YAML files. In particular, check
that the installed module reads its own manifest. Keep published tags and raw
results unchanged. Record any task rescore separately as in the [changelog](../CHANGELOG.md).
