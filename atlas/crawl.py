"""Read-only discovery of Portal / ArcGIS Online items and ArcGIS Server services."""

from __future__ import annotations

import re
from typing import Any, Iterable
from urllib.parse import urlparse

from atlas.client import AtlasClient, portal_rest
from atlas.graph import Graph
from atlas.models import Node, node_id
from atlas.segments import assign_segment
from atlas.util import (
    earliest,
    epoch_to_date,
    is_item_id,
    normalize_url,
    server_base,
    service_root,
    strip_secrets,
)

ITEM_TYPES = {
    "Web Map": "webmap",
    "Web Mapping Application": "app",
    "Web Experience": "experience",
    "Dashboard": "dashboard",
    "Feature Service": "feature_service_item",
    "Map Service": "map_service_item",
    "Image Service": "image_service_item",
    "Feature Collection": "feature_collection",
    "Vector Tile Service": "vector_tile_item",
    "Scene Service": "scene_service_item",
    "Application": "app",
    "StoryMap": "app",
    "Hub Site Application": "app",
}

URL_KEYS = {
    "url", "serviceurl", "featurelayerurl", "mapurl", "layerurl",
    "portalurl", "itemurl", "serviceitemidurl",
}
ITEM_KEYS = {"itemid", "portalitemid", "webmapid", "mapitemid", "appitemid"}


def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def extract_refs(obj: Any) -> tuple[list[str], list[str]]:
    """Walk item JSON and collect service URLs and 32-char item IDs."""
    urls: list[str] = []
    items: list[str] = []

    def walk(value: Any, key: str | None = None) -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, str(k))
        elif isinstance(value, list):
            for v in value:
                walk(v, key)
        elif isinstance(value, str):
            s = value.strip()
            lk = (key or "").lower()
            if lk in URL_KEYS or (s.startswith("http") and "/rest/services/" in s.lower()):
                if s.startswith("http"):
                    urls.append(strip_secrets(s.split("?")[0]))
            if lk in ITEM_KEYS or lk in {"webmap", "mapid"}:
                if is_item_id(s):
                    items.append(s)
            elif is_item_id(s) and lk.endswith("itemid"):
                items.append(s)

    walk(obj)
    # de-dupe, preserve order
    def uniq(seq: list[str]) -> list[str]:
        seen: set[str] = set()
        out = []
        for x in seq:
            k = x.lower()
            if k in seen:
                continue
            seen.add(k)
            out.append(x)
        return out

    return uniq(urls), uniq(items)


def _folder_from_url(url: str | None) -> str | None:
    if not url:
        return None
    _, name, _, _ = service_root(url)
    if name and "/" in name:
        return name.split("/")[0]
    return name


class Crawler:
    def __init__(self, client: AtlasClient, env: dict[str, Any]) -> None:
        self.client = client
        self.env = env
        self.rules = env.get("segments") or {}
        self.graph = Graph(environment=env.get("name"))
        self._seen_services: set[str] = set()
        self._seen_items: set[str] = set()

    def run(self) -> Graph:
        portal = self.env.get("portal")
        if portal:
            self.crawl_portal(portal)
        for server in self.env.get("servers") or []:
            self.crawl_server(server)
        return self.graph

    # ------------------------------------------------------------------ portal
    def crawl_portal(self, portal: str) -> None:
        rest = portal_rest(portal)
        selfinfo = self.client.get(f"{rest}/portals/self")
        portal_node = Node(
            id=node_id("portal", normalize_url(portal)),
            type="portal",
            name=(selfinfo or {}).get("name") or urlparse(portal).netloc,
            url=portal,
            version=str((selfinfo or {}).get("currentVersion") or "") or None,
            product="portal-for-arcgis" if "arcgis.com" not in portal.lower() else None,
            environment=self.env.get("name"),
        )
        if isinstance(selfinfo, dict) and selfinfo.get("_error"):
            portal_node.broken = True
            portal_node.broken_reason = selfinfo.get("message") or f"HTTP {selfinfo.get('status')}"
        else:
            # AGO currentVersion is not Enterprise; don't force a product match.
            if portal_node.product and portal_node.version:
                # Portal for ArcGIS version often looks like 11.5 or 10.9.1
                pass
            if "arcgis.com" in portal.lower():
                portal_node.product = None
                portal_node.version = None
                portal_node.name = (selfinfo or {}).get("name") or "ArcGIS Online"
        self.graph.add_node(portal_node)

        search = (self.env.get("search") or {})
        query = search.get("query") or (
            'type:"Web Map" OR type:"Web Mapping Application" OR type:"Dashboard" '
            'OR type:"Web Experience" OR type:"Feature Service" OR type:"Map Service" '
            'OR type:"Image Service"'
        )
        max_items = int(search.get("max_items") or (self.env.get("defaults") or {}).get("max_search_items") or 50)
        start = 1
        fetched = 0
        while fetched < max_items:
            page_size = min(100, max_items - fetched)
            data = self.client.get(
                f"{rest}/search",
                {"q": query, "num": page_size, "start": start, "sortField": "modified", "sortOrder": "desc"},
            )
            if not isinstance(data, dict) or data.get("_error"):
                self.graph.warnings.append(f"Portal search failed: {data}")
                break
            results = data.get("results") or []
            if not results:
                break
            for rec in results:
                self._ingest_item(rest, rec, portal_node.id)
                fetched += 1
                if fetched >= max_items:
                    break
            nxt = data.get("nextStart") or -1
            if nxt in (-1, 0, None) or not results:
                break
            start = nxt

    def _item_url(self, rest: str, item_id: str) -> str:
        # sharing/rest is at .../sharing/rest; item JSON lives under content/items
        return f"{rest}/content/items/{item_id}"

    def _ingest_item(self, rest: str, rec: dict[str, Any], portal_nid: str | None) -> Node | None:
        item_id = rec.get("id") or rec.get("itemId")
        if not item_id:
            return None
        if item_id in self._seen_items:
            return self.graph.nodes.get(node_id("item", item_id))
        self._seen_items.add(item_id)
        typ = rec.get("type") or "Item"
        node_type = ITEM_TYPES.get(typ, "item")
        url = rec.get("url") or None
        if url:
            url = strip_secrets(url)
        tags = _as_list(rec.get("tags"))
        group = None
        if rec.get("groupId"):
            group = rec.get("groupId")
        folder = _folder_from_url(url)
        segment = assign_segment(
            self.rules,
            name=rec.get("title") or rec.get("name"),
            url=url,
            folder=folder,
            tags=tags,
            summary=rec.get("snippet"),
            description=rec.get("description"),
            owner=rec.get("owner"),
        )
        thumb = None
        if rec.get("thumbnail"):
            thumb = f"{rest}/content/items/{item_id}/info/{rec['thumbnail']}"
        last_item = epoch_to_date(rec.get("modified") or rec.get("modifiedDate"))
        node = Node(
            id=node_id("item", item_id),
            type=node_type,
            name=rec.get("title") or rec.get("name") or item_id,
            url=url or self._item_url(rest, item_id),
            item_id=item_id,
            owner=rec.get("owner"),
            group=group,
            segment=segment,
            summary=rec.get("snippet") or None,
            description=_clean_html(rec.get("description")),
            tags=[str(t) for t in tags],
            credits=rec.get("accessInformation") or rec.get("credits") or None,
            access_info=rec.get("accessInformation") or None,
            license=rec.get("licenseInfo") and _clean_html(rec.get("licenseInfo")),
            thumbnail=thumb,
            last_update_item=last_item,
            last_update=last_item,
            data_owner=rec.get("owner"),
            data_owner_status="defaulted_needs_confirmation" if rec.get("owner") else "missing",
            environment=self.env.get("name"),
            extras={"type": typ, "typeKeywords": rec.get("typeKeywords") or [], "access": rec.get("access")},
        )
        self.graph.add_node(node)
        if portal_nid:
            self.graph.add_edge(node.id, portal_nid, evidence="hosted in portal")

        # fetch full item + data
        info = self.client.get(self._item_url(rest, item_id))
        if isinstance(info, dict) and info.get("_error"):
            node.broken = True
            node.broken_reason = info.get("message") or "item metadata request failed"
            if "not found" in str(info.get("message") or "").lower() or info.get("status") in (400, 404):
                node.broken_reason = "deleted or inaccessible item"
            return node
        if isinstance(info, dict):
            # refresh fields if the full item has more
            if info.get("modified"):
                node.last_update_item = epoch_to_date(info.get("modified"))
                node.last_update = earliest(node.last_update_item, node.last_update_data) or node.last_update_item
            if info.get("url") and not rec.get("url"):
                node.url = strip_secrets(info["url"])

        data = self.client.get(f"{self._item_url(rest, item_id)}/data")
        refs_urls, refs_items = [], []
        if isinstance(data, dict) and not data.get("_error"):
            refs_urls, refs_items = extract_refs(data)
            # Experience Builder / Dashboard extras
            if "dataSources" in data:
                for ds in (data.get("dataSources") or {}).values() if isinstance(data.get("dataSources"), dict) else _as_list(data.get("dataSources")):
                    if isinstance(ds, dict):
                        if ds.get("url"):
                            refs_urls.append(strip_secrets(str(ds["url"]).split("?")[0]))
                        if is_item_id(ds.get("itemId") or ""):
                            refs_items.append(ds["itemId"])
        elif isinstance(data, dict) and data.get("_error"):
            # some items have no data payload; not necessarily broken
            if data.get("status") not in (200, 400, None) and data.get("status") not in (404,):
                pass

        if url and "/rest/services/" in url.lower():
            refs_urls.append(url)
            self._ensure_service_from_url(url, used_by=node.id, evidence=f"{node.type} service URL")
            # layer edit dates
            self._attach_edit_date(node, url)

        for su in refs_urls:
            self._ensure_service_from_url(su, used_by=node.id, evidence=f"{node.type} data source")
            if not node.source:
                node.source = su
            self._attach_edit_date(node, su)

        for other in refs_items:
            if other == item_id:
                continue
            # fetch referenced item (may already be in search results)
            child = self.graph.nodes.get(node_id("item", other))
            if child is None:
                child_rec = self.client.get(self._item_url(rest, other))
                if isinstance(child_rec, dict) and child_rec.get("_error"):
                    missing = Node(
                        id=node_id("item", other),
                        type="item",
                        name=other,
                        item_id=other,
                        url=self._item_url(rest, other),
                        broken=True,
                        broken_reason="deleted or inaccessible item",
                        segment="Shared",
                    )
                    self.graph.add_node(missing)
                    self.graph.add_edge(node.id, missing.id, evidence="referenced item", broken=True,
                                        broken_reason="deleted or inaccessible item")
                    continue
                child = self._ingest_item(rest, child_rec if isinstance(child_rec, dict) else {"id": other}, portal_nid)
            if child:
                self.graph.add_edge(node.id, child.id, evidence=f"{node.type} references item")
                if not node.source and child.url:
                    node.source = child.url
        return node

    def _attach_edit_date(self, node: Node, service_url: str) -> None:
        info = self.client.get(service_url.split("?")[0], {"f": "json"})
        if not isinstance(info, dict) or info.get("_error"):
            return
        dates = []
        editing = info.get("editingInfo") or {}
        dates.append(epoch_to_date(editing.get("lastEditDate")))
        # layers may have their own editingInfo
        for layer in _as_list(info.get("layers")) + _as_list(info.get("tables")):
            if isinstance(layer, dict) and layer.get("id") is not None:
                layer_url = service_url.rstrip("/") + "/" + str(layer["id"])
                # only query if this is a MapServer/FeatureServer root
                if re.search(r"/(MapServer|FeatureServer|ImageServer)/?$", service_url, re.I):
                    linfo = self.client.get(layer_url)
                    if isinstance(linfo, dict) and not linfo.get("_error"):
                        dates.append(epoch_to_date((linfo.get("editingInfo") or {}).get("lastEditDate")))
        dates = [d for d in dates if d]
        if dates:
            node.last_update_data = earliest(*dates) and max(dates)  # most recent data edit
            node.last_update = earliest(node.last_update_item, node.last_update_data)
            # last_update should be the latest of item modified and data edit
            candidates = [d for d in (node.last_update_item, node.last_update_data) if d]
            if candidates:
                node.last_update = max(candidates)

    # ------------------------------------------------------------------ server
    def crawl_server(self, server: str) -> None:
        base = server.rstrip("/")
        # accept either https://host/arcgis or https://host/arcgis/rest/services
        if base.lower().endswith("/rest/services"):
            services_root = base
            site_root = re.sub(r"/rest/services$", "", base, flags=re.I)
        else:
            site_root = base
            services_root = base + "/rest/services"
        info = self.client.get(services_root)
        version = None
        if isinstance(info, dict) and not info.get("_error"):
            version = normalize_maybe(info.get("currentVersion"))
        else:
            self.graph.warnings.append(f"Server directory failed for {services_root}: {info}")
        server_node = Node(
            id=node_id("server", normalize_url(site_root)),
            type="server",
            name=urlparse(site_root).netloc + urlparse(site_root).path,
            url=site_root,
            version=version,
            product="arcgis-enterprise" if version else "arcgis-server",
            environment=self.env.get("name"),
        )
        if isinstance(info, dict) and info.get("_error"):
            server_node.broken = True
            server_node.broken_reason = info.get("message") or f"HTTP {info.get('status')}"
        self.graph.add_node(server_node)
        if isinstance(info, dict) and not info.get("_error"):
            self._walk_folder(services_root, "", info, server_node)
        self._try_admin(site_root, server_node)

    def _walk_folder(self, services_root: str, folder: str, listing: dict[str, Any], server_node: Node) -> None:
        for sub in listing.get("folders") or []:
            if not sub or sub in (".", ".."):
                continue
            path = f"{services_root}/{sub}"
            data = self.client.get(path)
            if isinstance(data, dict) and not data.get("_error"):
                self._walk_folder(services_root, sub, data, server_node)
            else:
                self.graph.warnings.append(f"Folder listing failed: {path}")
        for svc in listing.get("services") or []:
            name = svc.get("name") or ""
            typ = svc.get("type") or "MapServer"
            # name may already include the folder
            rel = name
            url = f"{services_root}/{rel}/{typ}"
            self._ingest_service(url, typ, server_node, folder=folder or (name.split("/")[0] if "/" in name else ""))

    def _ingest_service(self, url: str, typ: str, server_node: Node, folder: str = "") -> Node:
        return self._ensure_service_from_url(url, used_by=None, evidence=None, server_node=server_node, folder=folder, typ=typ)

    def _ensure_service_from_url(
        self,
        url: str,
        used_by: str | None,
        evidence: str | None,
        server_node: Node | None = None,
        folder: str = "",
        typ: str | None = None,
    ) -> Node:
        url = strip_secrets(url.split("?")[0]).rstrip("/")
        root, name, svc_type, layer_id = service_root(url)
        typ = typ or svc_type or "MapServer"
        service_url = url
        if layer_id and name:
            service_url = f"{root}/rest/services/{name}/{typ}"
        key = normalize_url(service_url)
        if key not in self._seen_services:
            self._seen_services.add(key)
            info = self.client.get(service_url)
            broken = isinstance(info, dict) and bool(info.get("_error"))
            reason = None
            if broken:
                reason = (info or {}).get("message") or f"HTTP {(info or {}).get('status')}"
                if (info or {}).get("status") in (404, 400):
                    reason = "dead service URL"
            title = name or service_url
            if isinstance(info, dict) and not broken:
                title = (info.get("mapName") or info.get("serviceDescription") or name or title)
                if isinstance(title, str):
                    title = title.strip() or name or service_url
            folder = folder or (name.split("/")[0] if name and "/" in name else folder)
            segment = assign_segment(self.rules, name=str(title), url=service_url, folder=folder)
            svc_node = Node(
                id=node_id("service", key),
                type="service",
                name=str(title)[:200],
                url=service_url,
                version=normalize_maybe((info or {}).get("currentVersion")) if isinstance(info, dict) else None,
                product="arcgis-server" if not server_node else None,
                segment=segment,
                description=_clean_html((info or {}).get("serviceDescription") or (info or {}).get("description")) if isinstance(info, dict) else None,
                source=service_url,
                broken=broken,
                broken_reason=reason,
                environment=self.env.get("name"),
                extras={"service_type": typ, "folder": folder},
            )
            if isinstance(info, dict) and not broken:
                doc = info.get("documentInfo") or {}
                if isinstance(doc, dict):
                    svc_node.credits = doc.get("Credits") or doc.get("Author") or None
                    svc_node.purpose = doc.get("Comments") or None
                    svc_node.summary = doc.get("Title") or svc_node.summary
                editing = info.get("editingInfo") or {}
                svc_node.last_update_data = epoch_to_date(editing.get("lastEditDate"))
                svc_node.last_update = svc_node.last_update_data
            self.graph.add_node(svc_node)
            # link to server
            if server_node:
                self.graph.add_edge(svc_node.id, server_node.id, evidence="published on server")
            else:
                site = server_base(service_url)
                sid = node_id("server", normalize_url(site))
                if sid not in self.graph.nodes:
                    self.graph.add_node(Node(
                        id=sid, type="server", name=urlparse(site).netloc + urlparse(site).path,
                        url=site, product="arcgis-server", environment=self.env.get("name"),
                    ))
                self.graph.add_edge(svc_node.id, sid, evidence="service host")
            # layers
            if isinstance(info, dict) and not broken:
                for layer in _as_list(info.get("layers")) + _as_list(info.get("tables")):
                    if not isinstance(layer, dict) or layer.get("id") is None:
                        continue
                    lid = str(layer["id"])
                    layer_url = f"{service_url}/{lid}"
                    lname = layer.get("name") or f"layer {lid}"
                    lnode = Node(
                        id=node_id("layer", normalize_url(layer_url)),
                        type="layer",
                        name=str(lname),
                        url=layer_url,
                        segment=assign_segment(self.rules, name=str(lname), url=layer_url, folder=folder),
                        source=service_url,
                        environment=self.env.get("name"),
                        extras={"layer_id": lid, "parent_service": service_url},
                    )
                    self.graph.add_node(lnode)
                    self.graph.add_edge(lnode.id, svc_node.id, evidence="layer of service")
        svc_nid = node_id("service", key)
        if used_by:
            # if the URL pointed at a layer, also connect to that layer
            target = svc_nid
            if layer_id and name:
                layer_url = f"{root}/rest/services/{name}/{typ}/{layer_id}"
                lid = node_id("layer", normalize_url(layer_url))
                if lid in self.graph.nodes:
                    target = lid
                    self.graph.add_edge(lid, svc_nid, evidence="layer of service")
                else:
                    self.graph.add_node(Node(
                        id=lid, type="layer", name=f"{name}/{layer_id}", url=layer_url,
                        segment=assign_segment(self.rules, name=name, url=layer_url, folder=folder),
                        source=service_url, environment=self.env.get("name"),
                    ))
                    self.graph.add_edge(lid, svc_nid, evidence="layer of service")
                    target = lid
            edge_broken = self.graph.nodes.get(svc_nid).broken if svc_nid in self.graph.nodes else False
            reason = self.graph.nodes[svc_nid].broken_reason if edge_broken else None
            self.graph.add_edge(used_by, target, evidence=evidence, broken=edge_broken, broken_reason=reason)
        return self.graph.nodes[svc_nid]

    def _try_admin(self, site_root: str, server_node: Node) -> None:
        admin = site_root.rstrip("/") + "/admin"
        info = self.client.get(admin + "/info")
        if not isinstance(info, dict) or info.get("_error"):
            # many public sites refuse the admin API
            self.graph.warnings.append(
                "ArcGIS Server admin API not available (machine lists, data stores, and "
                "registered databases require administrative access)."
            )
            return
        if info.get("currentversion") or info.get("currentVersion") or info.get("fullVersion"):
            server_node.version = str(info.get("fullVersion") or info.get("currentVersion") or info.get("currentversion"))
            server_node.product = "arcgis-enterprise"
        machines = self.client.get(admin + "/machines")
        if isinstance(machines, dict) and not machines.get("_error"):
            for m in _as_list(machines.get("machines")):
                if not isinstance(m, dict):
                    # sometimes a list of names
                    name = str(m)
                    rec = self.client.get(admin + "/machines/" + name)
                    m = rec if isinstance(rec, dict) else {"machineName": name}
                name = m.get("machineName") or m.get("name") or m.get("primaryMachineName")
                if not name:
                    continue
                # details
                detail = m if "operatingSystem" in m or "platform" in m else self.client.get(admin + "/machines/" + name)
                if not isinstance(detail, dict):
                    detail = m
                os_name = detail.get("operatingSystem") or detail.get("platform") or detail.get("os")
                mnode = Node(
                    id=node_id("machine", name),
                    type="machine",
                    name=str(name),
                    version=str(os_name) if os_name else None,
                    product="windows-server" if os_name and "windows" in str(os_name).lower() else None,
                    environment=self.env.get("name"),
                    extras={"admin": {k: detail.get(k) for k in ("operatingSystem", "platform", "configuredState") if k in detail}},
                )
                if os_name and "windows" in str(os_name).lower():
                    mnode.product = "windows-server"
                    mnode.version = os_name
                self.graph.add_node(mnode)
                self.graph.add_edge(server_node.id, mnode.id, evidence="server machine")
        # registered data stores / databases
        for path in ("/data/items/enterpriseDatabases", "/data/items/egdb", "/data/items"):
            data = self.client.get(admin + path)
            if not isinstance(data, dict) or data.get("_error"):
                continue
            items = data.get("items") or data.get("enterpriseDatabases") or []
            if isinstance(items, dict):
                # nested folders
                for v in items.values() if not any(k in items for k in ("items", "path")) else _as_list(items.get("items")):
                    if isinstance(v, dict):
                        self._ingest_datastore(v, server_node)
            else:
                for v in _as_list(items):
                    if isinstance(v, dict):
                        self._ingest_datastore(v, server_node)

    def _ingest_datastore(self, rec: dict[str, Any], server_node: Node) -> None:
        name = rec.get("path") or rec.get("name") or rec.get("id") or "datastore"
        info = rec.get("info") or rec
        kind = (info.get("type") or rec.get("type") or info.get("provider") or "datastore")
        path_or_cs = info.get("path") or info.get("connectionString") or info.get("clientConnString") or ""
        product = None
        version = None
        blob = " ".join(str(x) for x in (kind, path_or_cs, info.get("factory"), rec)).lower()
        if "sqlserver" in blob or "sql server" in blob:
            product = "sql-server"
        elif "postgres" in blob or "postgis" in blob:
            product = "postgresql"
        elif "oracle" in blob:
            product = "oracle-database"
        elif "hana" in blob:
            product = "sap-hana"
        dnode = Node(
            id=node_id("datastore", str(name)),
            type="datastore",
            name=str(name),
            product=product,
            version=version,
            source=str(kind),
            environment=self.env.get("name"),
            extras={"kind": kind},
        )
        self.graph.add_node(dnode)
        self.graph.add_edge(server_node.id, dnode.id, evidence="registered data store")


def normalize_maybe(value: Any) -> str | None:
    from atlas.lifecycle import normalize_server_version
    return normalize_server_version(value) if value not in (None, "") else None


def _clean_html(value: Any) -> str | None:
    if not value or not isinstance(value, str):
        return None
    text = re.sub(r"<[^>]+>", " ", value)
    text = re.sub(r"\s+", " ", text).strip()
    return text or None
