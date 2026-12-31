"""Data models for Agent Cost Graph."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class AntiPatternId(str, Enum):
    FRONTIER_OVERKILL = "FRONTIER_OVERKILL"
    UNCACHED_SYSTEM_PROMPT = "UNCACHED_SYSTEM_PROMPT"
    UNBOUNDED_LOOP = "UNBOUNDED_LOOP"
    CONTEXT_SNOWBALL = "CONTEXT_SNOWBALL"
    REDUNDANT_SEQUENTIAL = "REDUNDANT_SEQUENTIAL"
    MISSING_OUTPUT_GUARD = "MISSING_OUTPUT_GUARD"


ANTI_PATTERN_LABELS: dict[str, str] = {
    AntiPatternId.FRONTIER_OVERKILL.value: "Frontier Overkill",
    AntiPatternId.UNCACHED_SYSTEM_PROMPT.value: "Uncached System Prompt",
    AntiPatternId.UNBOUNDED_LOOP.value: "Unbounded Retry / Loop",
    AntiPatternId.CONTEXT_SNOWBALL.value: "Context Snowballing",
    AntiPatternId.REDUNDANT_SEQUENTIAL.value: "Redundant Sequential Calls",
    AntiPatternId.MISSING_OUTPUT_GUARD.value: "Missing Output Guard",
}


@dataclass
class RawCallSignal:
    """Intermediate extracted call site or aggregated trace node before economics."""

    id: str
    label: str
    kind: str  # "agent" | "llm_call" | "tool" | "sink" | "mcp_server"
    file: str = ""
    line: int = 0
    model: str = ""
    provider: str = ""
    avg_input_tokens: float = 0.0
    avg_cached_tokens: float = 0.0
    avg_output_tokens: float = 0.0
    system_prompt_tokens: float = 0.0
    calls_per_run: float = 1.0
    has_prompt_cache: bool = False
    has_max_tokens: bool = True
    has_structured_output: bool = False
    in_unbounded_loop: bool = False
    retry_multiplier: float = 1.0
    context_growth_ratio: float = 1.0
    appends_raw_history: bool = False
    sequential_chain_len: int = 1
    task_hint: str = ""
    framework: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class GraphNode:
    """Node in the analyzed architecture & cost graph."""

    id: str
    label: str
    kind: str  # "agent" | "llm_call" | "tool" | "sink" | "mcp_server"
    file: str = ""
    line: int = 0
    model: str = ""
    model_tier: str = ""  # "frontier" | "mid" | "fast" | ""
    provider: str = ""
    avg_input_tokens: int = 0
    avg_cached_tokens: int = 0
    avg_output_tokens: int = 0
    calls_per_run: float = 1.0
    monthly_cost_usd: float = 0.0
    annual_cost_usd: float = 0.0
    potential_monthly_savings_usd: float = 0.0
    heat: float = 0.0  # 0.0 to 1.0 normalized burn/risk heat
    anti_patterns: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GraphEdge:
    """Directed edge in the architecture graph."""

    source: str
    target: str
    label: str = ""
    kind: str = "invokes"  # "invokes" | "calls_llm" | "uses_tool" | "writes_sink" | "loops_to"
    calls_per_run: float = 1.0
    tokens_per_run: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Finding:
    """A concrete token-bleed anti-pattern finding with USD waste and fix."""

    id: str
    anti_pattern: str
    severity: str  # "critical" | "high" | "medium" | "low"
    title: str
    node_id: str
    node_label: str
    file: str
    line: int
    model: str
    monthly_waste_usd: float
    annual_waste_usd: float
    savings_pct: float
    explanation: str
    fix_summary: str
    fix_code: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EconomicsSummary:
    """Executive FinOps KPI summary."""

    runs_per_day: int
    monthly_runs: int
    current_monthly_usd: float
    optimized_monthly_usd: float
    monthly_savings_usd: float
    current_annual_usd: float
    optimized_annual_usd: float
    annual_savings_usd: float
    savings_pct: float
    efficiency_score: int
    grade: str
    total_nodes: int
    total_llm_calls: int
    total_findings: int
    critical_findings: int
    high_findings: int
    medium_findings: int
    breakdown_by_pattern: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GraphReport:
    """Complete Agent Cost Graph audit report."""

    tool_version: str
    generated_at: str
    source_mode: str  # "codebase" | "trace" | "demo"
    source_path: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    findings: list[Finding]
    summary: EconomicsSummary

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool_version": self.tool_version,
            "generated_at": self.generated_at,
            "source_mode": self.source_mode,
            "source_path": self.source_path,
            "summary": self.summary.to_dict(),
            "nodes": [n.to_dict() for n in self.nodes],
            "edges": [e.to_dict() for e in self.edges],
            "findings": [f.to_dict() for f in self.findings],
        }
