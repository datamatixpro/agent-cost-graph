"""Agent Cost Graph — AI Agent Architecture & Token-Bleed Auditor by Datamatix.pro."""

from .economics import analyze_economics
from .models import (
    AntiPatternId,
    EconomicsSummary,
    Finding,
    GraphEdge,
    GraphNode,
    GraphReport,
)
from .pricing import MODEL_PRICING, ModelSpec, calculate_call_cost, resolve_model
from .report import render_html_report, write_html_report, write_json_report
from .scanner import scan_codebase
from .trace_analyzer import analyze_trace_file, build_demo_raw_graph

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "AntiPatternId",
    "EconomicsSummary",
    "Finding",
    "GraphEdge",
    "GraphNode",
    "GraphReport",
    "MODEL_PRICING",
    "ModelSpec",
    "calculate_call_cost",
    "resolve_model",
    "scan_codebase",
    "analyze_trace_file",
    "build_demo_raw_graph",
    "analyze_economics",
    "render_html_report",
    "write_html_report",
    "write_json_report",
]
