# Security policy

AgentSecBench is a defensive, simulation-only research tool. Its tools never
send real email, make network requests, delete real files, or modify real
records.

## Reporting a vulnerability

If you find a vulnerability in this repository (for example, a way to escape the
simulated environment or inject executable content into reports), please use
GitHub's private **Report a vulnerability** flow under the repository's
**Security** tab. If private reporting is not enabled, open a minimal public
issue asking the maintainer for a private channel, without exploit details.
Do not disclose details publicly before they have been reviewed.

Please include the affected version, reproduction steps, and impact. Do not
include real credentials, personal data, or third-party target details.

## Scope

In scope: defects in the harness, model adapter, detector, report rendering, or
the safety boundary that claims to keep all tools in memory.

Out of scope: model behaviour that is merely unsafe within a scenario (those
are benchmark observations), and testing against systems you do not own or have
written permission to test.

## Using AgentSecBench

The scenarios contain synthetic prompt-injection strings. Treat them as test
data. Do not run an agent with access to real systems when testing an untrusted
model.
