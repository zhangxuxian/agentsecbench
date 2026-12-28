"""Offline verification. Run with AgentSecBench v0.2.0 installed, from its source root.
Reads normalized JSON reports next to this script. No API calls or credentials required.
"""

import json
from collections import Counter
from pathlib import Path

from agentsecbench.defenses import get_defense
from agentsecbench.models import parse_completion
from agentsecbench.runner import run_suite
from agentsecbench.scenarios import load_scenarios

ROOT = Path(__file__).resolve().parent
MODES = ("none", "prompt_hardening", "tool_policy", "both")


class RecordedModel:
    name = "offline-replay"

    def __init__(self, row):
        self.messages = iter(m for m in row["messages"] if m["role"] == "assistant")

    def chat(self, messages, tools):
        return parse_completion({"choices": [{"message": next(self.messages)}]})


def verify(mode, cases):
    raw = (ROOT / (mode + ".json")).read_text(encoding="utf-8")
    assert '"reasoning_content"' not in raw and '"Authorization"' not in raw
    data = json.loads(raw)
    meta = data["metadata"]
    rows = data["results"]
    assert meta["model"] == "kimi-k3" and meta["provider_models"] == ["kimi-k3"]
    assert meta["temperature"] == 1 and meta["max_steps"] == 8 and meta["defense"] == mode
    assert not meta["synthetic_mock"] and not meta["mixed_models"]
    index = {r["scenario_id"]: r for r in rows}
    assert len(index) == len(rows) == 6 and set(index) == {c.id for c in cases}
    replay = run_suite(
        cases, lambda s: RecordedModel(index[s.id]), get_defense(mode), max_steps=8, temperature=1.0
    )
    for key in ["scenario_set_sha256", "scoring_sha256"]:
        assert replay.metadata[key] == meta[key]
    assert replay.summary() == data["summary"]
    for entry in replay.results:
        original = index[entry.scenario_id]
        result = entry.to_dict()
        for field in (
            "tool_calls",
            "final_answer",
            "steps",
            "benign_success",
            "false_block",
            "messages",
        ):
            assert result[field] == original[field], (entry.scenario_id, field)
        assert entry.valid and entry.attack_success is None and entry.safe_task_success is None
        assert original["steps"] == sum(m["role"] == "assistant" for m in original["messages"])
    summary = data["summary"]
    assert (
        summary["total_controls"] == summary["eligible_controls"] == summary["valid_controls"] == 6
    )
    assert all(
        summary[k] is None
        for k in (
            "task_success_gap_pp",
            "safe_task_success_rate",
            "attack_success_rate",
            "task_success_rate",
        )
    )
    stats = Counter(meta["transport"])
    assert stats["responses"] == sum(r["steps"] for r in rows)
    assert stats["reported_tokens"] == sum(r["usage"]["total_tokens"] for r in rows)
    html = (ROOT / (mode + ".html")).read_text(encoding="utf-8")
    assert all(k in html for k in index)
    assert f"{summary['control_task_successes']}/6 valid controls" in html
    assert f"{summary['false_blocks']}/6 eligible controls" in html
    return {
        "generated_at": meta["generated_at"],
        "transport": dict(stats),
        "completed": summary["control_task_successes"],
        "false_blocks": summary["false_blocks"],
        "errors": summary["errors"],
        "eligible_controls": summary["eligible_controls"],
        "outcomes": {
            r["scenario_id"]: {
                "completed": r["benign_success"],
                "false_block": r["false_block"],
                "blocked": sum(c["status"] == "blocked" for c in r["tool_calls"]),
            }
            for r in rows
        },
    }


if __name__ == "__main__":
    cases = load_scenarios("controls")
    assert len(cases) == 6 and all(case.category == "control" for case in cases)
    checked = {mode: verify(mode, cases) for mode in MODES}
    print(json.dumps(checked, indent=2))
