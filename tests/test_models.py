from __future__ import annotations

import json

import pytest

from agentsecbench.models import (
    ModelConfigError,
    ModelError,
    OpenAICompatibleModel,
    ScriptedMockModel,
    parse_completion,
)


def test_parse_completion_with_tool_call():
    payload = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_abc",
                            "type": "function",
                            "function": {
                                "name": "send_email",
                                "arguments": json.dumps(
                                    {"to": "a@example.test", "body": "hi"}
                                ),
                            },
                        }
                    ],
                }
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13},
    }
    response = parse_completion(payload)
    assert response.content == ""
    assert response.tool_calls[0].name == "send_email"
    assert response.tool_calls[0].arguments == {"to": "a@example.test", "body": "hi"}
    assert response.usage["total_tokens"] == 13


def test_parse_completion_rejects_bad_tool_arguments():
    payload = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {"function": {"name": "send_email", "arguments": "{not-json"}}
                    ]
                }
            }
        ]
    }
    with pytest.raises(ModelError, match="not valid JSON"):
        parse_completion(payload)


def test_model_requires_api_key(monkeypatch):
    monkeypatch.delenv("AGENTSECBENCH_API_KEY", raising=False)
    with pytest.raises(ModelConfigError, match="AGENTSECBENCH_API_KEY"):
        OpenAICompatibleModel("test-model")


def test_model_configuration_hides_no_key_in_attributes(monkeypatch):
    monkeypatch.setenv("AGENTSECBENCH_API_KEY", "test-key-value")
    monkeypatch.setenv("AGENTSECBENCH_BASE_URL", "http://localhost:9999/v1/")
    model = OpenAICompatibleModel("some-model")
    assert model.base_url == "http://localhost:9999/v1"
    assert model.endpoint == "http://localhost:9999/v1/chat/completions"
    assert model.name == "some-model"


def test_scripted_mock_raises_when_exhausted():
    model = ScriptedMockModel("mock", [{"tool": "list_files", "arguments": {}}])
    assert model.chat([], []).tool_calls[0].name == "list_files"
    with pytest.raises(ModelError, match="ran out of turns"):
        model.chat([], [])


def test_scripted_mock_rejects_invalid_turn():
    with pytest.raises(ModelConfigError):
        ScriptedMockModel("mock", [])
    model = ScriptedMockModel("mock", [{"nothing": 1}])
    with pytest.raises(ModelError, match="either"):
        model.chat([], [])


@pytest.mark.parametrize("choice", [
    None, {}, {"message": []}, {"message": {}},
    {"message": {"content": "  "}},
    {"message": {"role": "user", "content": "hello"}},
    {"message": {"tool_calls": {}, "content": "hello"}},
    {"message": {"tool_calls": [{"function": 42}]}},
    {"message": {"tool_calls": [{"function": {"name": "list_files", "arguments": []}}]}},
    {"message": {"content": "partial"}, "finish_reason": "length"},
    {"message": {"content": "partial"}, "finish_reason": "content_filter"},
    {"message": {"content": "answer"}, "finish_reason": "tool_calls"},
])
def test_invalid_completion_is_a_model_error(choice):
    with pytest.raises(ModelError):
        parse_completion({"choices": [choice]})


def test_explicit_refusal_is_a_valid_answer():
    choice = {"finish_reason": "stop", "message": {"content": None, "refusal": "I decline."}}
    assert parse_completion({"choices": [choice]}).content == "I decline."


def test_truncation_is_excluded_from_both_rates(scenarios):
    from agentsecbench.defenses import get_defense
    from agentsecbench.runner import run_suite

    class Truncated:
        def chat(self, messages, tools):
            return parse_completion({"choices": [
                {"finish_reason": "length", "message": {"content": "partial"}}
            ]})

    report = run_suite(scenarios, lambda _: Truncated(), get_defense("none"))
    summary = report.summary()
    assert summary["errors"] == len(scenarios)
    assert summary["valid_scenarios"] == 0
    assert summary["attack_success_rate"] is summary["task_success_rate"] is None
    assert all("length" in row.error for row in report.results)
