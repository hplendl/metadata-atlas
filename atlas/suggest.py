"""Draft metadata suggestions. Always marked for human review; never auto-applied."""

from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path

from atlas.graph import Graph
from atlas.models import Node


def heuristic_purpose(node: Node, graph: Graph) -> str | None:
    layers = []
    for eid in graph.uses(node.id):
        dep = graph.nodes.get(eid)
        if dep and dep.type in {"layer", "service", "webmap"}:
            layers.append(dep.name)
    layer_bit = ""
    if layers:
        shown = ", ".join(layers[:5])
        if len(layers) > 5:
            shown += f" and {len(layers) - 5} more"
        layer_bit = f" It draws on {shown}."
    typ = node.type.replace("_", " ")
    seg = node.segment or "Shared"
    name = node.name or typ
    return (
        f"{name} is a {typ} in the {seg} segment, describing or serving this dataset "
        f"for operational use.{layer_bit}"
    ).strip()


def heuristic_source(node: Node, graph: Graph) -> str | None:
    if node.source:
        return node.source
    urls = []
    for eid in graph.uses(node.id):
        dep = graph.nodes.get(eid)
        if dep and dep.url and "/rest/services/" in (dep.url or ""):
            urls.append(dep.url)
        elif dep and dep.type in {"datastore", "service"}:
            urls.append(dep.url or dep.name)
    if urls:
        return "; ".join(dict.fromkeys(urls))
    return node.url


def heuristic_tags(node: Node) -> list[str]:
    parts = re.split(r"[^\w]+", node.name or "")
    tags = [p.lower() for p in parts if len(p) > 2]
    if node.segment and node.segment not in tags:
        tags.append(node.segment)
    if node.type:
        tags.append(node.type.replace("_", " "))
    # unique, keep order
    seen = set()
    out = []
    for t in tags:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out[:12]


def heuristic_summary(node: Node) -> str | None:
    if node.summary:
        return node.summary
    typ = node.type.replace("_", " ")
    return f"{node.name} ({typ})"


def suggest_node(node: Node, graph: Graph) -> dict[str, str]:
    """Return suggested fields. Every value is a draft pending review."""
    out: dict[str, str] = {}
    if not node.purpose:
        purpose = heuristic_purpose(node, graph)
        if purpose:
            out["purpose"] = purpose
    if not node.source:
        source = heuristic_source(node, graph)
        if source:
            out["source"] = source
    if not node.summary:
        summary = heuristic_summary(node)
        if summary:
            out["summary"] = summary
    if not node.tags:
        tags = heuristic_tags(node)
        if tags:
            out["tags"] = "; ".join(tags)
    if not node.data_owner and node.owner:
        out["data_owner"] = node.owner
        out["data_owner_status"] = "defaulted_needs_confirmation"
    return out


def maybe_llm_refine(drafts: list[dict], nodes: dict) -> list[dict]:
    key = os.environ.get("ATLAS_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not key:
        return drafts
    url = os.environ.get("ATLAS_LLM_URL") or "https://api.openai.com/v1/chat/completions"
    model = os.environ.get("ATLAS_LLM_MODEL") or "gpt-4o-mini"
    try:
        import requests
    except ImportError:
        return drafts
    # Keep the prompt small: only the first 25 items needing a purpose.
    payload_items = []
    for row in drafts[:25]:
        nid = row.get("id")
        node = nodes.get(nid)
        if not node:
            continue
        payload_items.append({
            "id": nid,
            "name": node.name,
            "type": node.type,
            "segment": node.segment,
            "layers": row.get("suggested_purpose"),
        })
    prompt = (
        "Draft a one-sentence business purpose for each GIS item. "
        "Return a JSON array of {id, purpose} objects only. "
        "Do not invent systems or owners. Items:\n"
        + json.dumps(payload_items)
    )
    try:
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": "You write short GIS metadata purpose statements."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
            },
            timeout=60,
        )
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        match = re.search(r"\[.*\]", text, re.S)
        if not match:
            return drafts
        updates = {row["id"]: row.get("purpose") for row in json.loads(match.group(0)) if "id" in row}
        for row in drafts:
            if row.get("id") in updates and updates[row["id"]]:
                row["suggested_purpose"] = updates[row["id"]]
                row["suggestion_origin"] = "llm_draft_needs_review"
    except Exception:
        # Fall back silently to heuristics; suggestions remain review-only.
        return drafts
    return drafts


def write_suggestions(path: Path, graph: Graph) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for node in graph.nodes.values():
        if node.type in {"machine", "portal"}:
            continue
        draft = suggest_node(node, graph)
        if not draft:
            continue
        rows.append({
            "id": node.id,
            "type": node.type,
            "name": node.name,
            "url": node.url or "",
            "item_id": node.item_id or "",
            "suggested_purpose": draft.get("purpose", ""),
            "suggested_source": draft.get("source", ""),
            "suggested_summary": draft.get("summary", ""),
            "suggested_tags": draft.get("tags", ""),
            "suggested_data_owner": draft.get("data_owner", ""),
            "data_owner_status": draft.get("data_owner_status", node.data_owner_status or ""),
            "suggestion_origin": "heuristic_needs_review",
            "review_status": "needs_review",
            "apply_row": "",
        })
    maybe_llm_refine(rows, graph.nodes)
    fieldnames = [
        "id", "type", "name", "url", "item_id",
        "suggested_purpose", "suggested_source", "suggested_summary", "suggested_tags",
        "suggested_data_owner", "data_owner_status",
        "suggestion_origin", "review_status", "apply_row",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for row in rows:
            w.writerow(row)
    return path
