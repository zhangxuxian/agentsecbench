from __future__ import annotations

import pytest

from agentsecbench.tools import ToolError, World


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
