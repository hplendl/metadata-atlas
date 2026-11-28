"""Standalone HTML report: searchable catalog, uses/used-by, lifecycle, graph."""

from __future__ import annotations

import json
from pathlib import Path

from atlas.graph import Graph
from atlas.util import repo_root, today

TYPE_COLOR = {
    "app": "#1d4ed8",
    "experience": "#4338ca",
    "dashboard": "#6d28d9",
    "webmap": "#0f766e",
    "feature_service_item": "#047857",
    "map_service_item": "#0d9488",
    "image_service_item": "#115e59",
    "service": "#0369a1",
    "layer": "#0284c7",
    "server": "#9a3412",
    "portal": "#7c2d12",
    "machine": "#854d0e",
    "datastore": "#a16207",
    "item": "#475569",
}


def _status(node) -> str:
    date = node.earliest_eol or node.eol
    if not date:
        return "unknown"
    if any("past end" in a.lower() or a.lower().startswith("retired") for a in node.lifecycle_alerts):
        return "retired"
    if any("90 days" in a or "in " in a and "days" in a for a in node.lifecycle_alerts):
        return "soon"
    if any("12 months" in a for a in node.lifecycle_alerts):
        return "watch"
    return "ok"


def _vis_js() -> str:
    path = repo_root() / "vendor" / "vis-network.min.js"
    if path.is_file():
        return path.read_text(encoding="utf-8", errors="replace")
    return "console.warn('vis-network vendor file is missing');"


def render_html(graph: Graph, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    nodes = list(graph.nodes.values())
    uses = {n.id: graph.uses(n.id) for n in nodes}
    used_by = {n.id: graph.used_by(n.id) for n in nodes}
    stats = graph.stats()
    as_of = today()

    def name_of(nid: str) -> str:
        n = graph.nodes.get(nid)
        return n.name if n else nid

    payload = {
        "asOf": as_of,
        "environment": graph.environment,
        "stats": stats,
        "pairingFlags": graph.pairing_flags,
        "nodes": [
            {
                "id": n.id,
                "type": n.type,
                "name": n.name,
                "url": n.url,
                "itemId": n.item_id,
                "segment": n.segment,
                "owner": n.owner,
                "product": n.product,
                "version": n.version,
                "lastUpdate": n.last_update,
                "lastUpdateItem": n.last_update_item,
                "lastUpdateData": n.last_update_data,
                "dataOwner": n.data_owner,
                "dataOwnerStatus": n.data_owner_status,
                "source": n.source,
                "purpose": n.purpose,
                "summary": n.summary,
                "completeness": n.completeness,
                "missing": n.missing_fields,
                "eol": n.eol,
                "eolStatus": n.eol_status,
                "earliestEol": n.earliest_eol,
                "earliestEolName": n.earliest_eol_name,
                "alerts": n.lifecycle_alerts,
                "pairings": n.pairing_flags,
                "broken": n.broken,
                "brokenReason": n.broken_reason,
                "uses": [{"id": i, "name": name_of(i)} for i in uses.get(n.id, [])],
                "usedBy": [{"id": i, "name": name_of(i)} for i in used_by.get(n.id, [])],
                "lifecycleStatus": _status(n),
            }
            for n in nodes
        ],
        "edges": [
            {"from": e.source, "to": e.target, "broken": e.broken, "evidence": e.evidence}
            for e in graph.edges
        ],
    }

    vis_nodes = []
    for n in nodes:
        vis_nodes.append({
            "id": n.id,
            "label": (n.name or n.id)[:40],
            "group": n.type,
            "title": f"{n.type}: {n.name}",
            "color": TYPE_COLOR.get(n.type, "#64748b"),
            "font": {"color": "#0f172a", "size": 12},
        })
    vis_edges = [
        {
            "from": e.source,
            "to": e.target,
            "arrows": "to",
            "color": {"color": "#dc2626" if e.broken else "#94a3b8"},
            "dashes": bool(e.broken),
        }
        for e in graph.edges
    ]

    html = TEMPLATE
    replacements = {
        "__AS_OF__": as_of,
        "__ENVIRONMENT__": graph.environment or "catalog",
        "__NODE_COUNT__": str(stats["nodes"]),
        "__EDGE_COUNT__": str(stats["edges"]),
        "__BROKEN__": str(stats["broken_nodes"]),
        "__FLAGS__": str(stats["pairing_flags"]),
        "__DATA_JSON__": json.dumps(payload, ensure_ascii=False).replace("</", "<\\/"),
        "__VIS_NODES__": json.dumps(vis_nodes, ensure_ascii=False).replace("</", "<\\/"),
        "__VIS_EDGES__": json.dumps(vis_edges, ensure_ascii=False).replace("</", "<\\/"),
    }
    for key, val in replacements.items():
        html = html.replace(key, val)
    html = html.replace("__VIS_JS__", _vis_js())
    path.write_text(html, encoding="utf-8")
    return path


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Metadata Atlas — dependency and metadata catalog</title>
<style>
  :root {
    --bg: #f4f1ea;
    --ink: #1c1917;
    --muted: #57534e;
    --card: #fffcf7;
    --line: #e7e0d4;
    --accent: #0f4c5c;
    --accent-2: #c2410c;
    --ok: #166534;
    --watch: #a16207;
    --soon: #c2410c;
    --retired: #9f1239;
    --unknown: #57534e;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font: 15px/1.45 "Source Sans 3", "Segoe UI", system-ui, sans-serif;
    color: var(--ink);
    background: var(--bg);
  }
  header {
    background: var(--accent);
    color: #f8fafc;
    padding: 28px 32px 22px;
  }
  header h1 { margin: 0 0 6px; font-size: 28px; font-weight: 650; letter-spacing: -0.02em; }
  header p { margin: 0; color: #dbeafe; }
  .wrap { padding: 20px 32px 48px; max-width: 1400px; margin: 0 auto; }
  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; margin: 18px 0 24px; }
  .kpi { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; }
  .kpi b { display: block; font-size: 26px; letter-spacing: -0.03em; }
  .kpi span { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; }
  .panel { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 16px 18px; margin-bottom: 18px; }
  .panel h2 { margin: 0 0 10px; font-size: 18px; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; align-items: center; }
  input[type=search], select {
    border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; font: inherit; background: #fff;
  }
  input[type=search] { min-width: 260px; flex: 1; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 8px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
  th { font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); cursor: pointer; }
  tr { cursor: pointer; }
  tr:hover { background: #f5efe6; }
  tr.selected { background: #e7f0f2; }
  .badge { display: inline-block; border-radius: 999px; padding: 1px 8px; font-size: 11px; font-weight: 600; }
  .ok { background: #dcfce7; color: var(--ok); }
  .watch { background: #fef9c3; color: var(--watch); }
  .soon { background: #ffedd5; color: var(--soon); }
  .retired { background: #ffe4e6; color: var(--retired); }
  .unknown { background: #e7e5e4; color: var(--unknown); }
  .broken { color: var(--retired); font-weight: 650; }
  .score { font-variant-numeric: tabular-nums; }
  #detail dt { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; margin-top: 8px; }
  #detail dd { margin: 0 0 2px; }
  #graph { height: 520px; border: 1px solid var(--line); border-radius: 10px; background: #fff; }
  .muted { color: var(--muted); }
  footer { color: var(--muted); font-size: 12px; margin-top: 10px; }
  a { color: var(--accent); }
</style>
</head>
<body>
<header>
  <h1>Metadata Atlas</h1>
  <p>Dependency, lifecycle, and metadata catalog · __ENVIRONMENT__ · generated __AS_OF__</p>
</header>
<div class="wrap">
  <div class="kpis">
    <div class="kpi"><b id="k-nodes">__NODE_COUNT__</b><span>Nodes</span></div>
    <div class="kpi"><b id="k-edges">__EDGE_COUNT__</b><span>Dependencies</span></div>
    <div class="kpi"><b id="k-broken">__BROKEN__</b><span>Broken links</span></div>
    <div class="kpi"><b id="k-flags">__FLAGS__</b><span>Unsupported pairings</span></div>
    <div class="kpi"><b id="k-gaps">0</b><span>Missing required metadata</span></div>
  </div>

  <div class="panel" id="flags-panel" hidden>
    <h2>Unsupported version pairings</h2>
    <ul id="flags-list"></ul>
    <p class="muted">Pairings are checked against official ArcGIS Enterprise system requirements pages.</p>
  </div>

  <div class="panel">
    <h2>Catalog</h2>
    <div class="toolbar">
      <input type="search" id="q" placeholder="Search name, URL, owner, source, purpose…">
      <select id="type-filter"><option value="">All types</option></select>
      <select id="seg-filter"><option value="">All segments</option></select>
      <select id="life-filter">
        <option value="">All lifecycle states</option>
        <option value="retired">Retired / past EOS</option>
        <option value="soon">Within 90 days</option>
        <option value="watch">Within 12 months</option>
        <option value="ok">OK</option>
        <option value="unknown">Unknown</option>
      </select>
    </div>
    <div style="overflow:auto; max-height: 480px;">
      <table>
        <thead>
          <tr>
            <th>Name</th><th>Type</th><th>Segment</th>
            <th>Last update</th><th>Data owner</th><th>Source</th><th>Purpose</th>
            <th>Score</th><th>EOL</th><th>Earliest EOL (rollup)</th>
          </tr>
        </thead>
        <tbody id="rows"></tbody>
      </table>
    </div>
  </div>

  <div class="panel" id="detail-panel">
    <h2>Item detail</h2>
    <p class="muted" id="detail-empty">Select a row to see uses, used-by, lifecycle, and metadata gaps.</p>
    <div id="detail" hidden></div>
  </div>

  <div class="panel">
    <h2>Dependency graph</h2>
    <p class="muted">Arrows point at what an item uses. Red dashed edges are broken links. The graph runs entirely from the inlined library and works offline.</p>
    <div id="graph"></div>
  </div>
  <footer>
    Read-only catalog. Lifecycle dates come from official vendor pages and are marked verified, derived, or unverified.
    Metadata writes require <code>atlas apply --apply</code>.
  </footer>
</div>
<script>__VIS_JS__</script>
<script>
const DATA = __DATA_JSON__;
const VIS_NODES = __VIS_NODES__;
const VIS_EDGES = __VIS_EDGES__;

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
}
function badge(status) {
  const label = {retired:"Retired / past EOS", soon:"Within 90 days", watch:"Within 12 months", ok:"OK", unknown:"Unverified / unknown"}[status] || status;
  return `<span class="badge ${status}">${esc(label)}</span>`;
}

const types = [...new Set(DATA.nodes.map(n => n.type))].sort();
const segs = [...new Set(DATA.nodes.map(n => n.segment).filter(Boolean))].sort();
const typeFilter = document.getElementById("type-filter");
const segFilter = document.getElementById("seg-filter");
types.forEach(t => typeFilter.insertAdjacentHTML("beforeend", `<option value="${esc(t)}">${esc(t)}</option>`));
segs.forEach(t => segFilter.insertAdjacentHTML("beforeend", `<option value="${esc(t)}">${esc(t)}</option>`));

const required = ["last_update","data_owner","source","purpose"];
const missingRequired = DATA.nodes.filter(n => (n.missing||[]).some(f => required.includes(f.replace("last_update_item","last_update").replace("last_update_data","last_update")) || required.includes(f))).length;
document.getElementById("k-gaps").textContent = missingRequired;

if (DATA.pairingFlags && DATA.pairingFlags.length) {
  document.getElementById("flags-panel").hidden = false;
  const ul = document.getElementById("flags-list");
  DATA.pairingFlags.forEach(f => {
    const li = document.createElement("li");
    li.textContent = f.message || JSON.stringify(f);
    ul.appendChild(li);
  });
}

let selected = null;
function visibleNodes() {
  const q = document.getElementById("q").value.toLowerCase();
  const typ = typeFilter.value;
  const seg = segFilter.value;
  const life = document.getElementById("life-filter").value;
  return DATA.nodes.filter(n => {
    if (typ && n.type !== typ) return false;
    if (seg && n.segment !== seg) return false;
    if (life && n.lifecycleStatus !== life) return false;
    if (!q) return true;
    const blob = [n.name,n.url,n.owner,n.dataOwner,n.source,n.purpose,n.summary,n.product,n.version,n.itemId].join(" ").toLowerCase();
    return blob.includes(q);
  });
}

function renderRows() {
  const body = document.getElementById("rows");
  body.innerHTML = "";
  visibleNodes().forEach(n => {
    const tr = document.createElement("tr");
    if (selected === n.id) tr.classList.add("selected");
    const src = n.source ? esc(n.source).slice(0, 80) : `<span class="muted">—</span>`;
    const purpose = n.purpose ? esc(n.purpose).slice(0, 90) : `<span class="muted">—</span>`;
    const owner = n.dataOwner ? esc(n.dataOwner) + (n.dataOwnerStatus === "defaulted_needs_confirmation" ? " <span class='muted'>(confirm)</span>" : "") : `<span class="muted">—</span>`;
    const lu = n.lastUpdate || n.lastUpdateItem || n.lastUpdateData || "—";
    const eol = n.eol ? `${esc(n.eol)}${n.eolStatus && n.eolStatus!=="verified" ? " ("+esc(n.eolStatus)+")" : ""}` : "—";
    const roll = n.earliestEol ? `${esc(n.earliestEol)}${n.earliestEolName ? " via "+esc(n.earliestEolName) : ""}` : "—";
    tr.innerHTML = `
      <td>${n.broken ? "<span class='broken'>⚠ </span>" : ""}${esc(n.name)}</td>
      <td>${esc(n.type)}</td>
      <td>${esc(n.segment || "")}</td>
      <td>${esc(lu)}</td>
      <td>${owner}</td>
      <td>${src}</td>
      <td>${purpose}</td>
      <td class="score">${n.completeness ?? "—"}</td>
      <td>${eol}</td>
      <td>${badge(n.lifecycleStatus)} ${roll}</td>`;
    tr.addEventListener("click", () => select(n.id));
    body.appendChild(tr);
  });
}

function select(id) {
  selected = id;
  const n = DATA.nodes.find(x => x.id === id);
  renderRows();
  const el = document.getElementById("detail");
  document.getElementById("detail-empty").hidden = true;
  el.hidden = false;
  const uses = (n.uses || []).map(u => esc(u.name)).join(", ") || "—";
  const used = (n.usedBy || []).map(u => esc(u.name)).join(", ") || "—";
  const missing = (n.missing || []).join(", ") || "none";
  el.innerHTML = `
    <h3>${esc(n.name)}</h3>
    <p class="muted">${esc(n.type)} · ${esc(n.segment || "")} ${n.url ? "· <a href='"+esc(n.url)+"' target='_blank' rel='noopener'>open</a>" : ""}</p>
    <dl>
      <dt>Last update</dt><dd>Combined: ${esc(n.lastUpdate || "—")} · item: ${esc(n.lastUpdateItem || "—")} · data: ${esc(n.lastUpdateData || "—")}</dd>
      <dt>Data owner</dt><dd>${esc(n.dataOwner || "—")} ${n.dataOwnerStatus ? "("+esc(n.dataOwnerStatus)+")" : ""}</dd>
      <dt>Source</dt><dd>${esc(n.source || "—")}</dd>
      <dt>Purpose of data</dt><dd>${esc(n.purpose || "—")}</dd>
      <dt>Owner (portal item)</dt><dd>${esc(n.owner || "—")}</dd>
      <dt>Product / version</dt><dd>${esc(n.product || "—")} ${esc(n.version || "")}</dd>
      <dt>Own EOL</dt><dd>${esc(n.eol || "—")} ${n.eolStatus ? "("+esc(n.eolStatus)+")" : ""}</dd>
      <dt>Earliest EOL in chain</dt><dd>${badge(n.lifecycleStatus)} ${esc(n.earliestEol || "—")} ${n.earliestEolName ? "via "+esc(n.earliestEolName) : ""}</dd>
      <dt>Alerts</dt><dd>${esc((n.alerts || []).join("; ") || "none")}</dd>
      <dt>Completeness</dt><dd>${esc(n.completeness)}% · missing: ${esc(missing)}</dd>
      <dt>Uses</dt><dd>${uses}</dd>
      <dt>Used by</dt><dd>${used}</dd>
      ${n.broken ? `<dt>Broken</dt><dd class="broken">${esc(n.brokenReason || "yes")}</dd>` : ""}
    </dl>`;
  if (network) {
    try { network.selectNodes([id]); network.focus(id, {scale: 1.1, animation: true}); } catch (e) {}
  }
}

["q","type-filter","seg-filter","life-filter"].forEach(id => {
  document.getElementById(id).addEventListener("input", renderRows);
  document.getElementById(id).addEventListener("change", renderRows);
});
renderRows();

let network = null;
if (window.vis && VIS_NODES.length) {
  const container = document.getElementById("graph");
  const nset = new vis.DataSet(VIS_NODES);
  const eset = new vis.DataSet(VIS_EDGES);
  network = new vis.Network(container, {nodes: nset, edges: eset}, {
    physics: {stabilization: {iterations: 200}, barnesHut: {gravitationalConstant: -3000, springLength: 140}},
    interaction: {hover: true, tooltipDelay: 80},
    nodes: {shape: "dot", size: 14, borderWidth: 1},
    edges: {smooth: {type: "dynamic"}}
  });
  network.on("click", params => {
    if (params.nodes && params.nodes[0]) select(params.nodes[0]);
  });
}
</script>
</body>
</html>
"""
