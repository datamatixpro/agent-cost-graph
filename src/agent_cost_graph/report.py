"""Self-contained interactive dark-mode Architecture & Cost Graph HTML report."""

from __future__ import annotations

import json
from pathlib import Path

from .models import GraphReport

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Agent Cost Graph — Datamatix.pro FinOps Audit</title>
<style>
  :root {
    --bg: #09090B;
    --surface: #18181B;
    --surface-2: #1F1F23;
    --border: #27272A;
    --text: #FFFFFF;
    --muted: #A1A1AA;
    --orange: #FC4F00;
    --orange-soft: rgba(252, 79, 0, 0.16);
    --emerald: #10B981;
    --emerald-soft: rgba(16, 185, 129, 0.14);
    --amber: #F59E0B;
    --amber-soft: rgba(245, 158, 11, 0.14);
    --red: #EF4444;
    --red-soft: rgba(239, 68, 68, 0.16);
    --blue: #38BDF8;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
  }
  .container { max-width: 1420px; margin: 0 auto; padding: 24px 28px 64px; }
  header {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 16px; padding-bottom: 20px; border-bottom: 1px solid var(--border); margin-bottom: 24px;
  }
  .brand { display: flex; align-items: center; gap: 14px; }
  .logo-badge {
    width: 42px; height: 42px; border-radius: 10px;
    background: linear-gradient(135deg, var(--orange), #FF7A33);
    display: grid; place-items: center; font-weight: 800; font-size: 18px;
    box-shadow: 0 0 24px rgba(252, 79, 0, 0.45);
  }
  .brand h1 { font-size: 20px; font-weight: 700; letter-spacing: -0.02em; }
  .brand p { font-size: 12px; color: var(--muted); font-family: var(--mono); }
  .header-meta { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  .pill {
    font-size: 12px; font-family: var(--mono); padding: 6px 12px; border-radius: 999px;
    background: var(--surface); border: 1px solid var(--border); color: var(--muted);
  }
  .pill strong { color: var(--text); }
  .pill.orange { border-color: rgba(252, 79, 0, 0.5); color: #FF8A50; background: var(--orange-soft); }

  .kpi-grid {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 16px; margin-bottom: 24px;
  }
  .kpi-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 18px 20px; position: relative; overflow: hidden;
  }
  .kpi-card.highlight { border-color: rgba(252, 79, 0, 0.5); background: linear-gradient(180deg, rgba(252,79,0,0.08), var(--surface)); }
  .kpi-card.savings { border-color: rgba(16, 185, 129, 0.45); background: linear-gradient(180deg, rgba(16,185,129,0.08), var(--surface)); }
  .kpi-label { font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); margin-bottom: 8px; }
  .kpi-value { font-size: 30px; font-weight: 800; letter-spacing: -0.03em; font-family: var(--mono); }
  .kpi-sub { font-size: 12px; color: var(--muted); margin-top: 6px; }
  .grade-row { display: flex; align-items: center; gap: 14px; }
  .grade-badge {
    width: 52px; height: 52px; border-radius: 12px; display: grid; place-items: center;
    font-size: 24px; font-weight: 900; font-family: var(--mono);
  }
  .grade-A { background: var(--emerald-soft); color: var(--emerald); border: 1px solid var(--emerald); }
  .grade-B { background: rgba(56,189,248,0.14); color: var(--blue); border: 1px solid var(--blue); }
  .grade-C { background: var(--amber-soft); color: var(--amber); border: 1px solid var(--amber); }
  .grade-D, .grade-F { background: var(--red-soft); color: var(--red); border: 1px solid var(--red); }

  .main-grid {
    display: grid; grid-template-columns: minmax(0, 1.75fr) minmax(340px, 1fr);
    gap: 18px; margin-bottom: 24px;
  }
  @media (max-width: 1020px) { .main-grid { grid-template-columns: 1fr; } }
  .panel {
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    overflow: hidden; display: flex; flex-direction: column;
  }
  .panel-header {
    display: flex; align-items: center; justify-content: space-between;
    padding: 14px 18px; border-bottom: 1px solid var(--border); background: var(--surface-2);
  }
  .panel-title { font-size: 14px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--orange); box-shadow: 0 0 10px var(--orange); }
  .legend { display: flex; gap: 12px; font-size: 11px; color: var(--muted); flex-wrap: wrap; }
  .legend span { display: inline-flex; align-items: center; gap: 5px; }
  .legend i { width: 9px; height: 9px; border-radius: 50%; display: inline-block; }

  #graph-wrap {
    position: relative; width: 100%; height: 520px;
    background: radial-gradient(circle at 50% 45%, #141418 0%, #09090B 75%);
    overflow: hidden;
  }
  svg#cost-graph { width: 100%; height: 100%; display: block; }
  .edge-path { fill: none; stroke: #3F3F46; stroke-width: 1.8; opacity: 0.8; }
  .edge-path.hot { stroke: var(--orange); stroke-dasharray: 6 4; animation: dash 1.6s linear infinite; opacity: 0.95; }
  @keyframes dash { to { stroke-dashoffset: -20; } }
  .node-group { cursor: pointer; transition: transform 0.15s ease; }
  .node-group:hover .node-circle { stroke-width: 3; }
  .node-group.selected .node-circle { stroke: #FFFFFF; stroke-width: 3.5; }
  .node-label { fill: #FFFFFF; font-size: 11.5px; font-weight: 600; font-family: var(--sans); pointer-events: none; }
  .node-sub { fill: #A1A1AA; font-size: 10px; font-family: var(--mono); pointer-events: none; }
  .layer-label { fill: #52525B; font-size: 10px; font-family: var(--mono); text-transform: uppercase; letter-spacing: 0.12em; }

  .inspector-body { padding: 18px; overflow-y: auto; max-height: 520px; flex: 1; }
  .empty-state { color: var(--muted); font-size: 13px; text-align: center; padding: 60px 16px; }
  .insp-title { font-size: 16px; font-weight: 700; margin-bottom: 4px; }
  .insp-loc { font-family: var(--mono); font-size: 11.5px; color: var(--muted); margin-bottom: 14px; }
  .stat-row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 14px; }
  .stat-box { background: var(--bg); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
  .stat-box .lbl { font-size: 10.5px; color: var(--muted); text-transform: uppercase; }
  .stat-box .val { font-size: 16px; font-weight: 700; font-family: var(--mono); margin-top: 2px; }
  .token-bar { height: 8px; border-radius: 99px; background: #27272A; overflow: hidden; display: flex; margin: 8px 0 6px; }
  .tok-in { background: var(--orange); }
  .tok-cache { background: var(--emerald); }
  .tok-out { background: var(--amber); }
  .tok-legend { display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); font-family: var(--mono); margin-bottom: 14px; }

  .finding-mini {
    background: var(--bg); border: 1px solid var(--border); border-left: 3px solid var(--orange);
    border-radius: 10px; padding: 12px; margin-bottom: 12px;
  }
  .finding-mini.critical { border-left-color: var(--red); }
  .finding-mini h4 { font-size: 12.5px; margin-bottom: 4px; }
  .finding-mini p { font-size: 12px; color: var(--muted); margin-bottom: 8px; }
  pre.code-fix {
    background: #0D0D10; border: 1px solid #27272A; border-radius: 8px;
    padding: 10px; font-family: var(--mono); font-size: 11px; color: #E4E4E7;
    overflow-x: auto; white-space: pre; margin-bottom: 8px;
  }
  .copy-btn {
    background: var(--surface-2); color: var(--text); border: 1px solid var(--border);
    padding: 5px 10px; border-radius: 6px; font-size: 11px; font-family: var(--mono);
    cursor: pointer; transition: all 0.15s;
  }
  .copy-btn:hover { border-color: var(--orange); color: var(--orange); }

  .sim-panel { margin-bottom: 24px; }
  .sim-grid {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 18px; padding: 20px; align-items: center;
  }
  .slider-group label { display: flex; justify-content: space-between; font-size: 12.5px; font-weight: 600; margin-bottom: 8px; }
  .slider-group label span { font-family: var(--mono); color: var(--orange); }
  input[type="range"] {
    width: 100%; accent-color: var(--orange); cursor: pointer; height: 6px;
    background: #27272A; border-radius: 99px;
  }
  .sim-output {
    background: linear-gradient(135deg, rgba(16,185,129,0.14), rgba(252,79,0,0.08));
    border: 1px solid rgba(16,185,129,0.45); border-radius: 12px; padding: 16px; text-align: center;
  }
  .sim-output .lbl { font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--emerald); }
  .sim-output .big { font-size: 28px; font-weight: 900; font-family: var(--mono); color: #FFFFFF; margin: 4px 0; }
  .sim-output .sub { font-size: 11.5px; color: var(--muted); font-family: var(--mono); }

  .filter-bar { display: flex; gap: 8px; flex-wrap: wrap; }
  .filter-btn {
    background: var(--bg); color: var(--muted); border: 1px solid var(--border);
    padding: 5px 11px; border-radius: 999px; font-size: 11.5px; cursor: pointer;
  }
  .filter-btn.active, .filter-btn:hover { border-color: var(--orange); color: var(--text); background: var(--orange-soft); }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th {
    text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--muted); padding: 12px 16px; border-bottom: 1px solid var(--border);
  }
  td { padding: 14px 16px; border-bottom: 1px solid #1F1F23; vertical-align: top; }
  tr:hover td { background: rgba(255,255,255,0.02); }
  .sev {
    display: inline-block; padding: 2px 8px; border-radius: 999px;
    font-size: 10.5px; font-weight: 700; text-transform: uppercase; font-family: var(--mono);
  }
  .sev-critical { background: var(--red-soft); color: var(--red); }
  .sev-high { background: var(--orange-soft); color: #FF7A33; }
  .sev-medium { background: var(--amber-soft); color: var(--amber); }
  .sev-low { background: var(--emerald-soft); color: var(--emerald); }

  .cta-banner {
    margin-top: 28px; border-radius: 16px; padding: 26px 28px;
    background: linear-gradient(135deg, #18181B 0%, #1F120C 100%);
    border: 1px solid rgba(252, 79, 0, 0.45);
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 20px;
  }
  .cta-banner h2 { font-size: 19px; font-weight: 800; margin-bottom: 6px; }
  .cta-banner p { font-size: 13.5px; color: var(--muted); max-width: 680px; }
  .cta-tiers { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 12px; }
  .tier-chip {
    font-family: var(--mono); font-size: 11.5px; padding: 5px 10px; border-radius: 8px;
    background: rgba(255,255,255,0.04); border: 1px solid var(--border); color: #E4E4E7;
  }
  .tier-chip strong { color: var(--orange); }
  .cta-btn {
    background: var(--orange); color: #FFFFFF; text-decoration: none; font-weight: 700;
    padding: 12px 22px; border-radius: 10px; font-size: 14px; white-space: nowrap;
    box-shadow: 0 8px 24px rgba(252, 79, 0, 0.35);
  }
  .cta-btn:hover { background: #FF631A; }
</style>
</head>
<body>
<div class="container">
  <header>
    <div class="brand">
      <div class="logo-badge">D</div>
      <div>
        <h1>Agent Cost Graph <span style="color:var(--orange)">v__VERSION__</span></h1>
        <p>Datamatix.pro · AI Agent Architecture &amp; Token-Bleed Auditor</p>
      </div>
    </div>
    <div class="header-meta">
      <span class="pill">Mode: <strong id="meta-mode"></strong></span>
      <span class="pill">Source: <strong id="meta-source"></strong></span>
      <span class="pill orange">Runs/Day: <strong id="meta-runs"></strong></span>
    </div>
  </header>

  <section class="kpi-grid" id="kpi-strip"></section>

  <section class="main-grid">
    <div class="panel">
      <div class="panel-header">
        <div class="panel-title"><span class="dot"></span> Interactive Architecture &amp; Cost Heat Graph</div>
        <div class="legend">
          <span><i style="background:#38BDF8"></i> Agent</span>
          <span><i style="background:#FC4F00"></i> High-Burn LLM</span>
          <span><i style="background:#10B981"></i> Efficient LLM</span>
          <span><i style="background:#A855F7"></i> Tool / MCP</span>
          <span><i style="background:#F59E0B"></i> Sink</span>
        </div>
      </div>
      <div id="graph-wrap">
        <svg id="cost-graph" viewBox="0 0 920 520" preserveAspectRatio="xMidYMid meet"></svg>
      </div>
    </div>

    <div class="panel">
      <div class="panel-header">
        <div class="panel-title">Node Inspector &amp; One-Click Fixes</div>
        <span class="pill" style="padding:3px 9px;font-size:11px">Click any node</span>
      </div>
      <div class="inspector-body" id="inspector">
        <div class="empty-state">Select a node in the architecture graph to inspect exact file:line location, token breakdown, USD burn, and copyable remediation code.</div>
      </div>
    </div>
  </section>

  <section class="panel sim-panel">
    <div class="panel-header">
      <div class="panel-title"><span class="dot" style="background:var(--emerald);box-shadow:0 0 10px var(--emerald)"></span> Interactive What-If Savings Simulator</div>
      <span style="font-size:12px;color:var(--muted)">Drag sliders to model FinOps ROI in real time</span>
    </div>
    <div class="sim-grid">
      <div class="slider-group">
        <label>Daily Agent Runs <span id="sim-runs-val">1,000/day</span></label>
        <input id="sim-runs" type="range" min="100" max="25000" step="100" value="1000" />
      </div>
      <div class="slider-group">
        <label>Prompt Cache Hit Rate <span id="sim-cache-val">75%</span></label>
        <input id="sim-cache" type="range" min="0" max="95" step="5" value="75" />
      </div>
      <div class="slider-group">
        <label>Tiered Model Router Offload <span id="sim-router-val">60%</span></label>
        <input id="sim-router" type="range" min="0" max="90" step="5" value="60" />
      </div>
      <div class="sim-output">
        <div class="lbl">Simulated Annual Savings</div>
        <div class="big" id="sim-annual-save">$0</div>
        <div class="sub" id="sim-spend-line">Current $0/yr → Optimized $0/yr</div>
      </div>
    </div>
  </section>

  <section class="panel">
    <div class="panel-header">
      <div class="panel-title">Prioritized Token-Bleed Fix Backlog</div>
      <div class="filter-bar" id="filter-bar">
        <button class="filter-btn active" data-sev="all">All</button>
        <button class="filter-btn" data-sev="critical">Critical</button>
        <button class="filter-btn" data-sev="high">High</button>
        <button class="filter-btn" data-sev="medium">Medium</button>
      </div>
    </div>
    <div style="overflow-x:auto">
      <table>
        <thead>
          <tr>
            <th>Severity</th>
            <th>Finding &amp; Location</th>
            <th>Model</th>
            <th>Annual Waste</th>
            <th>Recommended Fix</th>
          </tr>
        </thead>
        <tbody id="backlog-body"></tbody>
      </table>
    </div>
  </section>

  <footer class="cta-banner">
    <div>
      <h2>Cut Production Agent Bills by 55%–80% in 14 Days</h2>
      <p>Built by <strong>Datamatix.pro</strong>. Pair this open-source MIT auditor with our production FinOps packs or book a 14-Day Forward-Deployed Engineering (FDE) Cost-Cut Sprint to implement tiered routing, prompt caching, and hard budget circuit breakers.</p>
      <div class="cta-tiers">
        <span class="tier-chip"><strong>$99</strong> Agent FinOps Playbook</span>
        <span class="tier-chip"><strong>$297</strong> Pro CI Budget-Gate Pack</span>
        <span class="tier-chip"><strong>$999</strong> Multi-Repo Architecture Audit</span>
        <span class="tier-chip"><strong>$2,970</strong> 14-Day FDE Cost-Cut Sprint</span>
      </div>
    </div>
    <a class="cta-btn" href="https://datamatix.pro" target="_blank" rel="noopener">Book Sprint at Datamatix.pro →</a>
  </footer>
</div>

<script>
const REPORT = __REPORT_JSON__;

function fmtUSD(n) {
  return "$" + Math.round(n).toLocaleString("en-US");
}
function esc(s) {
  return String(s || "").replace(/[&<>"]/g, function(c) {
    return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];
  });
}

document.getElementById("meta-mode").textContent = REPORT.source_mode.toUpperCase();
document.getElementById("meta-source").textContent = REPORT.source_path;
document.getElementById("meta-runs").textContent = REPORT.summary.runs_per_day.toLocaleString("en-US");

(function renderKPIs() {
  const s = REPORT.summary;
  const gradeLetter = s.grade.charAt(0);
  const el = document.getElementById("kpi-strip");
  el.innerHTML =
    '<div class="kpi-card">' +
      '<div class="kpi-label">Efficiency Score</div>' +
      '<div class="grade-row">' +
        '<div class="grade-badge grade-' + gradeLetter + '">' + esc(s.grade) + '</div>' +
        '<div><div class="kpi-value">' + s.efficiency_score + '<span style="font-size:15px;color:var(--muted)">/100</span></div>' +
        '<div class="kpi-sub">' + s.total_llm_calls + ' LLM call sites · ' + s.total_nodes + ' graph nodes</div></div>' +
      '</div>' +
    '</div>' +
    '<div class="kpi-card highlight">' +
      '<div class="kpi-label">Current Annual Spend</div>' +
      '<div class="kpi-value" style="color:#FF7A33">' + fmtUSD(s.current_annual_usd) + '</div>' +
      '<div class="kpi-sub">' + fmtUSD(s.current_monthly_usd) + ' / month at ' + s.runs_per_day.toLocaleString("en-US") + ' runs/day</div>' +
    '</div>' +
    '<div class="kpi-card savings">' +
      '<div class="kpi-label">Recoverable Annual Savings</div>' +
      '<div class="kpi-value" style="color:var(--emerald)">' + fmtUSD(s.annual_savings_usd) + '</div>' +
      '<div class="kpi-sub">-' + s.savings_pct.toFixed(1) + '% spend → ' + fmtUSD(s.optimized_annual_usd) + '/yr optimized</div>' +
    '</div>' +
    '<div class="kpi-card">' +
      '<div class="kpi-label">Token-Bleed Findings</div>' +
      '<div class="kpi-value">' + s.total_findings + '</div>' +
      '<div class="kpi-sub"><span style="color:var(--red)">' + s.critical_findings + ' critical</span> · <span style="color:#FF7A33">' + s.high_findings + ' high</span> · <span style="color:var(--amber)">' + s.medium_findings + ' medium</span></div>' +
    '</div>';
})();

const posMap = {};
(function renderGraph() {
  const svg = document.getElementById("cost-graph");
  const layers = {
    agent: { x: 130, title: "AGENTS", nodes: [] },
    llm_call: { x: 420, title: "LLM CALL SITES", nodes: [] },
    tool: { x: 700, title: "TOOLS & MCP", nodes: [] },
    sink: { x: 855, title: "SINKS", nodes: [] }
  };
  REPORT.nodes.forEach(function(n) {
    if (n.kind === "agent") layers.agent.nodes.push(n);
    else if (n.kind === "llm_call") layers.llm_call.nodes.push(n);
    else if (n.kind === "tool" || n.kind === "mcp_server") layers.tool.nodes.push(n);
    else layers.sink.nodes.push(n);
  });
  layers.llm_call.nodes.sort(function(a, b) { return b.monthly_cost_usd - a.monthly_cost_usd; });

  const H = 500;
  Object.keys(layers).forEach(function(k) {
    const L = layers[k];
    const count = L.nodes.length;
    L.nodes.forEach(function(n, idx) {
      const y = count === 1 ? H / 2 + 10 : 68 + (idx * (H - 96)) / Math.max(1, count - 1);
      posMap[n.id] = { x: L.x, y: y };
    });
  });

  let html = '<defs>' +
    '<radialGradient id="glow-hot"><stop offset="0%" stop-color="#FC4F00" stop-opacity="0.55"/><stop offset="100%" stop-color="#FC4F00" stop-opacity="0"/></radialGradient>' +
    '<radialGradient id="glow-crit"><stop offset="0%" stop-color="#EF4444" stop-opacity="0.65"/><stop offset="100%" stop-color="#EF4444" stop-opacity="0"/></radialGradient>' +
    '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M 0 1 L 10 5 L 0 9 z" fill="#52525B"/></marker>' +
    '</defs>';

  Object.keys(layers).forEach(function(k) {
    const L = layers[k];
    if (L.nodes.length > 0) {
      html += '<text class="layer-label" x="' + L.x + '" y="24" text-anchor="middle">' + L.title + '</text>';
    }
  });

  REPORT.edges.forEach(function(e) {
    const a = posMap[e.source];
    const b = posMap[e.target];
    if (!a || !b) return;
    const mx = (a.x + b.x) / 2;
    const d = "M " + a.x + " " + a.y + " C " + mx + " " + a.y + ", " + mx + " " + b.y + ", " + b.x + " " + b.y;
    const hot = e.kind === "loops_to" || e.calls_per_run > 1.5 ? " hot" : "";
    html += '<path class="edge-path' + hot + '" d="' + d + '" marker-end="url(#arrow)" />';
  });

  REPORT.nodes.forEach(function(n) {
    const p = posMap[n.id];
    if (!p) return;
    let r = 16;
    let fill = "#18181B";
    let stroke = "#38BDF8";
    if (n.kind === "llm_call") {
      r = 16 + Math.round(n.heat * 18);
      if (n.heat >= 0.7) { stroke = "#EF4444"; fill = "#2A1215"; }
      else if (n.heat >= 0.35) { stroke = "#FC4F00"; fill = "#29150B"; }
      else { stroke = "#10B981"; fill = "#0D241C"; }
    } else if (n.kind === "tool" || n.kind === "mcp_server") {
      r = 14; stroke = "#A855F7"; fill = "#1E1429";
    } else if (n.kind === "sink") {
      r = 14; stroke = "#F59E0B"; fill = "#261E0D";
    }

    html += '<g class="node-group" data-id="' + esc(n.id) + '" transform="translate(' + p.x + ',' + p.y + ')">';
    if (n.kind === "llm_call" && n.heat >= 0.35) {
      const gid = n.heat >= 0.7 ? "glow-crit" : "glow-hot";
      html += '<circle r="' + (r + 18) + '" fill="url(#' + gid + ')" />';
    }
    html += '<circle class="node-circle" r="' + r + '" fill="' + fill + '" stroke="' + stroke + '" stroke-width="2.2" />';
    const shortLbl = n.label.length > 26 ? n.label.slice(0, 24) + "…" : n.label;
    html += '<text class="node-label" y="' + (r + 15) + '" text-anchor="middle">' + esc(shortLbl) + '</text>';
    if (n.kind === "llm_call") {
      html += '<text class="node-sub" y="' + (r + 28) + '" text-anchor="middle">' + fmtUSD(n.monthly_cost_usd) + '/mo · ' + esc(n.model) + '</text>';
    }
    html += '</g>';
  });

  svg.innerHTML = html;

  svg.querySelectorAll(".node-group").forEach(function(g) {
    g.addEventListener("click", function() {
      svg.querySelectorAll(".node-group").forEach(function(x) { x.classList.remove("selected"); });
      g.classList.add("selected");
      showInspector(g.getAttribute("data-id"));
    });
  });

  if (layers.llm_call.nodes.length > 0) {
    const topId = layers.llm_call.nodes[0].id;
    const topEl = svg.querySelector('.node-group[data-id="' + topId + '"]');
    if (topEl) topEl.classList.add("selected");
    showInspector(topId);
  }
})();

function showInspector(nodeId) {
  const n = REPORT.nodes.find(function(x) { return x.id === nodeId; });
  if (!n) return;
  const nodeFindings = REPORT.findings.filter(function(f) { return f.node_id === nodeId; });
  const totalTok = Math.max(1, n.avg_input_tokens + n.avg_output_tokens);
  const uncachedIn = Math.max(0, n.avg_input_tokens - n.avg_cached_tokens);
  const inPct = (uncachedIn / totalTok) * 100;
  const cachePct = (n.avg_cached_tokens / totalTok) * 100;
  const outPct = (n.avg_output_tokens / totalTok) * 100;

  let html = '<div class="insp-title">' + esc(n.label) + '</div>' +
    '<div class="insp-loc">' + esc(n.kind.toUpperCase()) + (n.file ? ' · ' + esc(n.file) + ':' + n.line : '') + '</div>';

  if (n.kind === "llm_call") {
    html += '<div class="stat-row">' +
      '<div class="stat-box"><div class="lbl">Monthly Burn</div><div class="val" style="color:#FF7A33">' + fmtUSD(n.monthly_cost_usd) + '</div></div>' +
      '<div class="stat-box"><div class="lbl">Recoverable / Mo</div><div class="val" style="color:var(--emerald)">' + fmtUSD(n.potential_monthly_savings_usd) + '</div></div>' +
      '<div class="stat-box"><div class="lbl">Model / Tier</div><div class="val" style="font-size:13px">' + esc(n.model) + ' (' + esc(n.model_tier) + ')</div></div>' +
      '<div class="stat-box"><div class="lbl">Calls / Run</div><div class="val">' + n.calls_per_run + 'x</div></div>' +
    '</div>' +
    '<div style="font-size:11px;color:var(--muted);text-transform:uppercase">Avg Token Mix / Call</div>' +
    '<div class="token-bar">' +
      '<div class="tok-in" style="width:' + inPct.toFixed(1) + '%"></div>' +
      '<div class="tok-cache" style="width:' + cachePct.toFixed(1) + '%"></div>' +
      '<div class="tok-out" style="width:' + outPct.toFixed(1) + '%"></div>' +
    '</div>' +
    '<div class="tok-legend">' +
      '<span>In: ' + uncachedIn.toLocaleString() + '</span>' +
      '<span>Cached: ' + n.avg_cached_tokens.toLocaleString() + '</span>' +
      '<span>Out: ' + n.avg_output_tokens.toLocaleString() + '</span>' +
    '</div>';
  }

  if (nodeFindings.length === 0) {
    html += '<div style="padding:14px;border-radius:10px;background:var(--emerald-soft);color:var(--emerald);font-size:12.5px">No token-bleed anti-patterns detected on this node.</div>';
  } else {
    nodeFindings.forEach(function(f, i) {
      html += '<div class="finding-mini ' + esc(f.severity) + '">' +
        '<h4>[' + esc(f.id) + '] ' + esc(f.title) + '</h4>' +
        '<p>' + esc(f.explanation) + ' <strong>(' + fmtUSD(f.annual_waste_usd) + '/yr waste)</strong></p>' +
        '<pre class="code-fix" id="fix-' + i + '">' + esc(f.fix_code) + '</pre>' +
        '<button class="copy-btn" onclick="copyFix('fix-' + i + '', this)">Copy Fix Snippet</button>' +
      '</div>';
    });
  }
  document.getElementById("inspector").innerHTML = html;
}

window.copyFix = function(elId, btn) {
  const txt = document.getElementById(elId).textContent;
  if (navigator.clipboard) {
    navigator.clipboard.writeText(txt).then(function() {
      btn.textContent = "Copied!";
      setTimeout(function() { btn.textContent = "Copy Fix Snippet"; }, 1400);
    });
  }
};

(function initSimulator() {
  const runsEl = document.getElementById("sim-runs");
  const cacheEl = document.getElementById("sim-cache");
  const routerEl = document.getElementById("sim-router");
  runsEl.value = Math.min(25000, Math.max(100, REPORT.summary.runs_per_day));

  function recalc() {
    const simRuns = Number(runsEl.value);
    const cacheRate = Number(cacheEl.value) / 100;
    const routerRate = Number(routerEl.value) / 100;
    document.getElementById("sim-runs-val").textContent = simRuns.toLocaleString("en-US") + "/day";
    document.getElementById("sim-cache-val").textContent = Math.round(cacheRate * 100) + "%";
    document.getElementById("sim-router-val").textContent = Math.round(routerRate * 100) + "%";

    const scale = simRuns / Math.max(1, REPORT.summary.runs_per_day);
    const curAnnual = REPORT.summary.current_annual_usd * scale;
    const baseStructRatio = Math.min(0.45, (REPORT.summary.savings_pct / 100) * 0.55);
    const dynamicRatio = Math.min(0.84, baseStructRatio + cacheRate * 0.22 + routerRate * 0.34);
    const savedAnnual = curAnnual * dynamicRatio;
    const optAnnual = Math.max(0, curAnnual - savedAnnual);

    document.getElementById("sim-annual-save").textContent = fmtUSD(savedAnnual) + "/yr";
    document.getElementById("sim-spend-line").textContent =
      "Current " + fmtUSD(curAnnual) + "/yr → Optimized " + fmtUSD(optAnnual) + "/yr (-" + (dynamicRatio * 100).toFixed(0) + "%)";
  }

  runsEl.addEventListener("input", recalc);
  cacheEl.addEventListener("input", recalc);
  routerEl.addEventListener("input", recalc);
  recalc();
})();

function renderBacklog(sevFilter) {
  const tbody = document.getElementById("backlog-body");
  const rows = REPORT.findings.filter(function(f) {
    return sevFilter === "all" || f.severity === sevFilter;
  });
  if (rows.length === 0) {
    tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:var(--muted);padding:28px">No findings match this filter.</td></tr>';
    return;
  }
  tbody.innerHTML = rows.map(function(f) {
    return '<tr>' +
      '<td><span class="sev sev-' + esc(f.severity) + '">' + esc(f.severity) + '</span></td>' +
      '<td><strong>' + esc(f.title) + '</strong><div style="font-size:11.5px;color:var(--muted);font-family:var(--mono);margin-top:3px">' + esc(f.node_label) + (f.file ? ' · ' + esc(f.file) + ':' + f.line : '') + '</div></td>' +
      '<td style="font-family:var(--mono);font-size:12px">' + esc(f.model) + '</td>' +
      '<td style="font-family:var(--mono);font-weight:700;color:#FF7A33">' + fmtUSD(f.annual_waste_usd) + '/yr<div style="font-size:11px;color:var(--muted);font-weight:400">' + fmtUSD(f.monthly_waste_usd) + '/mo (-' + f.savings_pct + '%)</div></td>' +
      '<td style="font-size:12.5px;color:#E4E4E7">' + esc(f.fix_summary) + '</td>' +
    '</tr>';
  }).join("");
}

document.getElementById("filter-bar").addEventListener("click", function(ev) {
  if (!ev.target.classList.contains("filter-btn")) return;
  document.querySelectorAll(".filter-btn").forEach(function(b) { b.classList.remove("active"); });
  ev.target.classList.add("active");
  renderBacklog(ev.target.getAttribute("data-sev"));
});
renderBacklog("all");
</script>
</body>
</html>
"""


def render_html_report(report: GraphReport) -> str:
    """Render a self-contained interactive HTML report string."""
    payload = json.dumps(report.to_dict(), separators=(",", ":")).replace("</", r"<\/")
    return (
        HTML_TEMPLATE.replace("__VERSION__", report.tool_version)
        .replace("__REPORT_JSON__", payload)
    )


def write_html_report(report: GraphReport, output_path: str | Path) -> Path:
    """Write the interactive HTML report to disk."""
    out = Path(output_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html_report(report), encoding="utf-8")
    return out


def write_json_report(report: GraphReport, output_path: str | Path) -> Path:
    """Write the structured JSON report to disk."""
    out = Path(output_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")
    return out
