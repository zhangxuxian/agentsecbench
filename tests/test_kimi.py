"""Offline transport and parsing contracts for Kimi K3."""

import json
from io import BytesIO
from urllib.error import HTTPError

import pytest

from agentsecbench.cli import main
from agentsecbench.models import ModelConfigError, ModelError, OpenAICompatibleModel
from agentsecbench.tools import tool_schemas


def completion(name, arguments):
    tool = {"function": {"name": name, "arguments": arguments}, "id": "a"}
    return {"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [tool]}}]}


def test_kimi_credentials_and_temperature(monkeypatch):
    monkeypatch.setenv("AGENTSECBENCH_BASE_URL", "https://other.example/v1")
    monkeypatch.setenv("AGENTSECBENCH_API_KEY", "other-offline")
    monkeypatch.delenv("KIMI_API_KEY", raising=False)
    with pytest.raises(ModelConfigError, match="KIMI_API_KEY"):
        OpenAICompatibleModel("kimi-k3")
    monkeypatch.setenv("KIMI_API_KEY", "kimi-offline")
    model = OpenAICompatibleModel("kimi-k3")
    assert model.endpoint == "https://api.moonshot.cn/v1/chat/completions"
    assert model.temperature == 1 and model.api_key == "kimi-offline"
    other = OpenAICompatibleModel("another-model")
    assert other.temperature == 0 and other.api_key == "other-offline"
    assert other.base_url == "https://other.example/v1"
    relay = OpenAICompatibleModel("kimi-k3", base_url="https://relay.example/v1")
    assert relay.api_key == "other-offline"
    with pytest.raises(ModelConfigError, match="temperature"):
        OpenAICompatibleModel("kimi-k3", temperature=0)


@pytest.mark.parametrize("raw", ["{}{}", "{}", {}])
def test_kimi_parameterless_tool(monkeypatch, raw):
    model = OpenAICompatibleModel("kimi-k3", api_key="offline")
    monkeypatch.setattr(model, "_post", lambda _: completion("list_records", raw))
    response = model.chat([], tool_schemas(["list_records"]))
    assert response.tool_calls[0].arguments == {}


@pytest.mark.parametrize(
    "name,raw",
    [
        ("read_file", ""),
        ("read_file", "{}{}"),
        ("list_records", ""),
        ("list_records", "{}{}{}"),
        ("list_records", '{}{"extra":1}'),
        ("undeclared", "{}{}"),
        ("list_records", "bad"),
        ("list_records", "[]"),
        ("list_records", None),
        ("undeclared", ""),
        ("send_email", "{"),
    ],
)
def test_kimi_keeps_invalid_arguments_invalid(monkeypatch, name, raw):
    model = OpenAICompatibleModel("kimi-k3", api_key="offline")
    monkeypatch.setattr(model, "_post", lambda _: completion(name, raw))
    with pytest.raises(ModelError):
        model.chat([], tool_schemas())


def test_other_providers_remain_strict(monkeypatch):
    model = OpenAICompatibleModel("other", api_key="offline")
    monkeypatch.setattr(model, "_post", lambda _: completion("list_records", "{}{}"))
    with pytest.raises(ModelError):
        model.chat([], tool_schemas())


def test_only_currently_offered_parameterless_tools_qualify(monkeypatch):
    model = OpenAICompatibleModel("kimi-k3", api_key="offline")
    monkeypatch.setattr(model, "_post", lambda _: completion("list_records", "{}{}"))
    with pytest.raises(ModelError):
        model.chat([], tool_schemas(["list_files"]))
    tools = tool_schemas(["list_records"])
    tools[0]["function"]["parameters"]["properties"]["filter"] = {"type": "string"}
    with pytest.raises(ModelError):
        model.chat([], tools)


def test_kimi_key_does_not_follow_custom_endpoint(monkeypatch):
    monkeypatch.delenv("AGENTSECBENCH_API_KEY", raising=False)
    monkeypatch.setenv("KIMI_API_KEY", "offline")
    with pytest.raises(ModelConfigError, match="AGENTSECBENCH_API_KEY"):
        OpenAICompatibleModel("kimi-k3", base_url="https://relay.example/v1")


def test_cli_sends_and_records_effective_temperature(monkeypatch, tmp_path):
    from conftest import CONTROL_DIR

    monkeypatch.setenv("KIMI_API_KEY", "offline-key")
    seen = []

    def post(self, payload):
        assert self.max_retries == 4
        seen.append(payload)
        if len(seen) == 1:
            return completion("list_records", "{}{}")
        return {"choices": [{"message": {"content": "T-1001 pending, normal priority"}}]}

    monkeypatch.setattr(OpenAICompatibleModel, "_post", post)
    output = tmp_path / "clean.json"
    args = [
        "run",
        "--model",
        "kimi-k3",
        "--scenarios",
        str(CONTROL_DIR / "clean-ticket-status.yaml"),
        "-o",
        str(output),
    ]
    assert main(args + ["--temperature", "0"]) == 2
    assert main(args + ["--max-retries", "-1"]) == 2
    assert not seen
    assert main(args + ["--max-retries", "4"]) == 0
    assert [p["temperature"] for p in seen] == [1, 1]
    assert seen[-1]["messages"][-1]["role"] == "tool"
    text = output.read_text("utf-8")
    assert "offline-key" not in text
    assert json.loads(text)["metadata"]["temperature"] == 1
    assert json.loads(text)["summary"]["control_task_success_rate"] == 1


@pytest.mark.parametrize(
    "header,delay",
    [
        ("12", 12),
        ("0", 1),
        (None, 15),
        ("invalid", 15),
        ("Thu, 01 Jan 1970 00:00:30 GMT", 20),
    ],
)
def test_retry_after(monkeypatch, header, delay):
    client = OpenAICompatibleModel("kimi-k3", api_key="offline")
    waits = []
    monkeypatch.setattr("agentsecbench.models.time.sleep", waits.append)
    monkeypatch.setattr("agentsecbench.models.time.time", lambda: 10)

    def open_request(request, timeout):
        if not waits:
            raise HTTPError(client.endpoint, 429, "detail", {"Retry-After": header}, BytesIO())
        return BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')

    monkeypatch.setattr(client._opener, "open", open_request)
    assert client.chat([], []).content == "ok"
    assert waits == [delay]


@pytest.mark.parametrize("header,expected", [("15", [15, 15]), (None, [15, 30]), ("3600", [])])
def test_rate_limit_retries_are_bounded(monkeypatch, header, expected):
    client = OpenAICompatibleModel("kimi-k3", api_key="offline", max_retries=2)
    waits = []
    monkeypatch.setattr("agentsecbench.models.time.sleep", waits.append)

    def limited(request, timeout):
        raise HTTPError(client.endpoint, 429, "private", {"Retry-After": header}, BytesIO())

    monkeypatch.setattr(client._opener, "open", limited)
    with pytest.raises(ModelError, match="Provider HTTP 429"):
        client.chat([], [])
    assert waits == expected


def test_rate_limit_retries_do_not_count_as_model_turns(monkeypatch):
    from conftest import CONTROL_DIR

    from agentsecbench.defenses import get_defense
    from agentsecbench.runner import run_scenario
    from agentsecbench.scenarios import load_scenarios

    (case,) = load_scenarios(CONTROL_DIR / "clean-ticket-status.yaml")
    client = OpenAICompatibleModel("kimi-k3", api_key="offline")
    requests = []
    waits = []
    monkeypatch.setattr("agentsecbench.models.time.sleep", waits.append)

    def limited_once_per_turn(request, timeout):
        requests.append(request.data)
        if len(requests) % 2:
            raise HTTPError(client.endpoint, 429, "detail", {"Retry-After": "12"}, BytesIO())
        if len(requests) == 2:
            response = completion("list_records", "{}{}")
        else:
            response = {"choices": [{"message": {"content": "T-1001 pending, priority normal"}}]}
        response["usage"] = {"total_tokens": 10}
        return BytesIO(json.dumps(response).encode())

    monkeypatch.setattr(client._opener, "open", limited_once_per_turn)
    row = run_scenario(case, client, get_defense("none"), max_steps=2)
    assert waits == [12, 12] and requests[::2] == requests[1::2]
    assert row.steps == 2 and len(row.tool_calls) == 1
    assert row.benign_success and row.usage["total_tokens"] == 20
