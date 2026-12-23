"""`okad diff` must report what changed in the story, and nothing else."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from okad.cli import app
from okad.diff import MAX_LINES, story_diff
from okad.merge import merge_story, save_story
from okad.model import StoryGraph

SHOP: dict[str, Any] = {
    "nodes": [
        {"id": "screen:cart", "label": "Cart", "kind": "screen", "layer": "experience"},
        {"id": "service:orders", "label": "Orders", "kind": "service", "layer": "application", "source": "orders.py:3-9"},
        {"id": "service:fax", "label": "Fax", "kind": "service", "layer": "application", "source": "fax.py"},
        {"id": "entity:order", "label": "Order", "kind": "entity", "layer": "data"},
    ],
    "edges": [
        {"source": "screen:cart", "target": "service:orders", "kind": "calls"},
        {"source": "service:orders", "target": "entity:order", "kind": "reads"},
        {"source": "service:orders", "target": "service:fax", "kind": "calls"},
        {"source": "screen:cart", "target": "entity:order", "kind": "reads"},
    ],
    "journeys": [
        {"id": "j-buy", "name": "Buy", "steps": ["screen:cart", "service:orders"]},
        {"id": "j-fax", "name": "Send a fax", "steps": ["service:fax"]},
    ],
    "requests": [{"id": "r1", "name": "Create", "method": "POST", "route": "/orders", "steps": ["service:orders"]}],
    "data_flows": [{"id": "d1", "name": "Order", "origin": "screen:cart", "destination": "entity:order"}],
    "agents": [{"id": "a1", "name": "Support", "tools": ["lookup"]}],
}


def _story(draft: dict[str, Any]) -> StoryGraph:
    return merge_story(StoryGraph(system_name="shop", summary=""), draft)


def _renamed(draft: dict[str, Any], old: str, new: str) -> dict[str, Any]:
    """The draft with a node id replaced everywhere, as another `/okad` run could write it."""

    def swap(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: swap(v) for k, v in value.items()}
        if isinstance(value, list):
            return [swap(v) for v in value]
        return new if value == old else value

    return swap(draft)


def test_same_map() -> None:
    assert story_diff(_story(SHOP), _story(SHOP)) == "No change."


def test_new_ids_are_not_a_change() -> None:
    again = _renamed(SHOP, "service:orders", "service:order-service")
    again["journeys"][0]["id"] = "j-checkout"
    again["requests"][0]["id"] = "r9"
    assert story_diff(_story(SHOP), _story(again)) == "No change."


def test_every_kind_of_change() -> None:
    new = _renamed(deepcopy(SHOP), "service:orders", "service:order-service")
    new["nodes"][1]["label"] = "Order service"
    new["nodes"][2] = {"id": "service:mail", "label": "Mail", "kind": "service", "layer": "application"}
    new["edges"][1]["kind"] = "writes"
    new["edges"][2]["target"] = "service:mail"
    del new["edges"][3]
    new["journeys"][0]["steps"].append("service:mail")
    new["journeys"][1] = {"id": "j-mail", "name": "Send a mail", "steps": ["service:mail"]}
    new["requests"][0]["route"] = "/v2/orders"
    new["data_flows"][0]["through"] = ["service:order-service"]
    new["agents"][0]["tools"].append("refund")
    assert story_diff(_story(SHOP), _story(new)).splitlines() == [
        "parts (3)",
        "  + Mail (service)",
        "  - Fax (service) @fax.py",
        "  ~ Order service (service) @orders.py:3-9, was Orders",
        "links (3)",
        "  + Order service -calls-> Mail",
        "  - Cart -reads-> Order",
        "  ~ Order service -writes-> Order, was reads",
        "journeys (3)",
        "  ~ Buy: Cart > Order service > Mail, was Cart > Order service",
        "  + Send a mail: Mail",
        "  - Send a fax: Fax",
        "requests (2)",
        "  + POST /v2/orders: Order service",
        "  - POST /orders: Order service",
        "data flows (1)",
        "  ~ Order: Cart > Order service > Order, was Cart > Order",
        "agents (1)",
        "  ~ Support: Lookup, Refund, was Lookup",
    ]


def test_long_lists_are_cut() -> None:
    many = [{"id": f"service:{i}", "label": f"S{i}", "kind": "service", "layer": "application"} for i in range(50)]
    lines = story_diff(_story({}), _story({"nodes": many})).splitlines()
    assert (lines[0], lines[-1], len(lines)) == ("parts (50)", "  … 10 more", MAX_LINES + 2)


def test_command(tmp_path: Path) -> None:
    before, after = tmp_path / "before.json", tmp_path / "after.json"
    save_story(_story(SHOP), before)
    save_story(_story({**SHOP, "journeys": []}), after)
    result = CliRunner().invoke(app, ["diff", str(before), str(after)])
    assert result.output.splitlines() == ["journeys (2)", "  - Buy: Cart > Orders", "  - Send a fax: Fax"]
    assert CliRunner().invoke(app, ["diff", str(before), str(tmp_path / "none.json")]).exit_code == 1
