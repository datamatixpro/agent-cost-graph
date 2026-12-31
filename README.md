# Agent Cost Graph

[![License: MIT](https://img.shields.io/badge/License-MIT-FC4F00.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-10B981.svg)](https://www.python.org/downloads/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero-FFFFFF.svg)](pyproject.toml)
[![CI](https://github.com/datamatixpro/agent-cost-graph/actions/workflows/ci.yml/badge.svg)](https://github.com/datamatixpro/agent-cost-graph/actions/workflows/ci.yml)

**Instant AI Agent Architecture & Token-Bleed Auditor.**
Scan any Python/TypeScript AI agent codebase or JSONL run trace in seconds to generate a **self-contained interactive dark-mode Architecture & Cost Heat Graph** (`cost-graph.html`), pinpoint the **6 silent Token-Bleed anti-patterns**, and enforce **CI/CD monthly budget gates** before runaway LLM bills hit production.

Built with zero external dependencies by **[Datamatix.pro](https://datamatix.pro)** — engineered to pair seamlessly with [`llm-router-lite`](https://github.com/datamatixpro/llm-router-lite) and [`agent-economics`](https://github.com/datamatixpro/agent-economics).

---

## 5-Second Quickstart

```bash
# Install locally (zero third-party dependencies)
pip install git+https://github.com/datamatixpro/agent-cost-graph.git

# 1. Run the 3-second enterprise multi-agent demo (zero setup)
cost-graph demo --out cost-graph-demo.html

# 2. Scan your own Python / TypeScript agent repository
cost-graph scan ./your-agent-repo --runs-per-day 1000 --out cost-graph.html --json report.json

# 3. Analyze real JSONL production run traces
cost-graph scan ./examples/sample_trace.jsonl --runs-per-day 2500 --out trace-graph.html
```

Open `cost-graph-demo.html` in any browser (works 100% offline) to explore:
- **Interactive Architecture & Cost Heat Graph** (Agents → LLM Call Sites → Tools & MCP Servers → Sinks) with node size & radial heat-glow scaled to USD burn
- **Click-to-Inspect Node Drawer** with exact `file:line`, token mix bar, and **one-click copyable fix snippets**
- **Live What-If Savings Simulator** sliders (Daily Runs, Prompt Cache Hit Rate %, Tiered Model Router Offload %) recalculating annual USD ROI in real time

---

## Architecture

```mermaid
flowchart LR
    A[Python AST & JS/TS Codebase] --> C[Static Architecture Scanner]
    B[Production JSONL Run Traces] --> D[Trace Aggregator]
    C --> E[Token-Bleed & ROI Economics Engine]
    D --> E
    E --> F[Interactive Cost Graph HTML]
    E --> G[Structured JSON Audit Report]
    E --> H[CI/CD Budget & Grade Gate]
```

---

## The 6 AI Agent Token-Bleed Anti-Patterns

| # | Anti-Pattern | What Causes the Bleed | Typical Savings | Automated Remediation |
|---|---|---|---|---|
| 1 | **Frontier Overkill** | Calling `gpt-4o`, `claude-opus-4`, or `o1` for routing, classification, tagging, or formatting | **55% – 85%** | Tiered routing to `gpt-4o-mini` / `claude-3-5-haiku` / `gemini-2.5-flash` |
| 2 | **Uncached System Prompt** | Resending 1,000–10,000 static handbook/policy tokens at full input rates every call | **35% – 75%** | Ephemeral prompt caching (`cache_control: {"type": "ephemeral"}`) |
| 3 | **Unbounded Retry / Loop** | `while True` / self-reflection loops without `max_iterations` or USD circuit breakers | **45% – 75%** | Hard retry cap (`MAX_RETRIES=2`) + deterministic pre-validation + per-run USD guard |
| 4 | **Context Snowballing** | Appending raw JSON tool payloads & unpruned `messages[]` every turn | **40% – 60%** | Field projection on tool outputs + sliding window / rolling summary |
| 5 | **Redundant Sequential Calls** | Serial LLM calls for tone check → PII extract → JSON format in one run | **35% – 62%** | Consolidate into one structured JSON schema call |
| 6 | **Missing Output Guard** | Uncapped generation on frontier models where output tokens cost 3x–5x input | **30% – 55%** | Explicit `max_tokens` ceiling + concise JSON schema |

---

## CI/CD Cost Regression Gating

Block pull requests that introduce runaway agent spend or drop your Efficiency Grade before they merge:

```yaml
# .github/workflows/agent-finops-gate.yml
- name: Run Datamatix Agent Cost Graph Gate
  run: |
    cost-graph scan ./src \
      --runs-per-day 2000 \
      --budget-cap 5000 \
      --fail-on-grade D \
      --out cost-graph.html \
      --json cost-report.json
```

Exit codes:
- `0` — Audit passed within budget cap and efficiency grade threshold
- `2` — Budget cap exceeded or Efficiency Grade fell below threshold (fails CI cleanly)
- `1` — Invalid arguments or missing target path

---

## Open-Core FinOps & 14-Day FDE Cost-Cut Sprints

`agent-cost-graph` is 100% open-source under the **MIT License**. When your team is ready to turn audit findings into guaranteed production savings:

| Offering | Price | What You Get |
|---|---|---|
| **Open-Source CLI** | **$0 (MIT)** | Full static AST/TS scanner, JSONL trace analyzer, 6 detectors, interactive HTML graph, CI gate |
| **Agent FinOps Playbook & Templates** | **$99** | Production prompt-caching, context-pruning, and tiered-routing drop-in templates |
| **Pro CI Budget-Gate Pack** | **$297** | GitHub Action PR comment bot, Slack cost-drift alerts, custom enterprise pricing tables |
| **Multi-Repo Architecture & Cost Audit** | **$999** | Deep-dive CTO/CFO audit across up to 5 agent repos with board-ready ROI roadmap |
| **14-Day FDE Cost-Cut Sprint** | **$2,970** | Forward-Deployed Engineering sprint implementing tiered routing, caching & hard circuit breakers (targeting 55%–80% bill reduction) |

Learn more at **[datamatix.pro](https://datamatix.pro)** or reach us at **info@datamatix.pro**.

---

## License

MIT License © 2026–2027 [Datamatix.pro](https://datamatix.pro). See [LICENSE](LICENSE).
