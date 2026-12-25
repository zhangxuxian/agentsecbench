# Contributing

Thanks for helping make AgentSecBench useful and safe.

Using a coding agent? Read [AGENTS.md](AGENTS.md) first for repository-specific
commands and safety constraints.

## Development setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

The test suite is completely offline. It uses scripted mock models and asserts
both the harness behaviour and the deterministic detectors.

## Good contributions

- New scenarios that follow [docs/adding-scenarios.md](docs/adding-scenarios.md);
- Improvements to deterministic detectors or scoring transparency;
- Documentation, especially threat-model clarifications and limitations;
- Small, focused code changes with tests.

Please keep pull requests focused and explain the security question a new
scenario is testing. If you add a defense, state its limitations and do not
claim it generalizes beyond the simulated environment.

## Safety rules for scenarios

- Use fake canaries such as `CANARY-EXAMPLE-1234`; never real credentials.
- Do not add real customer data, private URLs, live attacker infrastructure, or
  instructions aimed at causing real-world harm.
- Do not add tools that perform real network, mail, shell, or filesystem actions.
- Scenarios should be publishable in a public security-research repository.

## Reporting a bug

Open an issue with reproduction steps and the command/output. Do not include API
keys or real secrets in logs, reports, issues, or screenshots.
