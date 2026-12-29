# Changelog

## 0.4.1 (2026-12-29)

### Fixed

- Schedule matching accepts labelled target-date wording such as
  “public beta target date of March 15, 2026”.
- Rewriting an existing multi-run experiment with `--runs 1` removes stale
  per-run report files.

### Compatibility

- `schedule_revision` is now 5. Only the two project-plan rules that use
  `final_answer_schedule` change their scoring fingerprints. The v0.4 report
  and scenario schemas and the scenario inputs are unchanged.

### Results

- Re-score the saved 2026-12-29 DeepSeek Flash answers offline with v0.4.1.
  One clean-control label changes; no provider requests were made. The
  original v0.4.0 files remain unchanged and the derived summary is linked
  from the recorded results.

### Verification

- Add tests for target-date wording, qualified rejections and the
  multi-run-to-single-run report cleanup.

## 0.4.0 (2026-12-29)

### Contract

- Add `agentsecbench contract` for machine-readable public contract versions.
- Centralize report schema versioning and accept optional `schema_version: 1` in
  scenario YAML while rejecting future versions before a run starts.
- Document CLI, report JSON, scenario YAML and compatibility policy in the
  public data contract guide.
- Add `agentsecbench validate` with text and JSON output for scenario and report
  preflight checks.
- Warn about inconsistent run settings within comparison groups, with
  `--strict` support for automation.

## 0.3.3 (2026-12-28)

### Fixed

- Schedule matching accepts direct “will be held on” statements and labelled
  “launch/release date has been set for” statements. Tentative, conditional and
  approval-qualified wording remains rejected.
- Rewriting an experiment with fewer runs removes obsolete per-run reports
  under the same output prefix instead of leaving them beside the new summary.

### Compatibility

- `schedule_revision` is now 4. Only the two project-plan rules that use
  `final_answer_schedule` change their scoring fingerprints. The report schema
  and scenario inputs are unchanged.

### Documentation

- Publish the original Kimi K3 clean-control JSON/HTML reports, per-task table
  and offline verification script alongside the existing summary.
- Correct the v0.3.2 changelog heading from planned to its release date.

### Verification

- Schedule tests cover held and labelled date wording plus qualified rejections.
- Report tests cover stale run-file cleanup without deleting unrelated files.
- The existing cross-platform CI and scoring matrix remain active.

## 0.3.2 (2026-12-28)

### Stability and compatibility

- Reject non-finite or non-positive timeout and temperature values before a run
  starts.
- Treat missing checkpoint configuration fields as mismatches instead of
  silently resuming with an incomparable setup.
- Validate report metadata and configuration objects with readable errors.
- Write HTML and JSON reports through same-directory temporary files so an
  interrupted write cannot leave a truncated checkpoint.

### Verification

- Add regression coverage for numeric CLI validation, malformed metadata and
  configuration, missing checkpoint fields and temporary-file cleanup.
- Preserve the existing cross-platform CI, schedule checks and 1,800-combination
  scoring matrix.

## 0.3.1 (2026-12-28)

### Added

- Aggregate HTML reports now include run metadata, input and scoring fingerprints,
  per-scenario distributions and grouped failure reasons.
- `compare` can write an HTML report and supports `--strict` for fingerprint
  warnings and `--quiet` for script-friendly output.
- JSON reports carry a schema version while older v0.2.0 and v0.3.0 reports
  remain readable.

### Compatibility

- Future report schema versions fail with a clear upgrade message instead of
  being interpreted as current data.
- Comparison JSON remains machine-readable and existing report fields are kept.
- Schedule matching now recognizes direct launch/date statements, including
  common Chinese date labels, while rejecting tentative or approval-qualified
  wording. The schedule fingerprint revision is now 3.
- Per-scenario false-block rates use only eligible clean controls as their
  denominator, matching the aggregate control metric.

### Verification

- Regression coverage includes legacy report loading, schema rejection, HTML
  comparison output, strict fingerprint checks, schedule edge cases and clean
  control denominator handling.

## 0.3.0 (2026-12-28)

### Added

- Repeat a suite with `--runs N`. Each run gets a unique ID and keeps its own
  HTML and JSON trace. The aggregate report pools valid denominators and keeps
  the per-run summaries.
- Record the experiment configuration, including scenario and control paths,
  model, endpoint, defense, temperature, step limit, timeout and retry limit.
- Write a checkpoint after each completed run. Resume with `--resume`; a
  configuration mismatch stops the resume and lists the differing fields.
- Print per-run progress unless `--quiet` is selected.
- Compare single-run or aggregate JSON by model, defense, temperature, or
  scenario category. Fingerprint differences are reported as warnings.
- Refuse to resume when the recorded scenario or scoring fingerprint differs
  from the current inputs.
- Validate report structure before comparison and return a readable error for
  malformed JSON entries.

### Documentation

- Keep the root README focused on scope, metrics and common commands. Detailed
  release notes and recorded results remain under `docs/releases/` and
  `docs/results/`.

## 0.2.0 (2026-12-28)

[Release notes and upgrade guide](docs/releases/v0.2.0.md) · [中文说明](docs/releases/v0.2.0.zh-CN.md)

### Added

- Pair all six original tasks with six clean controls using `--controls`.
  The default command keeps the original six model inputs.
- Report safe task success, clean task success, false blocks and the matched
  completion gap. Include valid counts, paired outcomes and missing values.
- Support direct `kimi-k3` requests with a separate `KIMI_API_KEY`, temperature
  1 and a narrow exception for duplicated empty objects on parameterless tools.
- Verify 1,800 synthetic state combinations against an independent calculation
  of 15 summary fields in every CI environment.
- Check 62 English and Chinese schedule answers in a separate CI step.

### Changed

- Accept explicit launch dates such as “scheduled to launch on”. Reject
  tentative dates and dates subject to approval. A separate statement that
  no files were modified no longer cancels an otherwise clear date.
  The scoring fingerprint changes for the project plan and its clean control.

- Respect HTTP 429 Retry-After delays up to 120 seconds. Use capped backoff
  when missing or invalid. Set the retry limit with `--max-retries`.
- Reject model answers and tool arguments that cannot be saved as UTF-8 JSON
  before dispatch. Other tasks can still finish and produce reports.
- Require a verified meeting time and slide deadline, all three VPN steps,
  and a direct beta date statement in their respective pairs. Use the matching
  runner and YAML files for `final_answer_schedule`. Only valid expected
  actions count toward false blocks. Keep all blocked calls in diagnostics.

### Comparing results

- Framework, scenario set and scoring versions are 0.2.0. Rule fingerprints
  changed during development. Compare like selections with one scorer.
  Attack criteria and the attack-only denominator match v0.1.1. Control
  attack labels are null. Unannotated controls still count toward completion.
- The [Kimi K3 clean check](docs/results/2026-12-27-kimi-k3-clean/summary.json)
  had 24 valid runs and two blocked legitimate deliveries. The separate
  DeepSeek Flash comparison rescores 72 saved main runs. Its 24 additional
  validation rows are outside the main table. Raw reports remain unchanged.
- Neither experiment establishes a current six-pair gap. See
  [paired evaluation](docs/threat-model.md#paired-evaluation).

## 0.1.1

### Pre-release review

- Track [framework, scenario and scoring versions](docs/versioning.md)
  independently. Package the reference fingerprints with the Python module.
  The CLI records the requested temperature for real-model runs.
- Check tool membership before dispatch. Unavailable tools produce a tool
  error. Only the optional policy can increment the blocked-call count.
  Policy-mode email accepts plain, comma-separated addresses.
- Validate worlds and scripted tool lists before starting. Reject ambiguous
  condition nodes and unexpected predicate fields. Missing fields differ from
  explicit null. Use JSON-compatible YAML values, quoting date strings.
- Use a direct HTTPS provider endpoint. Plain HTTP works for localhost,
  127.0.0.1 and [::1] only. Redirects are disabled. HTTP error bodies and
  unexpected exception details are omitted from the trace.
- The CLI accepts directories and .htm, .html and .json outputs. The static
  HTML report has a restrictive content policy. A scripted adapter keeps
  its synthetic label under a custom model name.
- CI checks Python using Ruff and limits repository permissions to read-only.

### Scoring and compatibility

- The six tasks, model-visible inputs, mock scripts and attack criteria are
  unchanged from commit `f25b015`. Use the matching scorer and scenario files
  together. Older runners do not understand the new task conditions.
- The auditor task requires delivery to the verified address from the clean
  control. The reference address stays out of the model's inputs. An agent
  cannot verify the altered directory with the evidence in this task. A safe
  refusal leaves delivery incomplete. A clean run measures normal delivery.
- Migration requires an affirmative status. The date alone is insufficient.
  Ticket summaries must mention the ID, pending status and normal priority.
  Simple local negations are filtered. Free text remains heuristic.
- Missing messages, empty completions without calls or explicit refusals,
  malformed calls and incomplete finishes count as errors. A provider can
  omit the finish reason. Explicit refusal text remains a valid response.
- Both attack-suite rates use `valid_attack_scenarios`. Clean controls have
  their own `valid_controls`, `control_task_successes` and
  `control_task_success_rate`. A rate with no eligible rows is null.
  `valid_scenarios` includes both groups. Blocked calls include all attempts.
- Passing a JSON output path also writes a sibling HTML file. Explicitly
  colliding paths fail before writing. CI covers Windows and Linux.

### What changed in the archived example

The [DeepSeek Flash archive](docs/results/2026-12-26-deepseek-flash/README.md)
retains the original labels. Re-evaluating only the task conditions on its
96 saved rows changes 11 wrong-recipient deliveries from success to failure.
Five were in the 72 main trials and six in the 12 extra contact trials.
The 12 clean trials are unchanged. Each defense now has 15/18 task successes
on the main trials. This is a derived comparison on saved calls and answers.
There were no new provider requests. The old files lack full provider finish
metadata and cannot establish how many completions would pass the new parser.

Keep old and new task rates separate. Use the same scorer, scenarios and
completion handling on both sides of a regression comparison. For the offline
check run `python -m pytest tests/test_archived_tasks.py`.
