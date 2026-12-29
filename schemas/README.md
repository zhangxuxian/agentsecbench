# AgentSecBench JSON Schemas

These files describe the v0.4.0 public document shapes at schema version 1.

- `scenario-v1.json` describes scenario YAML after conversion to JSON.
- `run-report-v1.json` describes one run and its scenario results.
- `experiment-report-v1.json` describes an aggregate report and embedded runs.
- `comparison-report-v1.json` describes output from `agentsecbench compare`.

The schemas provide structural guidance for editors and integrations. Use
`agentsecbench validate` for the authoritative semantic checks, including
success-condition shapes, available tool names, legacy compatibility, and
future-version rejection.
