"""Write reviewed metadata back to Portal items. Dry-run unless --apply is set."""

from __future__ import annotations

from typing import Any

from atlas.client import AtlasClient, portal_rest
from atlas.metadata import read_gaps_csv
from atlas.xmlmeta import build_metadata_xml


EDITABLE = (
    "last_update", "data_owner", "source", "purpose",
    "summary", "description", "tags", "credits", "access_info", "license",
)


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "y", "yes", "true", "apply"}


def plan_updates(csv_path, current: dict[str, dict[str, str]] | None = None) -> list[dict[str, Any]]:
    """Build a per-row diff. current is optional existing values keyed by id."""
    current = current or {}
    plans = []
    for row in read_gaps_csv(csv_path):
        if "apply_row" in row and row.get("apply_row") not in (None, "") and not _truthy(row.get("apply_row")):
            continue
        nid = row.get("id") or ""
        item_id = row.get("item_id") or ""
        changes = {}
        before = current.get(nid) or current.get(item_id) or {}
        for field in EDITABLE:
            new = (row.get(field) or "").strip()
            old = (before.get(field) or "").strip()
            if new and new != old:
                changes[field] = {"from": old or None, "to": new}
        if not changes and not item_id:
            continue
        if not changes:
            # still skip empty diffs
            continue
        plans.append({
            "id": nid,
            "item_id": item_id,
            "name": row.get("name"),
            "owner": row.get("owner"),
            "changes": changes,
            "row": row,
        })
    return plans


def format_diff(plans: list[dict[str, Any]]) -> str:
    if not plans:
        return "No metadata changes to apply."
    lines = [f"{len(plans)} item(s) would be updated:\n"]
    for plan in plans:
        lines.append(f"- {plan.get('name') or plan['id']} ({plan.get('item_id') or 'no item id'})")
        for field, ch in plan["changes"].items():
            lines.append(f"    {field}: {ch['from']!r} -> {ch['to']!r}")
    lines.append("\nDry run only. Re-run with --apply to write these values to item info and metadata XML.")
    return "\n".join(lines)


def _item_payload(plan: dict[str, Any]) -> dict[str, Any]:
    row = plan["row"]
    changes = plan["changes"]
    payload: dict[str, Any] = {"f": "json"}
    if "summary" in changes:
        payload["snippet"] = changes["summary"]["to"]
    if "description" in changes:
        payload["description"] = changes["description"]["to"]
    if "tags" in changes:
        payload["tags"] = changes["tags"]["to"]
    if "credits" in changes or "access_info" in changes:
        payload["accessInformation"] = (changes.get("credits") or changes.get("access_info"))["to"]
    if "license" in changes:
        payload["licenseInfo"] = changes["license"]["to"]
    return payload


def apply_updates(plans: list[dict[str, Any]], client: AtlasClient, portal: str, *, write: bool) -> list[dict[str, Any]]:
    results = []
    if not write:
        return [{"id": p["id"], "status": "dry-run", "changes": p["changes"]} for p in plans]
    rest = portal_rest(portal)
    for plan in plans:
        item_id = plan.get("item_id")
        owner = plan.get("owner") or plan["row"].get("owner")
        if not item_id or not owner:
            results.append({"id": plan["id"], "status": "skipped", "reason": "missing item_id or owner (cannot form update URL)"})
            continue
        payload = _item_payload(plan)
        update_url = f"{rest}/content/users/{owner}/items/{item_id}/update"
        info = client.post(update_url, payload)
        # metadata XML with required fields
        fields = {k: plan["row"].get(k) for k in (
            "last_update", "last_update_item", "last_update_data",
            "data_owner", "source", "purpose", "summary", "description",
            "tags", "credits", "access_info", "license",
        )}
        existing = None
        meta_get = client.get(f"{rest}/content/items/{item_id}/info/metadata/metadata.xml")
        if isinstance(meta_get, dict) and meta_get.get("_raw"):
            existing = meta_get["_raw"]
        xml = build_metadata_xml(fields, title=plan.get("name"), existing=existing)
        meta_url = f"{rest}/content/users/{owner}/items/{item_id}/updateMetadata"
        files = {"metadata": ("metadata.xml", xml.encode("utf-8"), "text/xml")}
        meta = client.post(meta_url, {"f": "json"}, files=files)
        ok = not (isinstance(info, dict) and info.get("_error")) and not (isinstance(meta, dict) and meta.get("_error"))
        results.append({
            "id": plan["id"],
            "item_id": item_id,
            "status": "applied" if ok else "error",
            "item_update": info,
            "metadata_update": meta,
        })
    return results
