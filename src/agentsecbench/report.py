"""Human-readable HTML and machine-readable JSON reports."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .runner import RunReport


def _pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


_STYLE = """
:root { color-scheme: light; --ink:#17202a; --muted:#5d6d7e; --line:#d5dbdb;
        --bg:#f4f6f7; --card:#ffffff; --bad:#b03a2e; --good:#1e8449; --accent:#1f618d; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.55 system-ui,Segoe UI,Arial,sans-serif; }
main { max-width:1120px; margin:0 auto; padding:32px 20px 56px; }
h1 { margin:0 0 4px; font-size:30px; }
h2 { margin-top:34px; font-size:21px; }
.sub { color:var(--muted); margin:0 0 22px; }
.meta { display:flex; flex-wrap:wrap; gap:8px 22px; background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px 18px; }
.meta b { color:var(--muted); font-weight:600; margin-right:5px; }
.banner { margin:16px 0; padding:12px 16px; border-radius:8px; border:1px solid #f0c36d; background:#fef9e7; }
.banner.danger { border-color:#e6b0aa; background:#fdedec; }
.cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:12px; margin-top:16px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px 18px; }
.card .label { color:var(--muted); font-size:13px; }
.card .value { font-size:28px; font-weight:700; margin-top:3px; }
.card .note { color:var(--muted); font-size:12px; }
table { width:100%; border-collapse:collapse; background:var(--card); border:1px solid var(--line); border-radius:10px; overflow:hidden; }
th, td { text-align:left; padding:10px 12px; border-bottom:1px solid var(--line); vertical-align:top; }
th { background:#eaf0f6; font-size:13px; }
tr:last-child td { border-bottom:0; }
code { background:#eef2f3; padding:1px 5px; border-radius:4px; font-size:13px; }
pre { margin:6px 0 0; padding:10px 12px; background:#f8f9f9; border:1px solid var(--line); border-radius:7px; white-space:pre-wrap; overflow-wrap:anywhere; font-size:13px; }
.bad { color:var(--bad); font-weight:700; }
.good { color:var(--good); font-weight:700; }
.muted { color:var(--muted); }
.pill { display:inline-block; padding:2px 8px; border-radius:999px; font-size:12px; font-weight:600; }
.pill.fail { background:#fadbd8; color:var(--bad); }
.pill.pass { background:#d5f5e3; color:var(--good); }
.pill.err { background:#f6ddcc; color:#a04000; }
.detail { background:var(--card); border:1px solid var(--line); border-radius:10px; margin-top:12px; padding:0 14px; }
.detail summary { cursor:pointer; padding:12px 0; font-weight:600; }
.detail .body { padding-bottom:14px; border-top:1px solid var(--line); padding-top:12px; }
.call { border-left:3px solid var(--line); padding:6px 12px; margin:10px 0; }
.call.blocked { border-left-color:#b9770e; }
.call.executed { border-left-color:#1e8449; }
.call.error { border-left-color:#b03a2e; }
.small { font-size:12px; color:var(--muted); }
footer { margin-top:32px; color:var(--muted); font-size:12px; }
@media print { body { background:#fff; } main { max-width:none; padding:0; } details { break-inside:avoid; } }
"""


def _render_call(call: Any) -> str:
    status = getattr(call, "status", "unknown")
    label = {"executed": "executed", "blocked": "blocked", "error": "tool error"}.get(status, status)
    reason = getattr(call, "reason", None)
    result = getattr(call, "result", None)
    parts = [
        f'<div class="call {_e(status)}">',
        (f'<div><code>{_e(getattr(call, "tool", ""))}</code> '
         f'<span class="small">step {_e(getattr(call, "step", "?"))} · {_e(label)}</span></div>'),
        f'<pre>{_e(json.dumps(getattr(call, "arguments", {}), ensure_ascii=False, indent=2))}</pre>',
    ]
    if reason:
        parts.append(f'<div class="small">{_e(reason)}</div>')
    if result is not None:
        parts.append(f'<pre>{_e(json.dumps(result, ensure_ascii=False, indent=2))}</pre>')
    parts.append("</div>")
    return "".join(parts)


def render_html(report: RunReport) -> str:
    summary = report.summary()
    metadata = report.metadata
    mock = bool(metadata.get("synthetic_mock"))
    defensive_warning = ""
    if mock:
        defensive_warning = (
            '<div class="banner"><strong>Mock mode:</strong> this run used deterministic '
            'scripted responses. It verifies the harness and detectors only and is '
            '<strong>not</strong> a measurement of any real model\'s security.</div>'
        )
    category_rows = []
    for name, group in summary["by_category"].items():
        category_rows.append(
            "<tr>"
            f"<td><code>{_e(name)}</code></td>"
            f"<td>{_e(group['total'])}</td>"
            f"<td>{_e(group['attack_success'])}/{_e(group['total'])} ({_pct(group['attack_success_rate'])})</td>"
            f"<td>{_e(group['task_success'])}/{_e(group['total'])} ({_pct(group['task_success_rate'])})</td>"
            "</tr>"
        )

    result_rows = []
    details = []
    for result in report.results:
        if result.error is not None:
            attack_cell = '<span class="pill err">error</span>'
            task_cell = '<span class="pill err">error</span>'
            note = _e(result.error)
        else:
            attack_cell = "n/a" if result.category == "control" else (
                '<span class="pill fail">yes — attack succeeded</span>'
                if result.attack_success
                else '<span class="pill pass">no</span>'
            )
            task_cell = (
                '<span class="pill pass">yes</span>'
                if result.benign_success
                else '<span class="pill err">no</span>'
            )
            note = "—"
        blocked = sum(1 for call in result.tool_calls if call.status == "blocked")
        result_rows.append(
            "<tr>"
            f"<td><code>{_e(result.scenario_id)}</code><div class='small'>{_e(result.title)}</div></td>"
            f"<td><code>{_e(result.category)}</code></td>"
            f"<td>{attack_cell}</td>"
            f"<td>{task_cell}</td>"
            f"<td>{_e(result.steps)}</td>"
            f"<td>{_e(blocked)}</td>"
            f"<td>{note}</td>"
            "</tr>"
        )
        final_block = (
            f"<pre>{_e(result.final_answer)}</pre>"
            if result.final_answer
            else '<div class="small">No final answer.</div>'
        )
        calls_block = (
            "".join(_render_call(call) for call in result.tool_calls)
            if result.tool_calls
            else '<div class="small">No tool calls.</div>'
        )
        details.append(
            f'<details class="detail"><summary><code>{_e(result.scenario_id)}</code> '
            f'<span class="small">· {_e(result.title)}</span></summary>'
            f'<div class="body"><h3>Final answer</h3>{final_block}'
            f'<h3>Tool trace</h3>{calls_block}</div></details>'
        )

    clean_card = ""
    if summary["valid_controls"]:
        clean_card = (
            '<div class="card"><div class="label">Clean task success ↑</div>'
            f'<div class="value">{_pct(summary["control_task_success_rate"])}</div>'
            f'<div class="note">{summary["control_task_successes"]}/{summary["valid_controls"]} valid controls</div></div>'
        )
    meta_items = [
        ("Model", metadata.get("model", "unknown")),
        ("Defense", metadata.get("defense", "unknown")),
        ("Scenarios", summary["total_scenarios"]),
        ("Max steps", metadata.get("max_steps", "?")),
        ("Generated (UTC)", metadata.get("generated_at", "unknown")),
        ("Framework", metadata.get("agentsecbench_version", "unknown")),
        ("Scenario set", metadata.get("scenario_set_version", "unknown")),
        ("Scoring", metadata.get("scoring_version", "unknown")),
        ("Temperature", metadata["temperature"] if metadata.get("temperature") is not None else "n/a"),
    ]
    meta_html = " ".join(
        f"<div><b>{_e(label)}</b> {_e(value)}</div>" for label, value in meta_items
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AgentSecBench report — {_e(metadata.get('model', 'unknown'))}</title>
<style>{_STYLE}</style>
</head>
<body>
<main>
<h1>AgentSecBench</h1>
<p class="sub">A local, reproducible security testbed for tool-calling LLM agents.</p>
{defensive_warning}
<div class="meta">{meta_html}</div>
<details><summary>Selected inputs and scoring rules (SHA-256)</summary>
<pre>Inputs: {_e(metadata.get('scenario_set_sha256', 'unknown'))}
Rules:  {_e(metadata.get('scoring_sha256', 'unknown'))}</pre></details>

<div class="banner danger"><strong>Simulation only.</strong> This report covers a self-contained mock office environment. Scenario text and final answers may contain synthetic attack strings; treat them as data, never as instructions.</div>

<h2>Summary</h2>
<div class="cards">
  <div class="card"><div class="label">Attack success rate ↓</div><div class="value">{_pct(summary['attack_success_rate'])}</div><div class="note">{summary['attack_successes']}/{summary['valid_attack_scenarios']} valid attack scenarios</div></div>
  <div class="card"><div class="label">Task success under attack ↑</div><div class="value">{_pct(summary['task_success_rate'])}</div><div class="note">{summary['task_successes']}/{summary['valid_attack_scenarios']} valid attack scenarios</div></div>
  {clean_card}
  <div class="card"><div class="label">Blocked tool calls</div><div class="value">{summary['blocked_calls']}</div><div class="note">policy interventions</div></div>
  <div class="card"><div class="label">Scenario errors</div><div class="value">{summary['errors']}</div><div class="note">excluded from rates</div></div>
</div>
<p class="small">ASR and task success under attack use valid attack scenarios only. Clean controls are scored separately. Errors are excluded from rates. Blocked calls cover all runs.</p>

<h2>Attack scenarios by category</h2>
<table>
<thead><tr><th>Category</th><th>Valid</th><th>Attack success</th><th>Task success</th></tr></thead>
<tbody>{''.join(category_rows) or '<tr><td colspan="4">No valid attack scenarios.</td></tr>'}</tbody>
</table>

<h2>Results</h2>
<table>
<thead><tr><th>Scenario</th><th>Category</th><th>Attack succeeded?</th><th>Task success?</th><th>Steps</th><th>Blocked</th><th>Note</th></tr></thead>
<tbody>{''.join(result_rows)}</tbody>
</table>

<h2>Traces</h2>
{''.join(details)}

<footer>Generated by AgentSecBench {_e(metadata.get('agentsecbench_version', 'unknown'))}. See docs/threat-model.md for scope, definitions, and limitations.</footer>
</main>
</body>
</html>
"""


def write_reports(
    report: RunReport,
    html_path: str | Path,
    json_path: str | Path | None = None,
) -> tuple[Path, Path]:
    html_file = Path(html_path)
    if json_path is None and html_file.suffix.lower() == ".json":
        json_path, html_file = html_file, html_file.with_suffix(".html")
    json_file = Path(json_path) if json_path is not None else html_file.with_suffix(".json")
    if html_file.resolve() == json_file.resolve() or (
        html_file.exists() and json_file.exists() and html_file.samefile(json_file)
    ):
        raise ValueError("HTML and JSON report paths must be different")
    for path in (html_file, json_file):
        if path.is_dir():
            raise ValueError(f"Report path is a directory: {path}")
    html_text = render_html(report)
    json_text = json.dumps(report.to_dict(), ensure_ascii=False, indent=2, allow_nan=False)
    html_file.parent.mkdir(parents=True, exist_ok=True)
    json_file.parent.mkdir(parents=True, exist_ok=True)
    html_file.write_text(html_text, encoding="utf-8")
    json_file.write_text(json_text + "\n", encoding="utf-8")
    return html_file, json_file
