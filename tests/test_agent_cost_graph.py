"""Comprehensive unit test suite for agent-cost-graph."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent_cost_graph import (
    AntiPatternId,
    analyze_economics,
    analyze_trace_file,
    build_demo_raw_graph,
    calculate_call_cost,
    render_html_report,
    resolve_model,
    scan_codebase,
    write_html_report,
    write_json_report,
)
from agent_cost_graph.cli import main as cli_main
from agent_cost_graph.models import RawCallSignal


class TestPricingEngine(unittest.TestCase):
    def test_resolve_exact_model(self) -> None:
        spec = resolve_model("gpt-4o")
        self.assertEqual(spec.name, "gpt-4o")
        self.assertEqual(spec.tier, "frontier")
        self.assertEqual(spec.recommended_fast_alt, "gpt-4o-mini")

    def test_resolve_versioned_and_prefixed_models(self) -> None:
        self.assertEqual(resolve_model("openai/gpt-4o-mini-2024-07-18").name, "gpt-4o-mini")
        self.assertEqual(resolve_model("anthropic:claude-3-5-sonnet-20241022").name, "claude-3-5-sonnet")
        self.assertEqual(resolve_model("gemini-2.5-flash-preview").name, "gemini-2.5-flash")

    def test_resolve_unknown_model_falls_back(self) -> None:
        spec = resolve_model("totally-custom-local-v9")
        self.assertEqual(spec.name, "unknown-llm")

    def test_calculate_call_cost_uncached_vs_cached(self) -> None:
        uncached = calculate_call_cost("claude-3-5-sonnet", 1_000_000, 0, cached_tokens=0)
        cached = calculate_call_cost("claude-3-5-sonnet", 1_000_000, 0, cached_tokens=1_000_000)
        self.assertAlmostEqual(uncached, 3.00, places=4)
        self.assertAlmostEqual(cached, 0.30, places=4)

    def test_calculate_call_cost_output_tokens(self) -> None:
        cost = calculate_call_cost("claude-opus-4", 0, 1_000_000)
        self.assertAlmostEqual(cost, 75.00, places=4)


class TestPythonAndJSTSScanner(unittest.TestCase):
    def test_scan_python_ast_detects_calls_tools_and_loops(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "agent.py"
            p.write_text(
                'import openai\n'
                'BIG_SYS = "policy " * 900\n'
                'client = openai.OpenAI()\n'
                'def classify_lead(txt, crm_tool):\n'
                '    messages = [{"role": "system", "content": BIG_SYS}]\n'
                '    while True:\n'
                '        r = client.chat.completions.create(model="gpt-4o", messages=messages, tools=[crm_tool])\n'
                '        messages.append({"role": "assistant", "content": str(r)})\n'
                '        break\n',
                encoding="utf-8",
            )
            signals, edges = scan_codebase(tmp)
            llm_nodes = [s for s in signals if s.kind == "llm_call"]
            tool_nodes = [s for s in signals if s.kind == "tool"]
            self.assertEqual(len(llm_nodes), 1)
            self.assertEqual(llm_nodes[0].model, "gpt-4o")
            self.assertTrue(llm_nodes[0].in_unbounded_loop)
            self.assertTrue(llm_nodes[0].appends_raw_history)
            self.assertFalse(llm_nodes[0].has_max_tokens)
            self.assertEqual(llm_nodes[0].task_hint, "classify")
            self.assertEqual(len(tool_nodes), 1)
            self.assertGreaterEqual(len(edges), 2)

    def test_scan_python_respects_prompt_cache_and_max_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "clean.py"
            p.write_text(
                'import anthropic\n'
                'c = anthropic.Anthropic()\n'
                'def clean_call(msg):\n'
                '    return c.messages.create(\n'
                '        model="claude-3-5-haiku",\n'
                '        max_tokens=300,\n'
                '        system=[{"type": "text", "text": "ok", "cache_control": {"type": "ephemeral"}}],\n'
                '        messages=msg,\n'
                '    )\n',
                encoding="utf-8",
            )
            signals, _ = scan_codebase(tmp)
            llm = [s for s in signals if s.kind == "llm_call"][0]
            self.assertEqual(llm.model, "claude-3-5-haiku")
            self.assertTrue(llm.has_prompt_cache)
            self.assertTrue(llm.has_max_tokens)
            self.assertFalse(llm.in_unbounded_loop)

    def test_scan_typescript_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bot.ts"
            p.write_text(
                'const SYSTEM_PROMPT = "rule ".repeat(900);\n'
                'export async function triageTicket(client: any, t: string) {\n'
                '  const messages: any[] = [];\n'
                '  while (true) {\n'
                '    const r = await client.messages.create({ model: "claude-opus-4", system: SYSTEM_PROMPT, messages });\n'
                '    messages.push(r);\n'
                '    return r;\n'
                '  }\n'
                '}\n',
                encoding="utf-8",
            )
            signals, edges = scan_codebase(tmp)
            llm = [s for s in signals if s.kind == "llm_call"]
            self.assertEqual(len(llm), 1)
            self.assertEqual(llm[0].model, "claude-opus-4")
            self.assertTrue(llm[0].in_unbounded_loop)
            self.assertTrue(llm[0].appends_raw_history)
            self.assertEqual(llm[0].task_hint, "triage")
            self.assertEqual(len(edges), 1)

    def test_scan_example_repo(self) -> None:
        repo_dir = Path(__file__).resolve().parents[1] / "examples" / "sample_agent_repo"
        signals, edges = scan_codebase(repo_dir)
        llm = [s for s in signals if s.kind == "llm_call"]
        self.assertGreaterEqual(len(llm), 4)
        self.assertGreaterEqual(len(edges), 4)

    def test_scan_missing_path_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            scan_codebase("/nonexistent/path/xyz123")


class TestAllSixTokenBleedDetectors(unittest.TestCase):
    def _run_single(self, sig: RawCallSignal, runs_per_day: int = 1000):
        return analyze_economics([sig], [], runs_per_day=runs_per_day)

    def test_detector_1_frontier_overkill(self) -> None:
        sig = RawCallSignal(
            id="n1", label="IntentRouter", kind="llm_call", model="gpt-4o",
            avg_input_tokens=1500, avg_output_tokens=100, task_hint="classify", has_max_tokens=True,
        )
        rep = self._run_single(sig)
        pats = {f.anti_pattern for f in rep.findings}
        self.assertIn(AntiPatternId.FRONTIER_OVERKILL.value, pats)

    def test_detector_2_uncached_system_prompt(self) -> None:
        sig = RawCallSignal(
            id="n2", label="PolicyRAG", kind="llm_call", model="claude-3-5-sonnet",
            avg_input_tokens=7000, avg_output_tokens=400, system_prompt_tokens=5500,
            has_prompt_cache=False, has_max_tokens=True,
        )
        rep = self._run_single(sig)
        pats = {f.anti_pattern for f in rep.findings}
        self.assertIn(AntiPatternId.UNCACHED_SYSTEM_PROMPT.value, pats)

    def test_detector_3_unbounded_loop(self) -> None:
        sig = RawCallSignal(
            id="n3", label="SQLRetry", kind="llm_call", model="gpt-4o",
            avg_input_tokens=2000, avg_output_tokens=500, calls_per_run=4.0,
            in_unbounded_loop=True, retry_multiplier=4.0, has_max_tokens=True,
        )
        rep = self._run_single(sig)
        pats = {f.anti_pattern for f in rep.findings}
        self.assertIn(AntiPatternId.UNBOUNDED_LOOP.value, pats)

    def test_detector_4_context_snowball(self) -> None:
        sig = RawCallSignal(
            id="n4", label="ResearchLoop", kind="llm_call", model="claude-3-5-sonnet",
            avg_input_tokens=9000, avg_output_tokens=400, calls_per_run=4.0,
            appends_raw_history=True, context_growth_ratio=4.2, has_max_tokens=True,
        )
        rep = self._run_single(sig)
        pats = {f.anti_pattern for f in rep.findings}
        self.assertIn(AntiPatternId.CONTEXT_SNOWBALL.value, pats)

    def test_detector_5_redundant_sequential(self) -> None:
        sig = RawCallSignal(
            id="n5", label="ComplianceChain", kind="llm_call", model="claude-3-5-sonnet",
            avg_input_tokens=2000, avg_output_tokens=300, calls_per_run=3.0,
            sequential_chain_len=3, has_max_tokens=True,
        )
        rep = self._run_single(sig)
        pats = {f.anti_pattern for f in rep.findings}
        self.assertIn(AntiPatternId.REDUNDANT_SEQUENTIAL.value, pats)

    def test_detector_6_missing_output_guard(self) -> None:
        sig = RawCallSignal(
            id="n6", label="ExecSummary", kind="llm_call", model="claude-opus-4",
            avg_input_tokens=2500, avg_output_tokens=2200, has_max_tokens=False,
        )
        rep = self._run_single(sig)
        pats = {f.anti_pattern for f in rep.findings}
        self.assertIn(AntiPatternId.MISSING_OUTPUT_GUARD.value, pats)

    def test_clean_fast_model_gets_high_efficiency_grade(self) -> None:
        sig = RawCallSignal(
            id="clean", label="FastClassifier", kind="llm_call", model="gpt-4o-mini",
            avg_input_tokens=600, avg_cached_tokens=400, avg_output_tokens=80,
            has_prompt_cache=True, has_max_tokens=True, has_structured_output=True,
        )
        rep = self._run_single(sig)
        self.assertEqual(len(rep.findings), 0)
        self.assertGreaterEqual(rep.summary.efficiency_score, 95)
        self.assertEqual(rep.summary.grade, "A+")

    def test_savings_never_exceed_85_percent_cap(self) -> None:
        sig = RawCallSignal(
            id="worst", label="WorstNode", kind="llm_call", model="claude-opus-4",
            avg_input_tokens=8000, avg_output_tokens=2500, system_prompt_tokens=6000,
            calls_per_run=4.0, has_prompt_cache=False, has_max_tokens=False,
            in_unbounded_loop=True, retry_multiplier=4.0, appends_raw_history=True,
            context_growth_ratio=4.0, sequential_chain_len=3, task_hint="classify",
        )
        rep = self._run_single(sig)
        self.assertLessEqual(rep.summary.savings_pct, 85.1)
        self.assertGreater(rep.summary.optimized_monthly_usd, 0)


class TestTraceDemoAndReports(unittest.TestCase):
    def test_demo_covers_all_six_anti_patterns(self) -> None:
        signals, edges = build_demo_raw_graph()
        report = analyze_economics(signals, edges, runs_per_day=1500, source_mode="demo")
        detected = {f.anti_pattern for f in report.findings}
        for pat in AntiPatternId:
            self.assertIn(pat.value, detected, f"Demo missing anti-pattern {pat.value}")
        self.assertGreater(report.summary.annual_savings_usd, 50_000)

    def test_analyze_sample_trace_file(self) -> None:
        trace_path = Path(__file__).resolve().parents[1] / "examples" / "sample_trace.jsonl"
        signals, edges = analyze_trace_file(trace_path)
        report = analyze_economics(signals, edges, runs_per_day=1000, source_mode="trace")
        self.assertGreaterEqual(report.summary.total_llm_calls, 4)
        self.assertGreaterEqual(len(edges), 4)
        self.assertGreater(report.summary.total_findings, 0)

    def test_invalid_jsonl_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.jsonl"
            bad.write_text("{not valid json\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                analyze_trace_file(bad)

    def test_html_and_json_report_generation(self) -> None:
        signals, edges = build_demo_raw_graph()
        report = analyze_economics(signals, edges, runs_per_day=1500, source_mode="demo")
        html = render_html_report(report)
        self.assertIn("Agent Cost Graph", html)
        self.assertIn("#FC4F00", html)
        self.assertIn("sim-runs", html)
        self.assertIn("Datamatix.pro", html)

        with tempfile.TemporaryDirectory() as tmp:
            hp = write_html_report(report, Path(tmp) / "out.html")
            jp = write_json_report(report, Path(tmp) / "out.json")
            self.assertTrue(hp.exists() and hp.stat().st_size > 10_000)
            parsed = json.loads(jp.read_text(encoding="utf-8"))
            self.assertEqual(parsed["summary"]["runs_per_day"], 1500)


class TestCLI(unittest.TestCase):
    def test_cli_demo_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_html = str(Path(tmp) / "demo.html")
            out_json = str(Path(tmp) / "demo.json")
            code = cli_main(["demo", "--out", out_html, "--json", out_json, "--quiet"])
            self.assertEqual(code, 0)
            self.assertTrue(Path(out_html).exists())
            self.assertTrue(Path(out_json).exists())

    def test_cli_budget_cap_gate_returns_exit_code_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_html = str(Path(tmp) / "demo.html")
            code = cli_main(["demo", "--out", out_html, "--budget-cap", "10", "--quiet"])
            self.assertEqual(code, 2)

    def test_cli_fail_on_grade_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_html = str(Path(tmp) / "demo.html")
            code = cli_main(["demo", "--out", out_html, "--fail-on-grade", "B", "--quiet"])
            self.assertEqual(code, 2)

    def test_cli_scan_missing_target_returns_1(self) -> None:
        code = cli_main(["scan", "/does/not/exist/abc999", "--quiet"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
