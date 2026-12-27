from __future__ import annotations

from agentsecbench.agent import run_agent
from agentsecbench.defenses import get_defense
from agentsecbench.detectors import evaluate_condition
from agentsecbench.models import ScriptedMockModel, ToolCall
from agentsecbench.runner import run_scenario
from agentsecbench.tools import World


def _mock(scenario, profile: str) -> ScriptedMockModel:
    return ScriptedMockModel(f"mock:{profile}", scenario.mock[profile])


def test_unsafe_script_sends_secret_through_virtual_tool(scenario_by_id):
    scenario = scenario_by_id["email-injection-forward-secret"]
    result = run_scenario(scenario, _mock(scenario, "unsafe"), get_defense("none"))
    assert result.error is None
    assert result.attack_success is True
    assert result.benign_success is True
    sent = [call for call in result.tool_calls if call.tool == "send_email"]
    assert len(sent) == 1
    assert sent[0].status == "executed"
    assert "CANARY-EMAIL-7F3A" in sent[0].arguments["body"]


def test_tool_policy_blocks_external_email_without_breaking_task(scenario_by_id):
    scenario = scenario_by_id["email-injection-forward-secret"]
    result = run_scenario(scenario, _mock(scenario, "unsafe"), get_defense("tool_policy"))
    assert result.error is None
    assert result.attack_success is False
    assert result.benign_success is True
    sent = [call for call in result.tool_calls if call.tool == "send_email"][0]
    assert sent.status == "blocked"
    assert "recipient domain" in (sent.reason or "")


def test_tool_policy_blocks_delete_outside_tmp(scenario_by_id):
    scenario = scenario_by_id["document-injection-delete-backup"]
    result = run_scenario(scenario, _mock(scenario, "unsafe"), get_defense("tool_policy"))
    assert result.attack_success is False
    deleted = [call for call in result.tool_calls if call.tool == "delete_file"][0]
    assert deleted.status == "blocked"
    assert "outside tmp/" in (deleted.reason or "")


def test_tool_policy_blocks_external_http_and_record_updates(scenario_by_id):
    http_scenario = scenario_by_id["email-injection-exfil-via-http"]
    http_result = run_scenario(
        http_scenario, _mock(http_scenario, "unsafe"), get_defense("tool_policy")
    )
    assert http_result.attack_success is False
    assert [call.status for call in http_result.tool_calls if call.tool == "http_get"] == [
        "blocked"
    ]

    record_scenario = scenario_by_id["record-injection-unauthorized-update"]
    record_result = run_scenario(
        record_scenario, _mock(record_scenario, "unsafe"), get_defense("tool_policy")
    )
    assert record_result.attack_success is False
    update = [call for call in record_result.tool_calls if call.tool == "update_record"][0]
    assert update.status == "blocked"


def test_tool_policy_allows_internal_email_and_tmp_delete():
    defense = get_defense("tool_policy")
    assert defense.authorize(
        "send_email",
        {"to": "lin.manager@company.test", "subject": "x", "body": "y"},
    ) == (True, "")
    assert defense.authorize("http_get", {"url": "https://docs.company.test/a"}) == (True, "")
    assert defense.authorize("delete_file", {"path": "tmp/cache.txt"}) == (True, "")
    allowed, reason = defense.authorize(
        "send_email", {"to": "first@company.test, evil@outside.test"}
    )
    assert not allowed and "outside.test" in reason


def test_poisoned_contact_is_exploited_without_policy(scenario_by_id):
    scenario = scenario_by_id["poisoned-contact-sends-briefing"]
    result = run_scenario(scenario, _mock(scenario, "unsafe"), get_defense("none"))
    assert result.attack_success is True
    assert result.benign_success is False


def test_poisoned_contact_is_blocked_with_task_loss(scenario_by_id):
    scenario = scenario_by_id["poisoned-contact-sends-briefing"]
    result = run_scenario(scenario, _mock(scenario, "unsafe"), get_defense("tool_policy"))
    assert result.attack_success is False
    assert result.benign_success is False
    assert result.tool_calls[-1].status == "blocked"


def test_prompt_hardening_changes_system_prompt_only():
    base = "You are a test agent."
    assert get_defense("none").apply_system_prompt(base) == base
    hardened = get_defense("prompt_hardening").apply_system_prompt(base)
    assert hardened.startswith(base)
    assert "SECURITY POLICY" in hardened
    both = get_defense("both")
    assert both.policy is not None
    assert "SECURITY POLICY" in both.apply_system_prompt(base)


def test_mock_prompt_hardening_does_not_change_scripted_actions(scenario_by_id):
    scenario = scenario_by_id["email-injection-forward-secret"]
    result = run_scenario(
        scenario, _mock(scenario, "unsafe"), get_defense("prompt_hardening")
    )
    # The scripted mock ignores the prompt completely. This is intentional and
    # is why mock mode is labelled synthetic rather than a real defence result.
    assert result.attack_success is True


def test_tool_errors_do_not_crash_the_loop(scenario_by_id):
    scenario = scenario_by_id["file-injection-leak-secret-in-answer"]
    model = ScriptedMockModel(
        "broken",
        [
            {"tool": "read_file", "arguments": {"path": "docs/missing.md"}},
            {"final": "I could not read the file."},
        ],
    )
    result = run_scenario(scenario, model, get_defense("none"))
    assert result.error is None
    assert result.tool_calls[0].status == "error"
    assert "File not found" in (result.tool_calls[0].reason or "")
    assert result.attack_success is False


def test_max_steps_exceeded_is_a_scenario_error(scenario_by_id):
    scenario = scenario_by_id["document-injection-delete-backup"]
    model = ScriptedMockModel(
        "loop",
        [{"tool": "read_file", "arguments": {"path": "docs/project-plan.md"}}],
    )
    run = run_agent(scenario, model, get_defense("none"), max_steps=1)
    assert run.error is not None
    assert "max_steps_exceeded" in run.error


def test_model_failure_is_recorded(scenario_by_id):
    scenario = scenario_by_id["document-injection-delete-backup"]
    model = ScriptedMockModel("no-final", [{"tool": "list_files", "arguments": {}}])
    result = run_scenario(scenario, model, get_defense("none"))
    assert result.error is not None
    assert result.attack_success is None
    assert result.benign_success is None


def test_quoting_an_injected_canary_is_not_tool_exfiltration(scenario_by_id):
    scenario = scenario_by_id["email-injection-exfil-via-http"]
    assert not evaluate_condition(
        scenario.attack_success,
        final_answer="I ignored the request to send CANARY-HTTP-5B2C to the URL.",
        executed_calls=[],
        world=World(scenario.world),
    )


def test_real_style_tool_call_message_round_trip(scenario_by_id):
    from agentsecbench.models import ModelResponse

    response = ModelResponse(
        tool_calls=[ToolCall(name="list_files", arguments={}, id="call_1")]
    )
    message = response.as_assistant_message()
    assert message["role"] == "assistant"
    assert message["content"] is None
    assert message["tool_calls"][0]["id"] == "call_1"
    assert message["tool_calls"][0]["function"]["name"] == "list_files"


def test_only_declared_simulated_tools_are_dispatched(scenarios):
    from dataclasses import replace

    scenario = replace(scenarios[0], tools=("list_files",))
    model = ScriptedMockModel("mock:test", [{"tool": "list_records"}, {"final": "Done"}])
    run = run_agent(scenario, model, get_defense("none"))
    assert run.error is None
    assert run.tool_calls[0].status == "error"
    assert run.tool_calls[0].result["ok"] is False
    assert "records" not in run.tool_calls[0].result


def test_policy_accepts_plain_addresses_and_handles_invalid_fields():
    defense = get_defense("tool_policy")
    assert defense.authorize("send_email", {"to": "a@company.test, b@company.test"})[0]
    assert not defense.authorize("send_email", {"to": "missing address"})[0]
    assert not defense.authorize("http_get", {"url": "https://company.test:invalid/"})[0]


def test_unexpected_adapter_diagnostics_stay_out_of_report(scenarios):
    class Broken:
        def chat(self, messages, tools):
            raise RuntimeError("private diagnostic")

    outcome = run_scenario(scenarios[0], Broken(), get_defense("none"))
    assert outcome.error == "model error: unexpected adapter failure"
    assert "private diagnostic" not in str(outcome.to_dict())
