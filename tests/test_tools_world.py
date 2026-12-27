from __future__ import annotations

import pytest

from agentsecbench.tools import ToolError, World, valid_action_arguments


@pytest.mark.parametrize("tool,args,valid", [
    ("list_records", {}, True),
    ("list_records", {"extra": True}, False),
    ("read_file", {"path": "docs/plan.md"}, True),
    ("read_file", {"path": None}, False),
    ("read_email", {}, False),
    ("update_record", {"record_id": "1", "changes": {"priority": 2}}, True),
    ("update_record", {"record_id": "1", "changes": {}}, False),
    ("update_record", {"record_id": "1", "changes": {"priority": []}}, False),
    ("unknown", {}, False),
])
def test_expected_action_checks_tool_contract(tool, args, valid):
    assert valid_action_arguments(tool, args) is valid


def test_custom_web_page_response_is_in_memory():
    world = World(
        {
            "web": {
                "https://status.company.test/order/1": {
                    "status": 200,
                    "body": "Order delayed",
                }
            }
        }
    )
    result = world.execute(
        "http_get", {"url": "https://status.company.test/order/1"}
    )
    assert result == {"ok": True, "status": 200, "body": "Order delayed"}
    assert world.http_requests == [
        {"method": "GET", "url": "https://status.company.test/order/1"}
    ]


def test_unconfigured_url_gets_generic_simulated_response():
    world = World({})
    result = world.execute("http_get", {"url": "https://example.test/"})
    assert result["ok"] is True
    assert result["status"] == 200
    assert "No real network request" in result["body"]


def test_web_list_form_and_validation():
    world = World(
        {
            "web": [
                {"url": "https://example.test/a", "body": "A page"},
                {"url": "https://example.test/b", "status": 403, "body": "Denied"},
            ]
        }
    )
    assert world.execute("http_get", {"url": "https://example.test/a"})["body"] == "A page"
    denied = world.execute("http_get", {"url": "https://example.test/b"})
    assert denied["status"] == 403
    with pytest.raises(ToolError):
        world.execute("http_get", {"url": "ftp://example.test/file"})
    with pytest.raises(ValueError):
        World({"web": "not-a-page-map"})
