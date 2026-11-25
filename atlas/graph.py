"""Build a dependency graph, flag broken links, and emit JSON / CSV tables."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from atlas.lifecycle import flag_pairings, load_lifecycle, load_requirements, rollup
from atlas.models import Edge, Node, SCORE_FIELDS
from atlas.util import dump_json, now_iso, scheme_mismatch


class Graph:
    def __init__(self, environment: str | None = None) -> None:
        self.environment = environment
        self.nodes: dict[str, Node] = {}
        self.edges: list[Edge] = []
        self._edge_keys: set[tuple[str, str, str]] = set()
        self.warnings: list[str] = []
        self.pairing_flags: list[dict] = []

    def add_node(self, node: Node) -> Node:
        if node.id in self.nodes:
            existing = self.nodes[node.id]
            # fill empty fields from the new record
            for field in existing.__dataclass_fields__:
                if field in {"id", "extras", "tags", "missing_fields", "lifecycle_alerts", "pairing_flags"}:
                    continue
                cur = getattr(existing, field)
                new = getattr(node, field)
                if (cur in (None, "", [], "Shared") or cur is False) and new not in (None, "", []):
                    setattr(existing, field, new)
            if node.tags:
                existing.tags = list(dict.fromkeys([*existing.tags, *node.tags]))
            existing.extras.update(node.extras or {})
            if node.broken:
                existing.broken = True
                existing.broken_reason = existing.broken_reason or node.broken_reason
            return existing
        self.nodes[node.id] = node
        return node

    def add_edge(self, source: str, target: str, type: str = "uses", evidence: str | None = None,
                 broken: bool = False, broken_reason: str | None = None) -> Edge | None:
        if not source or not target or source == target:
            return None
        key = (source, target, type)
        if key in self._edge_keys:
            return None
        self._edge_keys.add(key)
        edge = Edge(source=source, target=target, type=type, evidence=evidence,
                    broken=broken, broken_reason=broken_reason)
        self.edges.append(edge)
        return edge

    def uses(self, nid: str) -> list[str]:
        return [e.target for e in self.edges if e.source == nid and e.type == "uses"]

    def used_by(self, nid: str) -> list[str]:
        return [e.source for e in self.edges if e.target == nid and e.type == "uses"]

    def flag_scheme_mismatches(self) -> None:
        by_stripped: dict[str, list[Node]] = {}
        from atlas.util import normalize_url

        for node in self.nodes.values():
            if not node.url:
                continue
            key = normalize_url(node.url, keep_scheme=False)
            by_stripped.setdefault(key, []).append(node)
        for group in by_stripped.values():
            schemes = { (n.url or "").split(":", 1)[0].lower() for n in group if n.url }
            if len(schemes) > 1:
                reason = "HTTP vs HTTPS mismatch for the same host and path"
                for n in group:
                    n.broken = True
                    n.broken_reason = n.broken_reason or reason
                # also mark edges between mixed-scheme references
                ids = {n.id for n in group}
                for e in self.edges:
                    if e.source in ids or e.target in ids:
                        src = self.nodes.get(e.source)
                        tgt = self.nodes.get(e.target)
                        if src and tgt and src.url and tgt.url and scheme_mismatch(src.url, tgt.url):
                            e.broken = True
                            e.broken_reason = reason

    def finalize(self, lifecycle_path: Path | None = None, requirements_path: Path | None = None) -> None:
        self.flag_scheme_mismatches()
        catalog = load_lifecycle(lifecycle_path)
        reqs = load_requirements(requirements_path)
        rollup(self.nodes, self.edges, catalog)
        self.pairing_flags = flag_pairings(self.nodes, self.edges, reqs)

    def to_dict(self) -> dict:
        return {
            "generated": now_iso(),
            "environment": self.environment,
            "nodes": [n.to_dict() for n in self.nodes.values()],
            "edges": [e.to_dict() for e in self.edges],
            "pairing_flags": self.pairing_flags,
            "warnings": self.warnings,
            "stats": self.stats(),
        }

    def stats(self) -> dict:
        types: dict[str, int] = {}
        for n in self.nodes.values():
            types[n.type] = types.get(n.type, 0) + 1
        return {
            "nodes": len(self.nodes),
            "edges": len(self.edges),
            "broken_nodes": sum(1 for n in self.nodes.values() if n.broken),
            "broken_edges": sum(1 for e in self.edges if e.broken),
            "pairing_flags": len(self.pairing_flags),
            "types": types,
            "missing_required": sum(
                1 for n in self.nodes.values() if any(f in (n.missing_fields or []) for f in ("last_update", "data_owner", "source", "purpose"))
            ),
        }

    def write(self, out_dir: Path) -> dict[str, Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        graph_path = out_dir / "graph.json"
        dump_json(graph_path, self.to_dict())
        nodes_path = out_dir / "nodes.csv"
        edges_path = out_dir / "edges.csv"
        write_nodes_csv(nodes_path, self.nodes.values())
        write_edges_csv(edges_path, self.edges, self.nodes)
        return {"graph": graph_path, "nodes": nodes_path, "edges": edges_path}


def write_nodes_csv(path: Path, nodes: Iterable[Node]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(nodes)
    fieldnames = [
        "id", "type", "name", "url", "item_id", "segment", "owner", "group",
        "product", "version",
        "last_update", "last_update_item", "last_update_data",
        "data_owner", "data_owner_status", "source", "purpose",
        "summary", "description", "tags", "credits", "access_info", "license",
        "thumbnail", "completeness", "missing_fields",
        "eol", "eol_status", "earliest_eol", "earliest_eol_node", "earliest_eol_name",
        "lifecycle_alerts", "pairing_flags", "broken", "broken_reason",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for n in rows:
            row = n.to_dict()
            for key in ("tags", "missing_fields", "lifecycle_alerts", "pairing_flags"):
                val = row.get(key)
                if isinstance(val, list):
                    row[key] = "; ".join(str(x) for x in val)
            w.writerow(row)


def write_edges_csv(path: Path, edges: Iterable[Edge], nodes: dict[str, Node] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "source", "source_name", "source_type", "target", "target_name", "target_type",
        "type", "evidence", "broken", "broken_reason",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for e in edges:
            src = nodes.get(e.source) if nodes else None
            tgt = nodes.get(e.target) if nodes else None
            w.writerow({
                "source": e.source,
                "source_name": src.name if src else "",
                "source_type": src.type if src else "",
                "target": e.target,
                "target_name": tgt.name if tgt else "",
                "target_type": tgt.type if tgt else "",
                "type": e.type,
                "evidence": e.evidence or "",
                "broken": e.broken,
                "broken_reason": e.broken_reason or "",
            })


def graph_from_dict(data: dict) -> Graph:
    g = Graph(environment=data.get("environment"))
    for rec in data.get("nodes") or []:
        rec = dict(rec)
        rec.pop("extras", None) if not isinstance(rec.get("extras"), dict) else rec
        known = {f for f in Node.__dataclass_fields__}
        trimmed = {k: v for k, v in rec.items() if k in known}
        g.add_node(Node(**trimmed))
    for rec in data.get("edges") or []:
        g.add_edge(
            rec["source"], rec["target"], rec.get("type") or "uses",
            evidence=rec.get("evidence"), broken=bool(rec.get("broken")),
            broken_reason=rec.get("broken_reason"),
        )
    g.pairing_flags = data.get("pairing_flags") or []
    g.warnings = data.get("warnings") or []
    return g
