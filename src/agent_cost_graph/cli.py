"""Command-line interface for Agent Cost Graph (cost-graph)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .economics import analyze_economics
from .models import GraphReport
from .report import write_html_report, write_json_report
from .scanner import scan_codebase
from .trace_analyzer import analyze_trace_file, build_demo_raw_graph

GRADE_RANK = {"A+": 6, "A": 5, "B": 4, "C": 3, "D": 2, "F": 1}


def _print_summary(report: GraphReport, html_path: Path | None, json_path: Path | None) -> None:
    s = report.summary
    print("")
    print("  AGENT COST GRAPH  v" + report.tool_version + "  |  Datamatix.pro")
    print("  " + "=" * 62)
    print(f"  Mode / Source      : {report.source_mode.upper()}  ({report.source_path})")
    print(f"  Efficiency Score   : {s.efficiency_score}/100  (Grade {s.grade})")
    print(f"  Volume Modeled     : {s.runs_per_day:,} runs/day ({s.monthly_runs:,} runs/mo)")
    print(f"  Current Spend      : ${s.current_monthly_usd:,.2f}/mo  (${s.current_annual_usd:,.2f}/yr)")
    print(f"  Optimized Spend    : ${s.optimized_monthly_usd:,.2f}/mo  (${s.optimized_annual_usd:,.2f}/yr)")
    print(f"  Recoverable Savings: ${s.monthly_savings_usd:,.2f}/mo  (${s.annual_savings_usd:,.2f}/yr | -{s.savings_pct:.1f}%)")
    print(
        f"  Findings           : {s.total_findings} total "
        f"({s.critical_findings} critical, {s.high_findings} high, {s.medium_findings} medium)"
    )
    if report.findings:
        print("")
        print("  Top Token-Bleed Findings:")
        for f in report.findings[:5]:
            loc = f" [{f.file}:{f.line}]" if f.file else ""
            print(f"    - [{f.severity.upper():8s}] ${f.annual_waste_usd:>10,.0f}/yr  {f.title}{loc}")
    print("")
    if html_path:
        print(f"  HTML Graph Report  : {html_path}")
    if json_path:
        print(f"  JSON Audit Report  : {json_path}")
    print("")


def _check_gates(report: GraphReport, budget_cap: float | None, fail_on_grade: str | None) -> int:
    failed = False
    if budget_cap is not None and report.summary.current_monthly_usd > budget_cap:
        print(
            f"[BUDGET GATE FAILED] Projected monthly spend ${report.summary.current_monthly_usd:,.2f} "
            f"exceeds --budget-cap ${budget_cap:,.2f}/mo.",
            file=sys.stderr,
        )
        failed = True
    if fail_on_grade:
        threshold = fail_on_grade.strip().upper()
        if threshold in GRADE_RANK:
            if GRADE_RANK.get(report.summary.grade, 0) <= GRADE_RANK[threshold]:
                print(
                    f"[GRADE GATE FAILED] Efficiency Grade {report.summary.grade} "
                    f"is at or below --fail-on-grade {threshold}.",
                    file=sys.stderr,
                )
                failed = True
    return 2 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cost-graph",
        description="Datamatix.pro Agent Cost Graph — AI Agent Architecture & Token-Bleed Auditor.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan a Python/JS/TS repository or JSONL trace file.")
    p_scan.add_argument("target", help="Path to repository directory, source file, or .jsonl trace.")
    p_scan.add_argument("--runs-per-day", type=int, default=1000, help="Daily agent runs to model (default: 1000).")
    p_scan.add_argument("--out", default="cost-graph.html", help="Output interactive HTML report path.")
    p_scan.add_argument("--json", dest="json_out", default=None, help="Optional JSON report output path.")
    p_scan.add_argument("--budget-cap", type=float, default=None, help="CI gate: fail with exit code 2 if monthly USD > cap.")
    p_scan.add_argument("--fail-on-grade", default=None, help="CI gate: fail with exit code 2 if grade <= threshold (e.g. D or F).")
    p_scan.add_argument("--quiet", action="store_true", help="Suppress terminal summary.")

    p_demo = sub.add_parser("demo", help="Generate a 3-second interactive enterprise multi-agent audit demo.")
    p_demo.add_argument("--runs-per-day", type=int, default=1500, help="Daily agent runs to model (default: 1500).")
    p_demo.add_argument("--out", default="cost-graph-demo.html", help="Output interactive HTML report path.")
    p_demo.add_argument("--json", dest="json_out", default=None, help="Optional JSON report output path.")
    p_demo.add_argument("--budget-cap", type=float, default=None, help="Optional CI budget cap test.")
    p_demo.add_argument("--fail-on-grade", default=None, help="Optional CI grade threshold test.")
    p_demo.add_argument("--quiet", action="store_true", help="Suppress terminal summary.")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "demo":
        signals, edges = build_demo_raw_graph()
        report = analyze_economics(
            signals,
            edges,
            runs_per_day=args.runs_per_day,
            source_mode="demo",
            source_path="enterprise-saas-demo",
            tool_version=__version__,
        )
    elif args.command == "scan":
        target = Path(args.target)
        if not target.exists():
            print(f"Error: target path does not exist: {target}", file=sys.stderr)
            return 1
        if target.is_file() and target.suffix.lower() in (".jsonl", ".ndjson"):
            signals, edges = analyze_trace_file(target)
            mode = "trace"
        else:
            signals, edges = scan_codebase(target)
            mode = "codebase"
        report = analyze_economics(
            signals,
            edges,
            runs_per_day=args.runs_per_day,
            source_mode=mode,
            source_path=str(target),
            tool_version=__version__,
        )
    else:
        parser.print_help()
        return 1

    html_path = write_html_report(report, args.out) if args.out else None
    json_path = write_json_report(report, args.json_out) if args.json_out else None

    if not args.quiet:
        _print_summary(report, html_path, json_path)

    return _check_gates(report, args.budget_cap, args.fail_on_grade)


if __name__ == "__main__":
    raise SystemExit(main())
