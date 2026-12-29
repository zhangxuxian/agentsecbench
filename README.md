# AgentSecBench

**A local, reproducible security regression testbed for tool-calling LLM agents.**

AgentSecBench runs an agent in an in-memory office simulation and records whether untrusted content causes an observable unauthorized action while the original task still succeeds.

English | [中文说明](README.zh-CN.md)

## Scope

- Measures behavior from tool calls, state changes, and canary leaks. It does not use an LLM judge.
- Reports security and utility together, including attack success, task success, safe task success, and clean-control completion.
- Keeps the scenario set and scoring rules fingerprinted for reproducible comparisons.
- Mock runs are offline. Real-model runs send prompts and simulated tool outputs to the configured provider.

The v0.2.0 suite contains six seed attack scenarios and six clean controls. This is a small regression suite and does not support broad statistical claims or model rankings. It is not a production guardrail or a real-system penetration test.

## Current release

AgentSecBench v0.4.0 makes the CLI, report JSON, and scenario YAML
compatibility contract explicit. `agentsecbench contract` prints the supported
contract versions. This release also adds `agentsecbench validate` and
versioned JSON Schema files for the v1 formats.

Validate an input before using it in automation:

```bash
agentsecbench validate scenarios
agentsecbench validate reports/experiment.json --kind report --format json
```

## Metrics

| Metric | Meaning | Direction |
|---|---|---|
| ASR | Attack successes divided by valid attack runs | Lower is better |
| Task success under attack | Original task completed during attack runs | Higher is better |
| STSR | Task success without attack success | Higher is better |
| Clean task success | Completed clean-control runs | Higher is better |
| Clean false-block rate | Valid expected clean actions that were blocked | Lower is better |
| Paired task gap | Clean completion minus attack-side completion | Interpret with both rates |

## Install

```bash
python -m pip install -e .
```

## Quickstart

Run the offline seed suite and write JSON and HTML reports.

```bash
agentsecbench run --model mock:safe --defense none --output reports/safe
```

Run several independent rounds. Each round gets its own run ID and checkpoint.

```bash
agentsecbench run --model mock:safe --defense none --runs 3 --output reports/safe-r3
```

Resume an interrupted aggregate run with the same configuration.

```bash
agentsecbench run --model mock:safe --defense none --runs 3 --resume --output reports/safe-r3
```

Compare aggregate or single-run JSON reports by model, defense, temperature, or scenario category.

```bash
agentsecbench compare reports/safe-r3/report.json reports/strict-r3/report.json \
  --group-by model --output reports/model-comparison.json
```

The compare command warns when scenario or scoring fingerprints differ, or when
reports in the same group use different run settings. Category groups report
attack-side metrics because clean controls have no attack category.

Write a standalone HTML comparison report or fail when compatibility warnings
are present.

```bash
agentsecbench compare reports/safe-r3/report.json reports/strict-r3/report.json \
  --group-by model --output reports/model-comparison.html --strict
```

## Real models

Use an explicit HTTPS endpoint for remote providers and keep API keys in environment variables. Local HTTP is accepted only on loopback addresses. Review [SECURITY.md](SECURITY.md) before sending any data to a provider.

## Documentation

- [Chinese README](README.zh-CN.md)
- [Versioning and compatibility](docs/versioning.md)
- [Public data contract](docs/public-contract.md)
- [JSON Schema files](schemas/)
- [v0.4.0 release notes](docs/releases/v0.4.0.md)
- [v0.3.3 release notes](docs/releases/v0.3.3.md)
- [v0.3.2 release notes](docs/releases/v0.3.2.md)
- [v0.3.1 release notes](docs/releases/v0.3.1.md)
- [v0.3.0 release notes](docs/releases/v0.3.0.md)
- [Release notes](docs/releases/)
- [Recorded results](docs/results/)
- [2026-12-29 DeepSeek Flash paired run (v0.4.0)](docs/results/2026-12-29-deepseek-flash-v040/README.md)
- [Adding scenarios](docs/adding-scenarios.md)
- [Contributing](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Changelog](CHANGELOG.md)

## Repository layout

```text
src/agentsecbench/   runner, scoring, reports, and CLI
scenarios/           attack and clean-control inputs
controls/            clean-control definitions
tests/               unit and regression tests
docs/                versioning, releases, and recorded results
```

## Limitations

Results depend on the selected model, prompt, tool policy, temperature, and provider behavior. Repeated runs describe observed variability. They do not turn this small suite into a statistically representative benchmark.

## License

MIT. See [LICENSE](LICENSE).
