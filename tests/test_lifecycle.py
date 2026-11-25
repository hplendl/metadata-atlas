"""Lifecycle matching, earliest-EOL rollup, and unsupported pairings."""

from __future__ import annotations

from atlas.lifecycle import flag_pairings, load_lifecycle, load_requirements, match_version, normalize_server_version, rollup
from atlas.models import Edge, Node


def test_normalize_current_version():
    assert normalize_server_version("10.91") == "10.9.1"
    assert normalize_server_version(10.91) == "10.9.1"
    assert normalize_server_version("11.5") == "11.5"
    assert normalize_server_version("12.1") == "12.1"


def test_enterprise_1091_date_is_verified():
    catalog = load_lifecycle()
    row = match_version(catalog, "arcgis-enterprise", "10.9.1")
    assert row is not None
    assert row["eol"] == "2027-12-01"
    assert row["status"] == "verified"
    # Portal / Server share the Enterprise life cycle
    assert match_version(catalog, "portal-for-arcgis", "10.9.1")["eol"] == "2027-12-01"
    assert match_version(catalog, "arcgis-server", "10.91")["eol"] == "2027-12-01"


def test_arcmap_retired_march_2026():
    catalog = load_lifecycle()
    row = match_version(catalog, "arcmap", "10.8")
    assert row["eol"] == "2026-03-01"
    assert row["status"] == "verified"


def test_derived_enterprise_121_not_claimed_verified():
    catalog = load_lifecycle()
    row = match_version(catalog, "arcgis-enterprise", "12.1")
    assert row["status"] == "derived"
    assert row["eol"] == "2029-11-17"


def test_rollup_earliest_eol_walks_chain():
    catalog = load_lifecycle()
    app = Node(id="app", type="app", name="Outage Viewer")
    webmap = Node(id="map", type="webmap", name="Outage Map")
    svc = Node(id="svc", type="service", name="Server", product="arcgis-enterprise", version="10.9.1")
    osn = Node(id="os", type="machine", name="gis-01", product="windows-server", version="2016")
    nodes = {n.id: n for n in (app, webmap, svc, osn)}
    edges = [
        Edge("app", "map"),
        Edge("map", "svc"),
        Edge("svc", "os"),
    ]
    rollup(nodes, edges, catalog)
    # Windows Server 2016 extended end (2027-01-13) is earlier than Enterprise 10.9.1 (2027-12-01)
    assert nodes["os"].eol == "2027-01-13"
    assert nodes["app"].earliest_eol == "2027-01-13"
    assert nodes["app"].earliest_eol_node == "os"
    assert nodes["svc"].earliest_eol == "2027-01-13"
    assert nodes["os"].eol_status == "verified"


def test_unsupported_os_pairing_1091_and_server_2025():
    catalog = load_lifecycle()
    reqs = load_requirements()
    ent = Node(id="ent", type="server", name="GIS Server", product="arcgis-enterprise", version="10.9.1")
    osn = Node(id="os", type="machine", name="host", product="windows-server", version="2025")
    nodes = {"ent": ent, "os": osn}
    edges = [Edge("ent", "os")]
    rollup(nodes, edges, catalog)
    flags = flag_pairings(nodes, edges, reqs)
    assert flags, "expected an unsupported pairing flag"
    assert any("2025" in f["message"] and "10.9.1" in f["message"] for f in flags)


def test_supported_pairing_not_flagged():
    reqs = load_requirements()
    ent = Node(id="ent", type="server", name="GIS Server", product="arcgis-enterprise", version="10.9.1")
    osn = Node(id="os", type="machine", name="host", product="windows-server", version="2019")
    flags = flag_pairings({"ent": ent, "os": osn}, [Edge("ent", "os")], reqs)
    assert flags == []
