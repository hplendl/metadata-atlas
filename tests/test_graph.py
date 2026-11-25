"""Graph construction, broken-link flags, and recorded fixtures."""

from __future__ import annotations

import json
from pathlib import Path

from atlas.graph import Graph, graph_from_dict
from atlas.models import Node
from atlas.util import scheme_mismatch

FIXTURES = Path(__file__).parent / "fixtures"


def _sample_graph() -> Graph:
    data = json.loads((FIXTURES / "sample_graph.json").read_text(encoding="utf-8"))
    return graph_from_dict(data)


def test_fixture_edges_app_to_server():
    g = _sample_graph()
    # app -> webmap -> layer -> service -> server
    uses = {n: g.uses(n) for n in g.nodes}
    assert "item|app1" in g.nodes
    assert "item|map1" in uses["item|app1"]
    assert "layer|https://sampleserver6.arcgisonline.com/arcgis/rest/services/Wildfire/FeatureServer/0" in uses["item|map1"] or any(
        t.startswith("layer|") or t.startswith("service|") for t in uses["item|map1"]
    )
    # every uses-edge target exists
    for e in g.edges:
        if e.type == "uses":
            assert e.source in g.nodes
            assert e.target in g.nodes


def test_http_https_mismatch_flagged():
    g = Graph()
    g.add_node(Node(id="a", type="app", name="App", url="https://example.com/arcgis/rest/services/X/MapServer"))
    g.add_node(Node(id="b", type="service", name="X", url="http://example.com/arcgis/rest/services/X/MapServer"))
    g.add_edge("a", "b")
    g.flag_scheme_mismatches()
    assert g.nodes["a"].broken
    assert g.nodes["b"].broken
    assert "HTTPS" in (g.nodes["a"].broken_reason or "")
    assert any(e.broken for e in g.edges)


def test_scheme_mismatch_helper():
    assert scheme_mismatch(
        "http://host/arcgis/rest/services/A/MapServer",
        "https://host/arcgis/rest/services/A/MapServer",
    )
    assert not scheme_mismatch(
        "https://host/arcgis/rest/services/A/MapServer",
        "https://host/arcgis/rest/services/A/MapServer",
    )


def test_deleted_item_edge_from_fixture():
    g = _sample_graph()
    missing = g.nodes["item|deaditem000000000000000000000001"]
    assert missing.broken
    assert "deleted" in (missing.broken_reason or "").lower()
    edge = next(e for e in g.edges if e.target == missing.id)
    assert edge.broken


def test_dead_service_url_from_fixture():
    g = _sample_graph()
    dead = next(n for n in g.nodes.values() if n.id.startswith("service|") and n.broken)
    assert "dead" in (dead.broken_reason or "").lower()
