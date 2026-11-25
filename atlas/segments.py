"""Assign a segment tag from configurable keyword and folder rules."""

from __future__ import annotations

from typing import Iterable


DEFAULT_SEGMENT = "Shared"
VALID = ("ElecDist", "ElecTrans", "GasDist", "GasTrans", "Fiber", "Shared")


def _haystack(*parts: str | None, folders: Iterable[str] | None = None, tags: Iterable[str] | None = None) -> str:
    bits = [p for p in parts if p]
    if folders:
        bits.extend(folders)
    if tags:
        bits.extend(tags)
    return " ".join(str(b) for b in bits).lower()


def assign_segment(
    rules: dict,
    *,
    name: str | None = None,
    url: str | None = None,
    folder: str | None = None,
    tags: Iterable[str] | None = None,
    summary: str | None = None,
    description: str | None = None,
    owner: str | None = None,
) -> str:
    folders = []
    if folder:
        folders.append(folder)
    if url:
        # use path segments as additional folder-like tokens
        folders.extend([p for p in url.replace("\\", "/").split("/") if p])
    text = _haystack(name, url, summary, description, owner, folders=folders, tags=tags)
    default = DEFAULT_SEGMENT
    # Prefer more specific rules: first match in a stable, non-Shared order.
    order = [k for k in ("ElecDist", "ElecTrans", "GasDist", "GasTrans", "Fiber", "Shared") if k in (rules or {})]
    for extra in (rules or {}):
        if extra not in order:
            order.append(extra)
    for key in order:
        rule = rules[key] or {}
        if rule.get("default"):
            default = key
        kws = [str(k).lower() for k in (rule.get("keywords") or []) if k]
        flds = [str(k).lower() for k in (rule.get("folders") or []) if k]
        if any(kw and kw in text for kw in kws):
            return key
        folder_text = " ".join(folders).lower()
        if any(fd and fd.lower() in folder_text for fd in flds):
            return key
    return default
