"""Required metadata fields, scoring, and ArcGIS metadata XML."""

from __future__ import annotations

from atlas.metadata import score_node
from atlas.models import Node
from atlas.xmlmeta import build_metadata_xml, parse_metadata


def test_missing_required_fields_counted():
    node = Node(id="x", type="webmap", name="Feeders", owner="jsmith", segment="ElecDist")
    score_node(node)
    for field in ("last_update", "data_owner", "source", "purpose"):
        assert field in node.missing_fields
    # owner and segment are present, so score is not zero
    assert node.completeness < 100
    assert node.completeness > 0


def test_required_fields_present_not_listed_missing():
    node = Node(
        id="x",
        type="webmap",
        name="Feeders",
        owner="jsmith",
        segment="ElecDist",
        last_update="2026-01-15",
        last_update_item="2026-01-10",
        last_update_data="2026-01-15",
        data_owner="Electric Distribution Operations",
        data_owner_status="confirmed",
        source="https://example.com/arcgis/rest/services/ElecDist/Feeders/FeatureServer",
        purpose="Shows electric distribution feeders for outage response.",
        summary="Feeder map",
        description="Detailed feeder map",
        tags=["electric", "feeder"],
        credits="GIS",
        access_info="Internal",
        license="Internal use",
        thumbnail="https://example.com/thumb.png",
    )
    score_node(node)
    assert "last_update" not in node.missing_fields
    assert "data_owner" not in node.missing_fields
    assert "source" not in node.missing_fields
    assert "purpose" not in node.missing_fields
    assert node.completeness == 100.0


def test_placeholder_treated_as_missing():
    node = Node(id="x", type="item", name="X", purpose="n/a", source="TBD", last_update="2026-01-01", data_owner="none")
    score_node(node)
    assert "purpose" in node.missing_fields
    assert "source" in node.missing_fields
    assert "data_owner" in node.missing_fields


def test_metadata_xml_contains_required_fields():
    xml = build_metadata_xml(
        {
            "purpose": "Circuit tracing for electric distribution.",
            "source": "enterprise geodatabase ELECDIST",
            "data_owner": "Electric Distribution Operations",
            "last_update": "2026-11-01",
            "last_update_item": "2026-10-01",
            "last_update_data": "2026-11-01",
            "description": "Primary and secondary conductors.",
            "tags": "electric; distribution; feeder",
        },
        title="Distribution Conductors",
    )
    assert "<?xml" in xml
    assert "idPurp" in xml
    assert "Circuit tracing for electric distribution." in xml
    assert "dataLineage" in xml
    assert "enterprise geodatabase ELECDIST" in xml
    assert "Electric Distribution Operations" in xml
    assert 'RoleCd value="003"' in xml
    assert "reviseDate" in xml
    assert "2026-11-01" in xml
    assert "mdDateSt" in xml
    root = parse_metadata(xml)
    assert root.find(".//idPurp").text.startswith("Circuit")
    assert root.find(".//dataLineage/statement").text.startswith("enterprise")
    assert root.find(".//idPoC/rpIndName").text == "Electric Distribution Operations"


def test_apply_plan_diff_and_dry_run(tmp_path):
    from atlas.apply import format_diff, plan_updates

    csv_path = tmp_path / "gaps.csv"
    csv_path.write_text(
        "id,item_id,name,owner,purpose,source,data_owner,summary,apply_row\n"
        "item|abc,abc,Feeders,jsmith,Outage response,EGDB.ELECDIST,Ops,Feeder map,yes\n",
        encoding="utf-8",
    )
    plans = plan_updates(csv_path, current={"item|abc": {"purpose": ""}})
    assert len(plans) == 1
    assert "purpose" in plans[0]["changes"]
    text = format_diff(plans)
    assert "Dry run" in text
    assert "Outage response" in text
