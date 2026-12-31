"""JSONL LLM/Agent trace analyzer and built-in enterprise multi-agent demo."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from .models import GraphEdge, RawCallSignal
from .pricing import resolve_model


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]+", "_", value).strip("_").lower() or "node"


def parse_trace_events(events: list[dict[str, Any]]) -> tuple[list[RawCallSignal], list[GraphEdge]]:
    """Aggregate raw trace events into RawCallSignals and GraphEdges."""
    if not events:
        return [], []

    run_ids = {str(ev.get("run_id") or ev.get("trace_id") or "run_1") for ev in events}
    num_runs = max(1, len(run_ids))

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    tool_links: dict[tuple[str, str], int] = defaultdict(int)
    parent_links: dict[tuple[str, str], int] = defaultdict(int)
    sink_links: dict[tuple[str, str], int] = defaultdict(int)
    runs_per_agent_calls: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for ev in events:
        run_id = str(ev.get("run_id") or ev.get("trace_id") or "run_1")
        agent = str(ev.get("agent") or ev.get("span_name") or ev.get("node") or "Agent")
        kind = str(ev.get("kind") or ev.get("node_type") or "llm_call").lower()

        if kind in ("tool", "mcp_server"):
            parent = str(ev.get("parent_agent") or "Orchestrator")
            tool_links[(parent, agent)] += 1
            continue
        if kind == "sink":
            parent = str(ev.get("parent_agent") or "Orchestrator")
            sink_links[(parent, agent)] += 1
            continue

        grouped[agent].append(ev)
        runs_per_agent_calls[agent][run_id] += 1

        parent = ev.get("parent_agent")
        if parent and str(parent) != agent:
            parent_links[(str(parent), agent)] += 1

        for tname in ev.get("tools", []) or []:
            tool_links[(agent, str(tname))] += 1
        if ev.get("tool_name"):
            tool_links[(agent, str(ev["tool_name"]))] += 1
        if ev.get("sink"):
            sink_links[(agent, str(ev["sink"]))] += 1

    signals: list[RawCallSignal] = []
    edges: list[GraphEdge] = []
    agent_id_map: dict[str, str] = {}

    referenced_parents = {p for (p, _) in parent_links} | {p for (p, _) in tool_links} | {p for (p, _) in sink_links}
    for parent in sorted(referenced_parents):
        if parent not in grouped:
            pid = f"agent_{_slug(parent)}"
            agent_id_map[parent] = pid
            signals.append(
                RawCallSignal(
                    id=pid,
                    label=parent,
                    kind="agent",
                    framework="Trace",
                )
            )

    for agent_name, evs in grouped.items():
        node_id = f"llm_{_slug(agent_name)}"
        agent_id_map[agent_name] = node_id

        models = [str(e.get("model") or "gpt-4o") for e in evs]
        dominant_model = max(set(models), key=models.count)
        spec = resolve_model(dominant_model)

        inputs = [float(e.get("input_tokens") or e.get("prompt_tokens") or 0) for e in evs]
        cached = [
            float(e.get("cached_tokens") or e.get("cache_read_input_tokens") or 0) for e in evs
        ]
        outputs = [
            float(e.get("output_tokens") or e.get("completion_tokens") or 0) for e in evs
        ]
        sys_tokens = [float(e.get("system_prompt_tokens") or 0) for e in evs]
        retries = [float(e.get("retry_count") or e.get("retries") or 0) for e in evs]
        latencies = [float(e.get("latency_ms") or 0) for e in evs]

        avg_in = sum(inputs) / len(inputs)
        avg_cached = sum(cached) / len(cached)
        avg_out = sum(outputs) / len(outputs)
        avg_sys = sum(sys_tokens) / len(sys_tokens)
        avg_retries = sum(retries) / len(retries)
        calls_per_run = len(evs) / num_runs

        growth_ratios: list[float] = []
        by_run: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for e in evs:
            by_run[str(e.get("run_id") or e.get("trace_id") or "run_1")].append(e)
        for r_evs in by_run.values():
            if len(r_evs) >= 2:
                ordered = sorted(r_evs, key=lambda x: int(x.get("turn_index") or x.get("step") or 0))
                first_in = float(ordered[0].get("input_tokens") or ordered[0].get("prompt_tokens") or 1)
                last_in = float(ordered[-1].get("input_tokens") or ordered[-1].get("prompt_tokens") or first_in)
                if first_in > 0:
                    growth_ratios.append(last_in / first_in)
        context_growth = max(growth_ratios) if growth_ratios else 1.0

        max_calls_in_run = max(runs_per_agent_calls[agent_name].values(), default=1)
        is_unbounded = avg_retries >= 1.5 or any(bool(e.get("unbounded_loop")) for e in evs)
        retry_mult = 1.0 + avg_retries if avg_retries > 0 else (3.5 if is_unbounded else 1.0)
        seq_len = max_calls_in_run if (max_calls_in_run >= 2 and not is_unbounded and context_growth < 1.8) else 1

        has_cache = avg_cached > 0 or any(bool(e.get("has_prompt_cache")) for e in evs)
        has_max_tokens = all(bool(e.get("max_tokens_set", True)) for e in evs)
        if avg_out >= 1400 and not any("max_tokens_set" in e for e in evs):
            has_max_tokens = False

        task_hint = str(evs[0].get("task_type") or "")
        file_ref = str(evs[0].get("file") or "trace.jsonl")
        line_ref = int(evs[0].get("line") or 0)

        signals.append(
            RawCallSignal(
                id=node_id,
                label=agent_name,
                kind="llm_call",
                file=file_ref,
                line=line_ref,
                model=spec.name,
                provider=spec.provider,
                avg_input_tokens=avg_in,
                avg_cached_tokens=avg_cached,
                avg_output_tokens=avg_out,
                system_prompt_tokens=avg_sys,
                calls_per_run=calls_per_run,
                has_prompt_cache=has_cache,
                has_max_tokens=has_max_tokens,
                has_structured_output=any(bool(e.get("structured_output")) for e in evs),
                in_unbounded_loop=is_unbounded,
                retry_multiplier=retry_mult,
                context_growth_ratio=context_growth,
                appends_raw_history=context_growth >= 2.0,
                sequential_chain_len=seq_len,
                task_hint=task_hint,
                framework="Trace",
                metadata={
                    "avg_latency_ms": round(sum(latencies) / max(1, len(latencies)), 1),
                    "observed_calls": len(evs),
                    "observed_runs": num_runs,
                },
            )
        )

    for (parent, child), count in parent_links.items():
        if parent in agent_id_map and child in agent_id_map:
            cpr = count / num_runs
            edges.append(
                GraphEdge(
                    source=agent_id_map[parent],
                    target=agent_id_map[child],
                    label=f"{cpr:.1f}x/run" if cpr != 1.0 else "invokes",
                    kind="calls_llm",
                    calls_per_run=cpr,
                )
            )

    seen_tools: set[str] = set()
    for (owner, tool_name), count in tool_links.items():
        if owner not in agent_id_map:
            continue
        is_mcp = "mcp" in tool_name.lower()
        kind = "mcp_server" if is_mcp else "tool"
        tid = f"{kind}_{_slug(tool_name)}"
        if tid not in seen_tools:
            seen_tools.add(tid)
            signals.append(
                RawCallSignal(id=tid, label=tool_name, kind=kind, framework="MCP" if is_mcp else "Tool")
            )
        edges.append(
            GraphEdge(
                source=agent_id_map[owner],
                target=tid,
                label="MCP" if is_mcp else "tool",
                kind="uses_tool",
                calls_per_run=count / num_runs,
            )
        )

    seen_sinks: set[str] = set()
    for (owner, sink_name), count in sink_links.items():
        if owner not in agent_id_map:
            continue
        sid = f"sink_{_slug(sink_name)}"
        if sid not in seen_sinks:
            seen_sinks.add(sid)
            signals.append(
                RawCallSignal(id=sid, label=sink_name, kind="sink", framework="Sink")
            )
        edges.append(
            GraphEdge(
                source=agent_id_map[owner],
                target=sid,
                label="writes",
                kind="writes_sink",
                calls_per_run=count / num_runs,
            )
        )

    return signals, edges


def analyze_trace_file(path: str | Path) -> tuple[list[RawCallSignal], list[GraphEdge]]:
    """Read a JSONL trace file and return RawCallSignals and GraphEdges."""
    fpath = Path(path).resolve()
    if not fpath.exists():
        raise FileNotFoundError(f"Trace file not found: {fpath}")
    events: list[dict[str, Any]] = []
    with fpath.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {lineno} of {fpath}: {exc}") from exc
            if isinstance(obj, dict):
                events.append(obj)
    return parse_trace_events(events)


def generate_demo_trace_events() -> list[dict[str, Any]]:
    """Generate a rich enterprise multi-agent SaaS trace demonstrating all 6 Token-Bleed anti-patterns."""
    events: list[dict[str, Any]] = []
    for run_idx in range(1, 4):
        run_id = f"demo-run-{run_idx:03d}"
        events.append(
            {
                "run_id": run_id,
                "parent_agent": "RevenueOpsOrchestrator",
                "agent": "IntakeRouterAgent",
                "model": "gpt-4o",
                "input_tokens": 1450,
                "cached_tokens": 0,
                "output_tokens": 85,
                "system_prompt_tokens": 720,
                "latency_ms": 640,
                "task_type": "classify",
                "max_tokens_set": True,
                "file": "agents/intake_router.py",
                "line": 42,
            }
        )
        events.append(
            {
                "run_id": run_id,
                "parent_agent": "RevenueOpsOrchestrator",
                "agent": "KnowledgeRetrievalAgent",
                "model": "claude-3-5-sonnet",
                "input_tokens": 8200,
                "cached_tokens": 0,
                "output_tokens": 620,
                "system_prompt_tokens": 6800,
                "latency_ms": 1480,
                "tools": ["zendesk_mcp"],
                "max_tokens_set": True,
                "file": "agents/knowledge_rag.py",
                "line": 88,
            }
        )
        for attempt in range(1, 5):
            events.append(
                {
                    "run_id": run_id,
                    "parent_agent": "RevenueOpsOrchestrator",
                    "agent": "SQLAnalyticsAgent",
                    "model": "gpt-4o",
                    "input_tokens": 2400 + attempt * 350,
                    "cached_tokens": 0,
                    "output_tokens": 520,
                    "system_prompt_tokens": 1100,
                    "retry_count": 3.2,
                    "unbounded_loop": True,
                    "turn_index": attempt,
                    "latency_ms": 1120,
                    "tools": ["postgres_query_tool"],
                    "max_tokens_set": True,
                    "file": "agents/sql_analyst.py",
                    "line": 119,
                }
            )
        for turn in range(1, 5):
            events.append(
                {
                    "run_id": run_id,
                    "parent_agent": "RevenueOpsOrchestrator",
                    "agent": "TicketResearchAgent",
                    "model": "claude-3-5-sonnet",
                    "input_tokens": 2100 + (turn - 1) * 4400,
                    "cached_tokens": 0,
                    "output_tokens": 410,
                    "system_prompt_tokens": 900,
                    "turn_index": turn,
                    "latency_ms": 1350,
                    "tools": ["crm_lookup", "stripe_billing_mcp"],
                    "max_tokens_set": True,
                    "file": "agents/ticket_researcher.py",
                    "line": 67,
                }
            )
        for step in range(1, 4):
            events.append(
                {
                    "run_id": run_id,
                    "parent_agent": "RevenueOpsOrchestrator",
                    "agent": "ComplianceFormatterAgent",
                    "model": "claude-3-5-sonnet",
                    "input_tokens": 1950,
                    "cached_tokens": 0,
                    "output_tokens": 310,
                    "system_prompt_tokens": 850,
                    "turn_index": step,
                    "task_type": "format",
                    "latency_ms": 790,
                    "max_tokens_set": True,
                    "file": "agents/compliance_formatter.py",
                    "line": 54,
                }
            )
        events.append(
            {
                "run_id": run_id,
                "parent_agent": "RevenueOpsOrchestrator",
                "agent": "ExecutiveSummaryAgent",
                "model": "claude-opus-4",
                "input_tokens": 3600,
                "cached_tokens": 0,
                "output_tokens": 2350,
                "system_prompt_tokens": 950,
                "latency_ms": 3420,
                "max_tokens_set": False,
                "sink": "slack_exec_digest_sink",
                "file": "agents/executive_summary.py",
                "line": 103,
            }
        )
    return events


def build_demo_raw_graph() -> tuple[list[RawCallSignal], list[GraphEdge]]:
    """Return RawCallSignals and GraphEdges for the built-in enterprise SaaS demo."""
    return parse_trace_events(generate_demo_trace_events())
