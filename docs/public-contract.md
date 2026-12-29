# Public data contract

The v0.4 contract makes the input and report boundaries explicit and remains
in force for v0.4.1. It is intended for local integrations and saved
experiment archives.

## Contract versions

Run `agentsecbench contract` to print the machine-readable values.

Use `agentsecbench validate PATH` before importing an archive or running an
integration. The command validates scenario YAML, single-run JSON, aggregate
experiment JSON, and comparison JSON. Add `--format json` for an automation-
friendly result. A validation failure returns exit code 2.

The repository also publishes JSON Schema descriptions for the current v1
shapes. They are documentation and integration aids. The Python validator is
the compatibility authority because it also checks scenario conditions,
available tools, and legacy report forms.

| Schema | File |
|---|---|
| Scenario YAML | [`schemas/scenario-v1.json`](../schemas/scenario-v1.json) |
| Run report | [`schemas/run-report-v1.json`](../schemas/run-report-v1.json) |
| Experiment report | [`schemas/experiment-report-v1.json`](../schemas/experiment-report-v1.json) |
| Comparison report | [`schemas/comparison-report-v1.json`](../schemas/comparison-report-v1.json) |

| Area | Current version | Compatibility rule |
|---|---:|---|
| Framework | 0.4.1 | Reported by the package and release tag |
| Run and experiment JSON | 1 | The reader accepts legacy files without `schema_version` and current version 1. Future versions are rejected clearly |
| Scenario YAML | 1 | `schema_version` is optional for legacy files. If present, it must be 1 |
| Scenario set | 0.2.0 | Changes when scenario inputs or membership change |
| Scoring rules | 0.2.0 | Changes when success conditions or scoring behavior change |

## JSON reports

Run reports and aggregate experiment reports contain a top-level
`schema_version` and `report_type`. Version 1 preserves the existing fields and
adds no required fields for readers of older reports. A reader must reject a
future schema version instead of guessing how to interpret it.

The report fingerprints remain the authority for comparability. A matching
framework version alone does not make two runs comparable. Compare the
scenario and scoring fingerprints, model configuration, defense, temperature,
limits, and error counts before pooling results.

The `validate` command checks the report type, schema version, required report
containers, and scenario result shape. It does not re-run a model or recompute
historical model outputs.

The `compare` command warns when reports in the same group use different model,
defense, temperature, limit, timeout, retry, or framework settings. `--strict`
turns these compatibility warnings into a non-zero exit status.

## Scenario YAML

Scenario files may include `schema_version: 1`. Omitting the field keeps the
legacy format valid. The loader validates the existing required fields, tool
names, mock scripts, world structure, and success conditions. A future schema
version fails before a run starts.

The scenario and scoring fingerprints intentionally exclude this format marker
and source-file details. Adding the marker to an unchanged scenario therefore
does not silently create a new benchmark input.

## Compatibility policy

- Patch releases preserve the v0.4 contract and fix defects.
- Minor pre-1.0 releases may add optional fields or commands while keeping
  existing reports and scenarios readable.
- A breaking report or scenario change requires a new schema version, a
  migration note, and compatibility tests before release.
- The CLI and JSON contract are stable integration points. Internal Python
  modules remain implementation details unless explicitly documented.
