"""Metadata completeness scoring, gap CSV, and required-field handling.

Required first-class fields (every item):
  - last_update  item modified date plus, when available, editingInfo.lastEditDate
  - data_owner   business / steward owner, distinct from the portal item owner
  - source       lineage: source system, database, or upstream service
  - purpose      why the data exists or its business use

These fields are scored, written to the gap CSV, and mapped into ArcGIS
metadata XML (see atlas.xmlmeta). Mapping follows the ArcGIS metadata format
and the ISO 19115 / 19139 correspondence documented by Esri.
"""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path
from typing import Iterable

from atlas.graph import Graph, graph_from_dict
from atlas.models import REQUIRED_METADATA, SCORE_FIELDS, Node
from atlas.util import load_json

PLACEHOLDER = re.compile(
    r"^\s*(none|n/?a|tbd|todo|unknown|required:|there is no description|"
    r"no description available|n\.a\.|null)\s*$",
    re.I,
)


def _present(value) -> bool:
    if value is None:
        return False
    if isinstance(value, list):
        return any(str(v).strip() for v in value)
    text = str(value).strip()
    if not text:
        return False
    if PLACEHOLDER.match(text):
        return False
    return True


def score_node(node: Node) -> None:
    missing: list[str] = []
    # last_update is present if either the item date or the data edit date is known
    if not (_present(node.last_update) or _present(node.last_update_item) or _present(node.last_update_data)):
        missing.append("last_update")
    if not _present(node.data_owner):
        missing.append("data_owner")
        node.data_owner_status = "missing"
    if not _present(node.source):
        missing.append("source")
    if not _present(node.purpose):
        missing.append("purpose")
    for field in (
        "summary", "description", "tags", "credits", "access_info",
        "license", "thumbnail", "owner", "segment",
    ):
        if not _present(getattr(node, field)):
            missing.append(field)
    node.missing_fields = missing
    node.completeness = round(100.0 * (len(SCORE_FIELDS) - len(missing)) / len(SCORE_FIELDS), 1)


def score_graph(graph: Graph) -> None:
    for node in graph.nodes.values():
        score_node(node)


GAP_COLUMNS = [
    "id", "type", "name", "url", "item_id", "segment",
    "last_update", "last_update_item", "last_update_data",
    "data_owner", "data_owner_status", "source", "purpose",
    "summary", "description", "tags", "credits", "access_info", "license",
    "owner", "thumbnail",
    "completeness", "missing_fields",
    "apply_row",
]


def write_gaps_csv(path: Path, graph: Graph) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    # include portal items and services; skip bare machines unless they have metadata interest
    rows = [
        n for n in graph.nodes.values()
        if n.type not in {"machine", "portal", "server"} or n.item_id
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=GAP_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for n in rows:
            rec = n.to_dict()
            rec["tags"] = "; ".join(n.tags or [])
            rec["missing_fields"] = "; ".join(n.missing_fields or [])
            rec["apply_row"] = ""
            w.writerow(rec)
    return path


def read_gaps_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def graph_from_path(path: Path) -> Graph:
    data = load_json(path)
    g = graph_from_dict(data)
    score_graph(g)
    return g


def field_label(name: str) -> str:
    return {
        "last_update": "Last update",
        "last_update_item": "Last update (item)",
        "last_update_data": "Last update (data)",
        "data_owner": "Data owner",
        "source": "Source",
        "purpose": "Purpose of data",
    }.get(name, name.replace("_", " ").title())
