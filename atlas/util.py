"""Shared helpers."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

EPOCH_MS_MIN = 10**11  # distinguish ms from seconds

ITEM_ID_RE = re.compile(r"^[0-9a-f]{32}$", re.I)
SERVICE_RE = re.compile(
    r"(?P<root>https?://[^/]+(?:/[^/]+)*?)/rest/services(?:/(?P<tail>.*))?$",
    re.I,
)


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def epoch_to_date(value: Any) -> str | None:
    """Convert an epoch seconds/ms value or date-like string to YYYY-MM-DD."""
    if value in (None, "", 0, "0"):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        if re.match(r"^\d{4}-\d{2}(?:-\d{2})?$", value):
            return value
        if value.isdigit():
            value = int(value)
        else:
            try:
                return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
            except ValueError:
                return value[:10] if len(value) >= 10 else value
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > EPOCH_MS_MIN:
            ts = ts / 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat()
        except (OSError, OverflowError, ValueError):
            return None
    return None


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    value = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def date_le(a: str | None, b: str | None) -> bool:
    """True if a is an earlier or equal date than b. Month-only dates use day 1."""
    da, db = parse_date(a), parse_date(b)
    if da is None or db is None:
        return False
    return da <= db


def earliest(*dates: str | None) -> str | None:
    parsed = [(d, parse_date(d)) for d in dates if d and parse_date(d)]
    if not parsed:
        return None
    parsed.sort(key=lambda x: x[1])
    return parsed[0][0]


def strip_secrets(url: str) -> str:
    if not url:
        return url
    parts = urlparse(url)
    drop = {"token", "api_key", "apikey", "encrypted", "password", "pwd", "access_token"}
    q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in drop]
    return urlunparse(parts._replace(query=urlencode(q)))


def normalize_url(url: str | None, *, keep_scheme: bool = True) -> str:
    if not url:
        return ""
    url = strip_secrets(url).strip().rstrip("/")
    parts = urlparse(url)
    netloc = parts.netloc.lower()
    path = re.sub(r"/+", "/", parts.path)
    scheme = parts.scheme.lower() if keep_scheme else ""
    if keep_scheme:
        return urlunparse((scheme, netloc, path.rstrip("/"), "", "", ""))
    return f"{netloc}{path.rstrip('/')}".lower()


def scheme_mismatch(a: str, b: str) -> bool:
    if not a or not b:
        return False
    pa, pb = urlparse(a), urlparse(b)
    if pa.scheme.lower() == pb.scheme.lower():
        return False
    return normalize_url(a, keep_scheme=False) == normalize_url(b, keep_scheme=False)


def service_root(url: str) -> tuple[str, str | None, str | None, str | None]:
    """Return (server_rest_root, folder/name, service_type, layer_id)."""
    url = strip_secrets(url)
    m = SERVICE_RE.search(url)
    if not m:
        return url.rstrip("/"), None, None, None
    root = m.group("root")
    tail = (m.group("tail") or "").strip("/")
    if not tail:
        return root, None, None, None
    parts = tail.split("/")
    layer_id = None
    if parts and parts[-1].isdigit():
        layer_id = parts[-1]
        parts = parts[:-1]
    svc_type = parts[-1] if parts else None
    name = "/".join(parts[:-1]) if len(parts) > 1 else None
    return root, name, svc_type, layer_id


def server_base(url: str) -> str:
    root, _, _, _ = service_root(url)
    # root is like https://host/arcgis (the path before /rest/services)
    return root


def load_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def dump_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def is_item_id(value: Any) -> bool:
    return isinstance(value, str) and bool(ITEM_ID_RE.match(value.strip()))
