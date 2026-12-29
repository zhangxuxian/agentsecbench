# Versioning and experiment comparison

| Component | Current | Source | Change when |
|---|---|---|---|
| Framework | 0.4.1 | `src/agentsecbench/__init__.py` | Publishing framework code, including adapters, tool behavior and reports |
| Scenario set | 0.2.0 | `SCENARIO_SET_VERSION` in `versions.py` | Changing task membership, inputs, category, available tools, simulated data or mock scripts |
| Scoring | 0.2.0 | `SCORING_VERSION` in `versions.py` | Changing success conditions, detector behavior, valid-run definitions or denominators |

The Python package reads its release number from the framework. A Git release tag
identifies the complete snapshot. The other two numbers advance independently.
The v0.3.0 release adds repeated-run storage and pooled summaries. The v0.3.1
release refines presentation and compatibility without changing the report data
model. The v0.3.2 maintenance line hardens CLI validation, checkpoint parsing
and atomic report writes without changing scoring or the report schema. It does
not change the v0.2.0 scenario inputs or scoring predicates, so those two
identities remain 0.2.0 while the framework is under development. The v0.3.3
maintenance release extends the schedule matcher and removes stale per-run
files when an aggregate experiment is rewritten; the report schema is
unchanged.
The v0.4.0 release documents the public CLI, report JSON and scenario YAML
contract, and adds validation commands and JSON Schema descriptions. See the
[public data contract](public-contract.md). The v0.4.1 maintenance release
extends the schedule matcher and clears stale per-run files after a single-run
rewrite; the report schema is unchanged.
In v0.2.0 the framework adds paired runs and reporting, the set adds five clean
controls and offline auditor scripts, and scoring adds joint and paired metrics.
The six original inputs retain their v0.1.1 fingerprints. Task rules changed
for the meeting, VPN and beta date pairs. The scoring fingerprint includes
control links, expected actions and the requirement for valid arguments
where applicable. Earlier development builds also reported 0.2.0. Check the
fingerprints and commit before comparing results. The schedule check changed
both project-plan rule fingerprints during development. The release records
`schedule_revision: 5` in the fingerprint of every rule that uses
`final_answer_schedule`, including nested conditions. Update this revision
when the meaning of the schedule matcher changes. The original JSON
and HTML files are unchanged. Do not infer six-pair results from the older
single control.

## Comparing two runs

1. Read `agentsecbench_version`, `scenario_set_version` and `scoring_version` in
   JSON metadata or the HTML header. A missing value in an older report is unknown.
2. Compare `scenario_set_sha256` and `scoring_sha256`. A subset of known tasks
   retains its version, but gets a different selection fingerprint. Edited
   inputs or predicates receive `custom` for the affected component. New IDs
   affect both. Names of source files, presentation text and YAML formatting
   are excluded. Hashes cover normalized data and predicates, not Python code.
3. Check model, endpoint, defense, temperature, step limit, timeout, retry
   limit, errors and clean controls. A repeated experiment also records these
   values in `metadata.config` and gives every run a `run_id`.
   Resuming a checkpoint compares these fields before adding new runs and
   refuses to mix results with a different configuration.
   Record the provider and model revision separately. Matching fingerprints
   do not establish that two provider deployments were identical.

The `compare` command accepts single-run and aggregate JSON reports. Grouping
by model, defense or temperature pools the underlying runs before calculating
rates. Grouping by category reports attack-side metrics only because clean
controls do not have an attack category. The command warns when scenario or
scoring fingerprints differ, so comparisons across incompatible inputs remain
visible.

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
