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

## Verify summary calculations

The full test suite includes the [scoring matrix](tests/test_scoring_matrix.py).
To see its counts in isolation, run `python -m pytest -s tests/test_scoring_matrix.py`.
CI runs it as a separate required step on each platform and Python version.

The test constructs two pairs and varies five task states, six control states
and whether models are mixed. The product 5 × 5 × 6 × 6 × 2 gives 1,800
distinct inputs. Each task can error or have any combination of completion
and attack flags. Each control can error, complete with or without annotation,
or fail with a matching block, without a matching block, or without annotation.

The reference calculates 15 fields directly from these states, including
the mean of individual pair differences in percentage points. It does not
call production scoring helpers to compute expectations. Pair order is
shuffled deliberately. The test compares 27,000 values and checks for missing
fields, incorrect types and empty denominators. These synthetic combinations
check arithmetic. Use detector tests to verify labels for individual answers.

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
