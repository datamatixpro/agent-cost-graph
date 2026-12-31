"""Token-Bleed Anti-Pattern Detection & ROI Economics Engine."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .models import (
    ANTI_PATTERN_LABELS,
    AntiPatternId,
    EconomicsSummary,
    Finding,
    GraphEdge,
    GraphNode,
    GraphReport,
    RawCallSignal,
)
from .pricing import calculate_call_cost, resolve_model


def _grade_from_score(score: int) -> str:
    if score >= 95:
        return "A+"
    if score >= 88:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    if score >= 45:
        return "D"
    return "F"


def _severity_from_annual_waste(annual_usd: float, base: str = "medium") -> str:
    rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    if annual_usd >= 25_000:
        return "critical"
    if annual_usd >= 6_000:
        return "high" if rank["high"] >= rank[base] else base
    if annual_usd >= 1_200:
        return "medium" if rank["medium"] >= rank[base] else base
    return base


def _detect_node_findings(
    sig: RawCallSignal,
    monthly_runs: int,
    monthly_cost: float,
    finding_counter: list[int],
) -> list[Finding]:
    """Run all 6 Token-Bleed anti-pattern detectors on a single LLM call node."""
    if sig.kind != "llm_call" or monthly_cost <= 0:
        return []

    spec = resolve_model(sig.model)
    findings: list[Finding] = []
    calls_per_month = monthly_runs * sig.calls_per_run

    def next_id() -> str:
        finding_counter[0] += 1
        return f"ACG-{finding_counter[0]:03d}"

    # 1. FRONTIER_OVERKILL
    is_simple_task = bool(sig.task_hint) or (sig.avg_output_tokens <= 220 and sig.avg_input_tokens <= 2500)
    if spec.tier == "frontier" and is_simple_task:
        fast_alt = spec.recommended_fast_alt
        alt_call_cost = calculate_call_cost(
            fast_alt, sig.avg_input_tokens, sig.avg_output_tokens, sig.avg_cached_tokens
        )
        alt_monthly = alt_call_cost * calls_per_month
        waste_monthly = max(0.0, monthly_cost - alt_monthly)
        if waste_monthly >= 15.0:
            pct = min(92.0, (waste_monthly / monthly_cost) * 100.0)
            annual = waste_monthly * 12.0
            findings.append(
                Finding(
                    id=next_id(),
                    anti_pattern=AntiPatternId.FRONTIER_OVERKILL.value,
                    severity=_severity_from_annual_waste(annual, "high"),
                    title=f"Frontier Overkill: {spec.name} used for '{sig.task_hint or 'low-complexity'}' task",
                    node_id=sig.id,
                    node_label=sig.label,
                    file=sig.file,
                    line=sig.line,
                    model=spec.name,
                    monthly_waste_usd=round(waste_monthly, 2),
                    annual_waste_usd=round(annual, 2),
                    savings_pct=round(pct, 1),
                    explanation=(
                        f"Node '{sig.label}' calls frontier model {spec.name} (${spec.input_per_1m:.2f}/1M in, "
                        f"${spec.output_per_1m:.2f}/1M out) for a deterministic/simple task. Routing to {fast_alt} "
                        f"preserves accuracy while cutting spend by {pct:.0f}%."
                    ),
                    fix_summary=f"Route '{sig.label}' to {fast_alt} via tiered model routing (e.g. Datamatix llm-router-lite).",
                    fix_code=(
                        f"# Route simple '{sig.task_hint or 'classification'}' calls to fast tier\n"
                        f"MODEL = \"{fast_alt}\"  # was \"{spec.name}\" (-{pct:.0f}% cost)\n"
                        f"response = client.chat.completions.create(\n"
                        f"    model=MODEL,\n"
                        f"    messages=messages,\n"
                        f"    max_tokens=256,\n"
                        f")"
                    ),
                )
            )

    # 2. UNCACHED_SYSTEM_PROMPT
    static_prefix = max(
        sig.system_prompt_tokens,
        sig.avg_input_tokens * 0.45 if (not sig.has_prompt_cache and sig.avg_input_tokens >= 2500) else 0.0,
    )
    if (not sig.has_prompt_cache) and static_prefix >= 1000 and sig.avg_cached_tokens < static_prefix * 0.2:
        cacheable_tokens = min(static_prefix * 0.85, sig.avg_input_tokens * 0.85)
        cached_call_cost = calculate_call_cost(
            spec.name, sig.avg_input_tokens, sig.avg_output_tokens, cacheable_tokens
        )
        waste_monthly = max(0.0, monthly_cost - cached_call_cost * calls_per_month)
        if waste_monthly >= 15.0:
            pct = (waste_monthly / monthly_cost) * 100.0
            annual = waste_monthly * 12.0
            findings.append(
                Finding(
                    id=next_id(),
                    anti_pattern=AntiPatternId.UNCACHED_SYSTEM_PROMPT.value,
                    severity=_severity_from_annual_waste(annual, "high"),
                    title=f"Uncached Static System Prompt (~{int(static_prefix):,} tokens resent every call)",
                    node_id=sig.id,
                    node_label=sig.label,
                    file=sig.file,
                    line=sig.line,
                    model=spec.name,
                    monthly_waste_usd=round(waste_monthly, 2),
                    annual_waste_usd=round(annual, 2),
                    savings_pct=round(pct, 1),
                    explanation=(
                        f"'{sig.label}' sends ~{int(static_prefix):,} uncached static prefix tokens on every invocation "
                        f"at full input rate (${spec.input_per_1m:.2f}/1M instead of ${spec.cached_input_per_1m:.2f}/1M cached)."
                    ),
                    fix_summary="Enable ephemeral prompt caching on static system instructions and shared few-shot context.",
                    fix_code=(
                        "# Enable prompt caching for static system instructions\n"
                        "system = [{\n"
                        "    \"type\": \"text\",\n"
                        "    \"text\": STATIC_SYSTEM_PROMPT,\n"
                        "    \"cache_control\": {\"type\": \"ephemeral\"},\n"
                        "}]"
                    ),
                )
            )

    # 3. UNBOUNDED_LOOP
    if sig.in_unbounded_loop or sig.retry_multiplier >= 2.0:
        excess_ratio = max(0.45, min(0.75, (sig.retry_multiplier - 1.2) / max(sig.retry_multiplier, 1.5)))
        waste_monthly = monthly_cost * excess_ratio
        if waste_monthly >= 15.0:
            annual = waste_monthly * 12.0
            findings.append(
                Finding(
                    id=next_id(),
                    anti_pattern=AntiPatternId.UNBOUNDED_LOOP.value,
                    severity=_severity_from_annual_waste(annual, "critical"),
                    title=f"Unbounded Retry / Reflection Loop ({sig.retry_multiplier:.1f}x call amplification)",
                    node_id=sig.id,
                    node_label=sig.label,
                    file=sig.file,
                    line=sig.line,
                    model=spec.name,
                    monthly_waste_usd=round(waste_monthly, 2),
                    annual_waste_usd=round(annual, 2),
                    savings_pct=round(excess_ratio * 100.0, 1),
                    explanation=(
                        f"'{sig.label}' executes inside an uncapped retry/reflection loop (~{sig.retry_multiplier:.1f}x calls/run) "
                        f"with no hard iteration limit or per-run USD circuit breaker."
                    ),
                    fix_summary="Add max_iterations=2, deterministic schema/SQL pre-validation, and a hard per-run token budget.",
                    fix_code=(
                        "MAX_RETRIES = 2\n"
                        "MAX_RUN_USD = 0.05\n"
                        "for attempt in range(MAX_RETRIES):\n"
                        "    if run_spend_usd >= MAX_RUN_USD:\n"
                        "        raise BudgetCircuitBreakerError('Per-run USD cap reached')\n"
                        "    result = call_llm(prompt)\n"
                        "    if deterministic_validate(result):\n"
                        "        break"
                    ),
                )
            )

    # 4. CONTEXT_SNOWBALL
    if sig.appends_raw_history or sig.context_growth_ratio >= 2.0:
        pruned_input = sig.avg_input_tokens * 0.45
        pruned_call_cost = calculate_call_cost(
            spec.name, pruned_input, sig.avg_output_tokens, sig.avg_cached_tokens
        )
        waste_monthly = max(0.0, monthly_cost - pruned_call_cost * calls_per_month)
        if waste_monthly >= 15.0:
            pct = (waste_monthly / monthly_cost) * 100.0
            annual = waste_monthly * 12.0
            findings.append(
                Finding(
                    id=next_id(),
                    anti_pattern=AntiPatternId.CONTEXT_SNOWBALL.value,
                    severity=_severity_from_annual_waste(annual, "high"),
                    title=f"Context Snowballing ({sig.context_growth_ratio:.1f}x turn-over-turn token growth)",
                    node_id=sig.id,
                    node_label=sig.label,
                    file=sig.file,
                    line=sig.line,
                    model=spec.name,
                    monthly_waste_usd=round(waste_monthly, 2),
                    annual_waste_usd=round(annual, 2),
                    savings_pct=round(pct, 1),
                    explanation=(
                        f"'{sig.label}' appends full unpruned conversation history / raw JSON tool outputs each turn "
                        f"({sig.context_growth_ratio:.1f}x context growth, averaging {int(sig.avg_input_tokens):,} input tokens/call)."
                    ),
                    fix_summary="Project only needed fields from tool outputs and apply a sliding window + rolling summary.",
                    fix_code=(
                        "def compact_tool_payload(raw_json: dict, keep_keys: tuple[str, ...]) -> dict:\n"
                        "    return {k: raw_json[k] for k in keep_keys if k in raw_json}\n\n"
                        "# Keep system prompt + last 4 turns instead of unbounded messages.append()\n"
                        "messages = [messages[0]] + messages[-4:]"
                    ),
                )
            )

    # 5. REDUNDANT_SEQUENTIAL
    if sig.sequential_chain_len >= 2:
        reduction = min(0.62, (sig.sequential_chain_len - 1) / sig.sequential_chain_len * 0.72)
        waste_monthly = monthly_cost * reduction
        if waste_monthly >= 15.0:
            annual = waste_monthly * 12.0
            findings.append(
                Finding(
                    id=next_id(),
                    anti_pattern=AntiPatternId.REDUNDANT_SEQUENTIAL.value,
                    severity=_severity_from_annual_waste(annual, "medium"),
                    title=f"Redundant Sequential Calls ({sig.sequential_chain_len} serial LLM calls per run)",
                    node_id=sig.id,
                    node_label=sig.label,
                    file=sig.file,
                    line=sig.line,
                    model=spec.name,
                    monthly_waste_usd=round(waste_monthly, 2),
                    annual_waste_usd=round(annual, 2),
                    savings_pct=round(reduction * 100.0, 1),
                    explanation=(
                        f"'{sig.label}' performs {sig.sequential_chain_len} sequential LLM calls per run, paying repeated "
                        f"input context & latency overhead. Merging into a single structured JSON call cuts spend by {reduction*100:.0f}%."
                    ),
                    fix_summary="Consolidate sequential validation/extraction/formatting steps into one structured JSON output call.",
                    fix_code=(
                        "# Merge sequential calls into a single structured output call\n"
                        "response = client.chat.completions.create(\n"
                        "    model=MODEL,\n"
                        "    messages=messages,\n"
                        "    response_format={\"type\": \"json_schema\", \"json_schema\": COMBINED_SCHEMA},\n"
                        ")"
                    ),
                )
            )

    # 6. MISSING_OUTPUT_GUARD
    if (not sig.has_max_tokens) or (sig.avg_output_tokens >= 1400 and not sig.has_structured_output):
        capped_out = min(sig.avg_output_tokens * 0.45, 700.0)
        capped_call_cost = calculate_call_cost(
            spec.name, sig.avg_input_tokens, capped_out, sig.avg_cached_tokens
        )
        waste_monthly = max(0.0, monthly_cost - capped_call_cost * calls_per_month)
        if waste_monthly >= 15.0:
            pct = (waste_monthly / monthly_cost) * 100.0
            annual = waste_monthly * 12.0
            ratio = spec.output_per_1m / max(spec.input_per_1m, 0.01)
            findings.append(
                Finding(
                    id=next_id(),
                    anti_pattern=AntiPatternId.MISSING_OUTPUT_GUARD.value,
                    severity=_severity_from_annual_waste(annual, "high"),
                    title=f"Missing Output Guard (uncapped ~{int(sig.avg_output_tokens):,} output tokens/call)",
                    node_id=sig.id,
                    node_label=sig.label,
                    file=sig.file,
                    line=sig.line,
                    model=spec.name,
                    monthly_waste_usd=round(waste_monthly, 2),
                    annual_waste_usd=round(annual, 2),
                    savings_pct=round(pct, 1),
                    explanation=(
                        f"'{sig.label}' lacks a strict max_tokens / structured-output guard on {spec.name}, where output "
                        f"tokens cost ${spec.output_per_1m:.2f}/1M ({ratio:.1f}x input)."
                    ),
                    fix_summary="Set explicit max_tokens and enforce concise JSON schema output.",
                    fix_code=(
                        "response = client.messages.create(\n"
                        f"    model=\"{spec.name}\",\n"
                        "    max_tokens=600,  # Hard output token ceiling\n"
                        "    system=CONCISE_JSON_SYSTEM_PROMPT,\n"
                        "    messages=messages,\n"
                        ")"
                    ),
                )
            )

    return findings


def analyze_economics(
    raw_signals: list[RawCallSignal],
    edges: list[GraphEdge],
    runs_per_day: int = 1000,
    source_mode: str = "codebase",
    source_path: str = ".",
    tool_version: str = "1.0.0",
) -> GraphReport:
    """Compute exact USD economics, anti-pattern findings, Efficiency Score, and GraphReport."""
    monthly_runs = max(1, runs_per_day) * 30
    finding_counter = [0]

    nodes: list[GraphNode] = []
    all_findings: list[Finding] = []

    for sig in raw_signals:
        if sig.kind == "llm_call":
            spec = resolve_model(sig.model)
            per_call = calculate_call_cost(
                spec.name, sig.avg_input_tokens, sig.avg_output_tokens, sig.avg_cached_tokens
            )
            monthly_cost = per_call * monthly_runs * sig.calls_per_run
            n_findings = _detect_node_findings(sig, monthly_runs, monthly_cost, finding_counter)
            all_findings.extend(n_findings)

            remaining_ratio = 1.0
            for f in n_findings:
                remaining_ratio *= max(0.15, 1.0 - (f.savings_pct / 100.0))
            capped_savings_ratio = min(0.85, 1.0 - remaining_ratio)
            potential_savings = monthly_cost * capped_savings_ratio

            nodes.append(
                GraphNode(
                    id=sig.id,
                    label=sig.label,
                    kind=sig.kind,
                    file=sig.file,
                    line=sig.line,
                    model=spec.name,
                    model_tier=spec.tier,
                    provider=spec.provider,
                    avg_input_tokens=int(round(sig.avg_input_tokens)),
                    avg_cached_tokens=int(round(sig.avg_cached_tokens)),
                    avg_output_tokens=int(round(sig.avg_output_tokens)),
                    calls_per_run=round(sig.calls_per_run, 2),
                    monthly_cost_usd=round(monthly_cost, 2),
                    annual_cost_usd=round(monthly_cost * 12.0, 2),
                    potential_monthly_savings_usd=round(potential_savings, 2),
                    heat=0.0,
                    anti_patterns=[f.anti_pattern for f in n_findings],
                    metadata={
                        **sig.metadata,
                        "framework": sig.framework,
                        "system_prompt_tokens": int(round(sig.system_prompt_tokens)),
                        "has_prompt_cache": sig.has_prompt_cache,
                        "has_max_tokens": sig.has_max_tokens,
                    },
                )
            )
        else:
            nodes.append(
                GraphNode(
                    id=sig.id,
                    label=sig.label,
                    kind=sig.kind,
                    file=sig.file,
                    line=sig.line,
                    metadata={**sig.metadata, "framework": sig.framework},
                )
            )

    total_monthly = sum(n.monthly_cost_usd for n in nodes)
    total_savings_monthly = sum(n.potential_monthly_savings_usd for n in nodes)
    optimized_monthly = max(0.0, total_monthly - total_savings_monthly)
    savings_pct = (total_savings_monthly / total_monthly * 100.0) if total_monthly > 0 else 0.0

    max_node_cost = max((n.monthly_cost_usd for n in nodes), default=1.0) or 1.0
    for n in nodes:
        if n.kind == "llm_call":
            cost_share = n.monthly_cost_usd / max_node_cost
            pattern_boost = min(0.35, len(n.anti_patterns) * 0.15)
            n.heat = round(min(1.0, cost_share * 0.75 + pattern_boost), 3)

    all_findings.sort(key=lambda f: f.annual_waste_usd, reverse=True)

    critical_cnt = sum(1 for f in all_findings if f.severity == "critical")
    high_cnt = sum(1 for f in all_findings if f.severity == "high")
    med_cnt = sum(1 for f in all_findings if f.severity == "medium")

    if total_monthly == 0:
        eff_score = 100
    else:
        penalty = savings_pct * 0.72 + critical_cnt * 7 + high_cnt * 3.5 + med_cnt * 1.5
        eff_score = max(5, min(100, int(round(100 - penalty))))

    breakdown: dict[str, dict[str, Any]] = {}
    for pid, plabel in ANTI_PATTERN_LABELS.items():
        matching = [f for f in all_findings if f.anti_pattern == pid]
        if matching:
            breakdown[pid] = {
                "label": plabel,
                "count": len(matching),
                "monthly_waste_usd": round(sum(f.monthly_waste_usd for f in matching), 2),
                "annual_waste_usd": round(sum(f.annual_waste_usd for f in matching), 2),
            }

    summary = EconomicsSummary(
        runs_per_day=runs_per_day,
        monthly_runs=monthly_runs,
        current_monthly_usd=round(total_monthly, 2),
        optimized_monthly_usd=round(optimized_monthly, 2),
        monthly_savings_usd=round(total_savings_monthly, 2),
        current_annual_usd=round(total_monthly * 12.0, 2),
        optimized_annual_usd=round(optimized_monthly * 12.0, 2),
        annual_savings_usd=round(total_savings_monthly * 12.0, 2),
        savings_pct=round(savings_pct, 1),
        efficiency_score=eff_score,
        grade=_grade_from_score(eff_score),
        total_nodes=len(nodes),
        total_llm_calls=sum(1 for n in nodes if n.kind == "llm_call"),
        total_findings=len(all_findings),
        critical_findings=critical_cnt,
        high_findings=high_cnt,
        medium_findings=med_cnt,
        breakdown_by_pattern=breakdown,
    )

    return GraphReport(
        tool_version=tool_version,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        source_mode=source_mode,
        source_path=source_path,
        nodes=nodes,
        edges=edges,
        findings=all_findings,
        summary=summary,
    )
