"""Match catalog nodes to the official EOL catalog and roll dates up the graph."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from atlas.models import Edge, Node
from atlas.util import date_le, earliest, parse_date, repo_root, today


CURRENT_VERSION_MAP = {
    # ArcGIS Server REST currentVersion floats -> product versions
    "10.91": "10.9.1",
    "10.9": "10.9",
    "10.81": "10.8.1",
    "10.8": "10.8",
    "10.71": "10.7.1",
    "11.0": "11.0",
    "11.1": "11.1",
    "11.2": "11.2",
    "11.3": "11.3",
    "11.4": "11.4",
    "11.5": "11.5",
    "12.0": "12.0",
    "12.1": "12.1",
    "12.2": "12.2",
}


def load_lifecycle(path: Path | None = None) -> dict[str, Any]:
    path = path or (repo_root() / "data" / "lifecycle.yaml")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_requirements(path: Path | None = None) -> dict[str, Any]:
    path = path or (repo_root() / "data" / "enterprise_requirements.yaml")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _products(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out = {}
    for prod in catalog.get("products") or []:
        out[prod["id"]] = prod
    aliases = catalog.get("aliases") or {}
    for alias, target in aliases.items():
        if target in out:
            out[alias] = out[target]
    return out


def _version_index(prod: dict[str, Any]) -> dict[str, dict[str, Any]]:
    idx = {}
    for row in prod.get("versions") or []:
        ver = str(row.get("version"))
        idx[ver.lower()] = row
        # also index major.minor for 3.7.1 -> 3.7 and 10.8.2 -> 10.8
        parts = ver.split(".")
        if len(parts) >= 2:
            idx.setdefault(".".join(parts[:2]).lower(), row)
    return idx


def normalize_server_version(value: Any) -> str | None:
    if value in (None, ""):
        return None
    raw = str(value).strip()
    if raw in CURRENT_VERSION_MAP:
        return CURRENT_VERSION_MAP[raw]
    # currentVersion sometimes arrives as a float 10.91
    try:
        num = float(raw)
        key = str(num)
        if key.endswith(".0"):
            key = key[:-2]
        # 10.91 -> try map; 11.3 stays 11.3
        if key in CURRENT_VERSION_MAP:
            return CURRENT_VERSION_MAP[key]
        # 10.91 formatted from float may already be "10.91"
        compact = f"{num:.2f}".rstrip("0").rstrip(".")
        if compact in CURRENT_VERSION_MAP:
            return CURRENT_VERSION_MAP[compact]
        return compact
    except ValueError:
        return raw


def match_version(catalog: dict[str, Any], product_id: str, version: str | None) -> dict[str, Any] | None:
    if not product_id or not version:
        return None
    products = _products(catalog)
    prod = products.get(product_id)
    if not prod:
        return None
    idx = _version_index(prod)
    ver = str(version).strip()
    for candidate in (ver, normalize_server_version(ver) or ver):
        row = idx.get(candidate.lower())
        if row:
            return {**row, "product_id": prod.get("id", product_id), "product_name": prod.get("name")}
        # prefix match: "19.3" -> "19c" or "19"; "2019 Standard" -> "2019"
        low = candidate.lower()
        for key, row in idx.items():
            if low == key or low.startswith(key + ".") or low.startswith(key + " ") or key.startswith(low + "."):
                return {**row, "product_id": prod.get("id", product_id), "product_name": prod.get("name")}
        # digits-only compare for "Windows Server 2016"
        digits = re.search(r"(20\d{2}|19c|18c|12c|\d+\.\d+(?:\.\d+)?)", low)
        if digits:
            token = digits.group(1)
            row = idx.get(token) or idx.get(token.lower())
            if row:
                return {**row, "product_id": prod.get("id", product_id), "product_name": prod.get("name")}
    return None


def apply_match(node: Node, catalog: dict[str, Any]) -> None:
    if not node.product or not node.version:
        return
    row = match_version(catalog, node.product, node.version)
    if not row:
        return
    node.eol = row.get("eol")
    node.eol_status = row.get("status") or "unverified"
    node.eol_source = row.get("source_url")
    if not node.eol and node.eol_status != "unverified":
        node.eol_status = row.get("status") or "unverified"
    _annotate_alerts(node)


def _annotate_alerts(node: Node, as_of: str | None = None) -> None:
    as_of = as_of or today()
    date = node.earliest_eol or node.eol
    if not date:
        return
    if date_le(date, as_of):
        node.lifecycle_alerts.append(f"Retired or past end of support on {date}")
        return
    # 90 days and 365 days windows
    from datetime import timedelta

    now = parse_date(as_of)
    target = parse_date(date)
    if not now or not target:
        return
    days = (target - now).days
    if days <= 90:
        node.lifecycle_alerts.append(f"End of support in {days} days ({date})")
    elif days <= 365:
        node.lifecycle_alerts.append(f"End of support within 12 months ({date})")


def rollup(nodes: dict[str, Node], edges: list[Edge], catalog: dict[str, Any] | None = None) -> None:
    """Set earliest_eol on each node as min(self, all transitive 'uses' targets)."""
    if catalog:
        for n in nodes.values():
            apply_match(n, catalog)
            n.lifecycle_alerts = []  # recompute after rollup

    outgoing: dict[str, list[str]] = {nid: [] for nid in nodes}
    for e in edges:
        if e.type == "uses" and e.source in nodes and e.target in nodes:
            outgoing[e.source].append(e.target)

    memo: dict[str, tuple[str | None, str | None]] = {}
    visiting: set[str] = set()

    def walk(nid: str) -> tuple[str | None, str | None]:
        if nid in memo:
            return memo[nid]
        if nid in visiting:
            node = nodes[nid]
            return node.eol, nid if node.eol else None
        visiting.add(nid)
        node = nodes[nid]
        best = node.eol
        best_from = nid if node.eol else None
        for dep in outgoing.get(nid, []):
            d_date, d_from = walk(dep)
            if d_date and (best is None or earliest(best, d_date) == d_date):
                if best != d_date or best_from is None:
                    best, best_from = d_date, d_from or dep
        visiting.remove(nid)
        memo[nid] = (best, best_from)
        return memo[nid]

    for nid in nodes:
        date, src = walk(nid)
        node = nodes[nid]
        node.earliest_eol = date
        node.earliest_eol_node = src
        if src and src in nodes:
            node.earliest_eol_name = nodes[src].name
        node.lifecycle_alerts = []
        _annotate_alerts(node)


def _norm_os(value: str) -> str | None:
    if not value:
        return None
    m = re.search(r"(2025|2022|2019|2016|2012\s*R2|2012)", value, re.I)
    if not m:
        return None
    token = m.group(1).upper().replace("  ", " ")
    if "R2" in token.upper() or "r2" in m.group(1).lower():
        return "2012 R2"
    return m.group(1).replace("R2", "").strip() if False else (
        "2012 R2" if "r2" in m.group(1).lower() else m.group(1)
    )


def _norm_db_version(value: str, family: str) -> str | None:
    if not value:
        return None
    if family == "sql_server":
        m = re.search(r"(2025|2022|2019|2017|2016|2014)", value)
        return m.group(1) if m else None
    if family == "postgresql":
        m = re.search(r"(\d{1,2})(?:\.\d+)?", value)
        return m.group(1) if m else None
    if family == "oracle":
        if re.search(r"19", value):
            return "19c"
        if re.search(r"18", value):
            return "18c"
        if re.search(r"12c?\s*r2|12\.2", value, re.I):
            return "12c R2"
        if re.search(r"12c?\s*r1|12\.1", value, re.I):
            return "12c R1"
    if family == "sap_hana":
        if re.search(r"\b2(\.0)?", value):
            return "2.0"
        if re.search(r"\b1(\.0)?", value):
            return "1.0"
    return None


def flag_pairings(nodes: dict[str, Node], edges: list[Edge], requirements: dict[str, Any]) -> list[dict[str, Any]]:
    """Flag Enterprise + OS / database combinations not listed as supported."""
    releases = {str(r["version"]): r for r in (requirements.get("releases") or [])}
    outgoing: dict[str, list[str]] = {nid: [] for nid in nodes}
    for e in edges:
        if e.type == "uses" and e.source in nodes and e.target in nodes:
            outgoing[e.source].append(e.target)

    flags: list[dict[str, Any]] = []

    def deps(nid: str) -> list[Node]:
        seen: set[str] = set()
        stack = list(outgoing.get(nid, []))
        out: list[Node] = []
        while stack:
            cur = stack.pop()
            if cur in seen or cur not in nodes:
                continue
            seen.add(cur)
            out.append(nodes[cur])
            stack.extend(outgoing.get(cur, []))
        return out

    for node in nodes.values():
        if node.product not in {"arcgis-enterprise", "arcgis-server", "portal-for-arcgis"}:
            continue
        ver = normalize_server_version(node.version) or node.version
        rel = releases.get(str(ver) if ver else "")
        if not rel:
            continue
        for dep in deps(node.id) + [node]:
            if dep.product == "windows-server" or dep.type in {"machine", "os"}:
                osver = _norm_os(dep.version or dep.name or "")
                allowed = (rel.get("os") or {}).get("windows_server")
                if osver and allowed and osver not in allowed:
                    msg = (
                        f"ArcGIS Enterprise {ver} does not list Windows Server {osver} "
                        f"as a supported operating system."
                    )
                    rec = {
                        "node": node.id,
                        "dependency": dep.id,
                        "kind": "unsupported_os",
                        "message": msg,
                        "source_urls": rel.get("source_urls") or [],
                    }
                    flags.append(rec)
                    node.pairing_flags.append(msg)
                    dep.pairing_flags.append(msg)
            family_map = {
                "sql-server": "sql_server",
                "postgresql": "postgresql",
                "oracle-database": "oracle",
                "sap-hana": "sap_hana",
            }
            fam = family_map.get(dep.product or "")
            if fam:
                dbver = _norm_db_version(dep.version or dep.name or "", fam)
                allowed = (rel.get("databases") or {}).get(fam)
                if dbver and allowed and dbver not in allowed:
                    msg = (
                        f"ArcGIS Enterprise {ver} does not list {dep.product} {dbver} "
                        f"as a supported database."
                    )
                    rec = {
                        "node": node.id,
                        "dependency": dep.id,
                        "kind": "unsupported_database",
                        "message": msg,
                        "source_urls": rel.get("source_urls") or [],
                    }
                    flags.append(rec)
                    node.pairing_flags.append(msg)
                    dep.pairing_flags.append(msg)
            if dep.product == "dotnet" and (rel.get("runtimes") or {}).get("dotnet_framework"):
                # .NET (Core) is distinct from .NET Framework required by older Enterprise.
                # Flag only when we have an explicit requirement list for 'dotnet' (none today).
                pass
    return flags
