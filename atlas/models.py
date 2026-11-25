"""Catalog node and edge records."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


REQUIRED_METADATA = ("last_update", "data_owner", "source", "purpose")
STANDARD_METADATA = (
    "summary",
    "description",
    "tags",
    "credits",
    "access_info",
    "license",
    "thumbnail",
    "owner",
    "segment",
)
SCORE_FIELDS = REQUIRED_METADATA + STANDARD_METADATA


@dataclass
class Node:
    id: str
    type: str
    name: str
    url: str | None = None
    item_id: str | None = None
    owner: str | None = None
    group: str | None = None
    segment: str = "Shared"
    version: str | None = None
    product: str | None = None
    summary: str | None = None
    description: str | None = None
    tags: list[str] = field(default_factory=list)
    credits: str | None = None
    access_info: str | None = None
    license: str | None = None
    thumbnail: str | None = None
    last_update_item: str | None = None
    last_update_data: str | None = None
    last_update: str | None = None
    data_owner: str | None = None
    data_owner_status: str | None = None  # confirmed | defaulted_needs_confirmation | missing
    source: str | None = None
    purpose: str | None = None
    completeness: float | None = None
    missing_fields: list[str] = field(default_factory=list)
    eol: str | None = None
    eol_status: str | None = None
    eol_source: str | None = None
    earliest_eol: str | None = None
    earliest_eol_node: str | None = None
    earliest_eol_name: str | None = None
    lifecycle_alerts: list[str] = field(default_factory=list)
    pairing_flags: list[str] = field(default_factory=list)
    broken: bool = False
    broken_reason: str | None = None
    environment: str | None = None
    extras: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Edge:
    source: str
    target: str
    type: str = "uses"
    evidence: str | None = None
    broken: bool = False
    broken_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def node_id(*parts: str) -> str:
    return "|".join(p.strip() for p in parts if p and str(p).strip())
