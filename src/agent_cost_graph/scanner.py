"""Static codebase analyzer for Python (AST) and JS/TS AI agent repositories."""

from __future__ import annotations

import ast
import os
import re
from pathlib import Path

from .models import GraphEdge, RawCallSignal
from .pricing import resolve_model

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "venv",
    ".venv",
    "env",
    "__pycache__",
    "dist",
    "build",
    "out",
    ".next",
    ".nuxt",
    ".mypy_cache",
    ".pytest_cache",
    "coverage",
    "target",
    ".tox",
    "site-packages",
}

SIMPLE_TASK_KEYWORDS = (
    "classify",
    "classification",
    "route",
    "router",
    "triage",
    "extract",
    "extraction",
    "format",
    "formatter",
    "parse",
    "parser",
    "tag",
    "tagger",
    "label",
    "intent",
    "sentiment",
    "validate",
    "validator",
    "clean",
    "normalize",
    "summarize",
    "summary",
    "translate",
    "pii",
    "moderation",
    "guard",
    "check",
)

LLM_CALL_METHOD_NAMES = {
    "create",
    "generate_content",
    "generate_content_async",
    "invoke",
    "ainvoke",
    "completion",
    "acompletion",
    "stream",
    "astream",
    "run",
    "arun",
    "kickoff",
}

LLM_CLIENT_HINTS = (
    "openai",
    "anthropic",
    "completions",
    "messages",
    "responses",
    "gemini",
    "genai",
    "model",
    "llm",
    "chat",
    "litellm",
    "agent",
    "crew",
    "chain",
)

FRAMEWORK_IMPORT_MAP = {
    "openai": "OpenAI SDK",
    "anthropic": "Anthropic SDK",
    "google.generativeai": "Google Gemini",
    "google.genai": "Google GenAI",
    "langchain": "LangChain",
    "langchain_openai": "LangChain",
    "langchain_anthropic": "LangChain",
    "crewai": "CrewAI",
    "autogen": "AutoGen",
    "mcp": "MCP",
    "litellm": "LiteLLM",
    "pydantic_ai": "PydanticAI",
}

SINK_HINTS = (
    "execute",
    "commit",
    "insert",
    "update",
    "post",
    "put",
    "send_email",
    "send_message",
    "notify",
    "slack",
    "webhook",
    "write_text",
)


def _estimate_tokens_from_text(text: str) -> int:
    if not text:
        return 0
    return max(1, int(len(text) / 3.8))


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]+", "_", value).strip("_").lower() or "node"


def _attr_chain(node: ast.AST) -> str:
    parts: list[str] = []
    cur: ast.AST | None = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    parts.reverse()
    return ".".join(parts)


def _extract_string_value(node: ast.AST, string_consts: dict[str, str]) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in string_consts:
        return string_consts[node.id]
    if isinstance(node, ast.JoinedStr):
        chunks: list[str] = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                chunks.append(v.value)
            elif isinstance(v, ast.FormattedValue):
                chunks.append("x" * 120)
        return "".join(chunks)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _extract_string_value(node.left, string_consts) + _extract_string_value(
            node.right, string_consts
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        left = _extract_string_value(node.left, string_consts)
        if left and isinstance(node.right, ast.Constant) and isinstance(node.right.value, int):
            return left * min(node.right.value, 500)
    return ""


def _infer_task_hint(name: str, prompt_text: str) -> str:
    combined = f"{name} {prompt_text[:300]}".lower()
    for kw in SIMPLE_TASK_KEYWORDS:
        if kw in combined:
            return kw
    return ""


class _PythonFileVisitor:
    def __init__(self, rel_path: str, source: str) -> None:
        self.rel_path = rel_path
        self.source = source
        self.frameworks: set[str] = set()
        self.string_consts: dict[str, str] = {}
        self.model_vars: dict[str, str] = {}
        self.signals: list[RawCallSignal] = []
        self.edges: list[GraphEdge] = []
        self._agent_nodes: dict[str, RawCallSignal] = {}
        self._tool_nodes: dict[str, RawCallSignal] = {}
        self._sink_nodes: dict[str, RawCallSignal] = {}

    def analyze(self, tree: ast.AST) -> tuple[list[RawCallSignal], list[GraphEdge]]:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for prefix, fw in FRAMEWORK_IMPORT_MAP.items():
                        if alias.name == prefix or alias.name.startswith(prefix + "."):
                            self.frameworks.add(fw)
            elif isinstance(node, ast.ImportFrom) and node.module:
                for prefix, fw in FRAMEWORK_IMPORT_MAP.items():
                    if node.module == prefix or node.module.startswith(prefix + "."):
                        self.frameworks.add(fw)
            elif isinstance(node, ast.Assign):
                val_str = _extract_string_value(node.value, self.string_consts)
                if val_str:
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            self.string_consts[target.id] = val_str
                            if "model" in target.id.lower() or resolve_model(val_str).provider != "unknown":
                                self.model_vars[target.id] = val_str

        self._inspect_scope(tree, scope_name=Path(self.rel_path).stem)

        all_signals = (
            list(self._agent_nodes.values())
            + self.signals
            + list(self._tool_nodes.values())
            + list(self._sink_nodes.values())
        )
        return all_signals, self.edges

    def _ensure_agent(self, name: str, line: int, framework: str = "") -> str:
        agent_id = f"agent_{_slug(self.rel_path)}_{_slug(name)}"
        if agent_id not in self._agent_nodes:
            self._agent_nodes[agent_id] = RawCallSignal(
                id=agent_id,
                label=name,
                kind="agent",
                file=self.rel_path,
                line=line,
                framework=framework or (", ".join(sorted(self.frameworks)) if self.frameworks else "Python"),
            )
        return agent_id

    def _ensure_tool(self, name: str, line: int, kind: str = "tool") -> str:
        tid = f"{kind}_{_slug(name)}"
        if tid not in self._tool_nodes:
            self._tool_nodes[tid] = RawCallSignal(
                id=tid,
                label=name,
                kind=kind,
                file=self.rel_path,
                line=line,
            )
        return tid

    def _ensure_sink(self, name: str, line: int) -> str:
        sid = f"sink_{_slug(name)}"
        if sid not in self._sink_nodes:
            self._sink_nodes[sid] = RawCallSignal(
                id=sid,
                label=name,
                kind="sink",
                file=self.rel_path,
                line=line,
            )
        return sid

    def _inspect_scope(self, tree: ast.AST, scope_name: str) -> None:
        func_nodes = [
            n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        visited_calls: set[int] = set()

        for fn in func_nodes:
            self._inspect_function(fn, visited_calls)

        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and id(node) not in visited_calls:
                self._maybe_record_call(
                    node,
                    func_name=scope_name,
                    in_unbounded_loop=False,
                    appends_raw_history=False,
                    sequential_count=1,
                    agent_id=None,
                    local_consts=self.string_consts,
                )

    def _inspect_function(
        self, fn: ast.FunctionDef | ast.AsyncFunctionDef, visited_calls: set[int]
    ) -> None:
        local_consts = dict(self.string_consts)
        local_models = dict(self.model_vars)
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign):
                val = _extract_string_value(node.value, local_consts)
                if val:
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            local_consts[t.id] = val
                            if "model" in t.id.lower() or resolve_model(val).provider != "unknown":
                                local_models[t.id] = val

        fn_src = ast.get_source_segment(self.source, fn) or ""
        appends_history = bool(
            re.search(r"\b(messages|history|conversation|context|chat_history)\s*\.\s*(append|extend)\s*\(", fn_src)
        )
        has_pruning = bool(
            re.search(r"(trim|prune|truncate|summarize|\[-\d+\s*:|max_history|window)", fn_src, re.IGNORECASE)
        )
        appends_raw_history = appends_history and not has_pruning

        unbounded_call_ids: set[int] = set()
        for node in ast.walk(fn):
            if isinstance(node, ast.While):
                loop_src = ast.get_source_segment(self.source, node) or ""
                has_cap = bool(
                    re.search(
                        r"(max_iter|max_retries|max_steps|max_turns|budget|limit|attempts\s*<\s*\d+|retries\s*<\s*\d+)",
                        loop_src,
                        re.IGNORECASE,
                    )
                )
                is_while_true = isinstance(node.test, ast.Constant) and node.test.value is True
                if is_while_true or not has_cap:
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Call):
                            unbounded_call_ids.add(id(sub))

        llm_calls: list[ast.Call] = []
        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and self._is_llm_call(node, local_models):
                llm_calls.append(node)
                visited_calls.add(id(node))

        if not llm_calls:
            return

        agent_id = self._ensure_agent(fn.name, fn.lineno)
        seq_len = len(llm_calls)

        for idx, call in enumerate(sorted(llm_calls, key=lambda c: getattr(c, "lineno", 0))):
            self._maybe_record_call(
                call,
                func_name=f"{fn.name}" if seq_len == 1 else f"{fn.name}#{idx + 1}",
                in_unbounded_loop=id(call) in unbounded_call_ids,
                appends_raw_history=appends_raw_history,
                sequential_count=seq_len,
                agent_id=agent_id,
                local_consts=local_consts,
                local_models=local_models,
            )

        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and id(node) not in visited_calls:
                chain = _attr_chain(node.func).lower()
                if "call_tool" in chain or "mcp" in chain:
                    tool_name = "mcp_tool"
                    if node.args:
                        arg_s = _extract_string_value(node.args[0], local_consts)
                        if arg_s:
                            tool_name = arg_s
                    tid = self._ensure_tool(tool_name, getattr(node, "lineno", fn.lineno), kind="mcp_server")
                    self.edges.append(
                        GraphEdge(source=agent_id, target=tid, label="MCP tool", kind="uses_tool")
                    )
                elif any(chain.endswith("." + s) or chain == s for s in SINK_HINTS):
                    sname = chain.split(".")[-1]
                    sid = self._ensure_sink(sname, getattr(node, "lineno", fn.lineno))
                    self.edges.append(
                        GraphEdge(source=agent_id, target=sid, label="writes", kind="writes_sink")
                    )

    def _is_llm_call(self, call: ast.Call, local_models: dict[str, str]) -> bool:
        chain = _attr_chain(call.func).lower()
        if not chain:
            return False
        if any(
            chain.endswith(cls)
            for cls in (
                "chatopenai",
                "chatanthropic",
                "chatgooglegenerativeai",
                "generativemodel",
                "agent",
            )
        ):
            for kw in call.keywords:
                if kw.arg in ("model", "model_name", "llm"):
                    return True
            if chain.endswith("generativemodel") and call.args:
                return True

        method = chain.split(".")[-1]
        if method in LLM_CALL_METHOD_NAMES:
            if any(h in chain for h in LLM_CLIENT_HINTS):
                return True
            for kw in call.keywords:
                if kw.arg == "model":
                    return True
        return False

    def _maybe_record_call(
        self,
        call: ast.Call,
        func_name: str,
        in_unbounded_loop: bool,
        appends_raw_history: bool,
        sequential_count: int,
        agent_id: str | None,
        local_consts: dict[str, str],
        local_models: dict[str, str] | None = None,
    ) -> None:
        lmodels = local_models or self.model_vars
        if not self._is_llm_call(call, lmodels):
            return

        call_src = ast.get_source_segment(self.source, call) or ""
        kw_map = {kw.arg: kw.value for kw in call.keywords if kw.arg}

        model_name = ""
        for key in ("model", "model_name"):
            if key in kw_map:
                model_name = _extract_string_value(kw_map[key], local_consts)
                if not model_name and isinstance(kw_map[key], ast.Name):
                    model_name = lmodels.get(kw_map[key].id, "")
                break
        if not model_name and call.args:
            cand = _extract_string_value(call.args[0], local_consts)
            if cand and resolve_model(cand).provider != "unknown":
                model_name = cand
        if not model_name:
            if "Anthropic SDK" in self.frameworks:
                model_name = "claude-3-5-sonnet"
            elif "Google Gemini" in self.frameworks or "Google GenAI" in self.frameworks:
                model_name = "gemini-2.5-pro"
            else:
                model_name = "gpt-4o"

        spec = resolve_model(model_name)

        system_prompt_text = ""
        if "system" in kw_map:
            system_prompt_text = _extract_string_value(kw_map["system"], local_consts)
        elif "system_instruction" in kw_map:
            system_prompt_text = _extract_string_value(kw_map["system_instruction"], local_consts)
        elif "messages" in kw_map and isinstance(kw_map["messages"], (ast.List, ast.Tuple)):
            for elt in kw_map["messages"].elts:
                if isinstance(elt, ast.Dict):
                    role_val = ""
                    content_val = ""
                    for k, v in zip(elt.keys, elt.values):
                        ks = _extract_string_value(k, local_consts) if k else ""
                        if ks == "role":
                            role_val = _extract_string_value(v, local_consts)
                        elif ks == "content":
                            content_val = _extract_string_value(v, local_consts)
                    if role_val == "system" and content_val:
                        system_prompt_text += content_val

        if not system_prompt_text:
            for cname, cval in local_consts.items():
                if ("system" in cname.lower() or "prompt" in cname.lower()) and cname in call_src:
                    system_prompt_text = cval
                    break

        sys_tokens = _estimate_tokens_from_text(system_prompt_text)
        base_input = max(900, sys_tokens + 650)
        if appends_raw_history:
            base_input = int(base_input * 2.4)
        base_output = 480

        has_cache = bool(
            re.search(r"(cache_control|cached_content|prompt_cache_key|ephemeral)", call_src, re.IGNORECASE)
        )
        has_max_tokens = any(
            k in kw_map for k in ("max_tokens", "max_completion_tokens", "max_output_tokens")
        )
        has_structured = any(
            k in kw_map for k in ("response_format", "output_schema", "structured_output", "response_schema")
        )

        bound_tools: list[str] = []
        if "tools" in kw_map:
            tval = kw_map["tools"]
            if isinstance(tval, (ast.List, ast.Tuple)):
                for elt in tval.elts:
                    if isinstance(elt, ast.Name):
                        bound_tools.append(elt.id)
                    elif isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                        bound_tools.append(elt.value)
                    else:
                        bound_tools.append("bound_tool")
            elif isinstance(tval, ast.Name):
                bound_tools.append(tval.id)

        lineno = getattr(call, "lineno", 1)
        node_id = f"llm_{_slug(self.rel_path)}_{_slug(func_name)}_{lineno}"
        calls_per_run = 3.5 if in_unbounded_loop else 1.0
        cached_tokens = int(sys_tokens * 0.8) if has_cache else 0

        signal = RawCallSignal(
            id=node_id,
            label=f"{func_name} ({spec.name})",
            kind="llm_call",
            file=self.rel_path,
            line=lineno,
            model=spec.name,
            provider=spec.provider,
            avg_input_tokens=float(base_input),
            avg_cached_tokens=float(cached_tokens),
            avg_output_tokens=float(base_output if has_max_tokens else base_output * 1.9),
            system_prompt_tokens=float(sys_tokens),
            calls_per_run=calls_per_run,
            has_prompt_cache=has_cache,
            has_max_tokens=has_max_tokens,
            has_structured_output=has_structured,
            in_unbounded_loop=in_unbounded_loop,
            retry_multiplier=3.5 if in_unbounded_loop else 1.0,
            context_growth_ratio=2.6 if appends_raw_history else 1.0,
            appends_raw_history=appends_raw_history,
            sequential_chain_len=sequential_count,
            task_hint=_infer_task_hint(func_name, system_prompt_text),
            framework=", ".join(sorted(self.frameworks)) if self.frameworks else "Python",
            metadata={"bound_tools": bound_tools},
        )
        self.signals.append(signal)

        parent_id = agent_id or self._ensure_agent(Path(self.rel_path).stem, lineno)
        self.edges.append(
            GraphEdge(
                source=parent_id,
                target=node_id,
                label=f"{calls_per_run:.1f}x/run" if calls_per_run != 1.0 else "calls",
                kind="loops_to" if in_unbounded_loop else "calls_llm",
                calls_per_run=calls_per_run,
                tokens_per_run=int((base_input + signal.avg_output_tokens) * calls_per_run),
            )
        )

        for tname in bound_tools:
            tid = self._ensure_tool(tname, lineno)
            self.edges.append(
                GraphEdge(source=node_id, target=tid, label="tool", kind="uses_tool")
            )


# --- JS/TS Structural Scanner ---

_JSTS_CALL_RE = re.compile(
    r"(?:"
    r"chat\.completions\.create"
    r"|responses\.create"
    r"|messages\.create"
    r"|generateText"
    r"|streamText"
    r"|generateObject"
    r"|generateContent"
    r"|new\s+ChatOpenAI"
    r"|new\s+ChatAnthropic"
    r")\s*\(",
    re.MULTILINE,
)

_JSTS_MODEL_RE = re.compile(r"""model\s*:\s*['"]([^'"]+)['"]""")
_JSTS_CONST_PROMPT_RE = re.compile(
    r"""(?:const|let|var)\s+([A-Za-z0-9_]*(?:PROMPT|SYSTEM|INSTRUCTIONS)[A-Za-z0-9_]*)\s*=\s*(?:`([\s\S]*?)`|['"]([^'"]*)['"])""",
    re.IGNORECASE,
)


def _scan_jsts_file(rel_path: str, source: str) -> tuple[list[RawCallSignal], list[GraphEdge]]:
    signals: list[RawCallSignal] = []
    edges: list[GraphEdge] = []
    matches = list(_JSTS_CALL_RE.finditer(source))
    if not matches:
        return signals, edges

    prompt_consts: dict[str, str] = {}
    for pm in _JSTS_CONST_PROMPT_RE.finditer(source):
        prompt_consts[pm.group(1)] = pm.group(2) or pm.group(3) or ""

    agent_id = f"agent_{_slug(rel_path)}"
    agent_label = Path(rel_path).stem
    signals.append(
        RawCallSignal(
            id=agent_id,
            label=agent_label,
            kind="agent",
            file=rel_path,
            line=1,
            framework="TypeScript/JS",
        )
    )

    has_history_push = bool(
        re.search(r"\b(messages|history|conversation)\s*\.\s*push\s*\(", source)
    ) and not bool(re.search(r"(slice\s*\(\s*-|trim|prune|truncate)", source, re.IGNORECASE))

    seq_len = len(matches)
    for idx, m in enumerate(matches):
        lineno = source[: m.start()].count("\n") + 1
        window = source[m.start() : min(len(source), m.start() + 1400)]
        before = source[max(0, m.start() - 500) : m.start()]

        model_match = _JSTS_MODEL_RE.search(window)
        raw_model = model_match.group(1) if model_match else "gpt-4o"
        spec = resolve_model(raw_model)

        fn_matches = list(
            re.finditer(r"(?:async\s+)?function\s+([A-Za-z0-9_]+)|const\s+([A-Za-z0-9_]+)\s*=\s*(?:async\s*)?\(", before)
        )
        fn_name = agent_label
        if fn_matches:
            last_fn = fn_matches[-1]
            fn_name = last_fn.group(1) or last_fn.group(2) or agent_label

        in_unbounded = bool(re.search(r"while\s*\(\s*true\s*\)", before)) and not bool(
            re.search(r"(maxRetries|maxIter|maxTurns|budget)", before + window, re.IGNORECASE)
        )
        has_cache = bool(re.search(r"(cache_control|cacheControl|ephemeral|cachedContent)", window, re.IGNORECASE))
        has_max_tokens = bool(re.search(r"(max_tokens|maxTokens|maxOutputTokens)", window))
        has_structured = bool(re.search(r"(response_format|schema\s*:|generateObject)", window))

        sys_text = ""
        for cname, cval in prompt_consts.items():
            if cname in window:
                sys_text = cval
                break
        if not sys_text:
            inline_sys = re.search(r"""system\s*:\s*(?:`([\s\S]*?)`|['"]([^'"]*)['"])""", window)
            if inline_sys:
                sys_text = inline_sys.group(1) or inline_sys.group(2) or ""

        sys_tokens = _estimate_tokens_from_text(sys_text)
        base_input = max(850, sys_tokens + 600)
        if has_history_push:
            base_input = int(base_input * 2.2)
        base_output = 450 if has_max_tokens else 880
        calls_per_run = 3.2 if in_unbounded else 1.0

        node_id = f"llm_{_slug(rel_path)}_{_slug(fn_name)}_{lineno}"
        label = f"{fn_name} ({spec.name})" if seq_len == 1 else f"{fn_name}#{idx + 1} ({spec.name})"
        signals.append(
            RawCallSignal(
                id=node_id,
                label=label,
                kind="llm_call",
                file=rel_path,
                line=lineno,
                model=spec.name,
                provider=spec.provider,
                avg_input_tokens=float(base_input),
                avg_cached_tokens=float(int(sys_tokens * 0.8) if has_cache else 0),
                avg_output_tokens=float(base_output),
                system_prompt_tokens=float(sys_tokens),
                calls_per_run=calls_per_run,
                has_prompt_cache=has_cache,
                has_max_tokens=has_max_tokens,
                has_structured_output=has_structured,
                in_unbounded_loop=in_unbounded,
                retry_multiplier=3.2 if in_unbounded else 1.0,
                context_growth_ratio=2.4 if has_history_push else 1.0,
                appends_raw_history=has_history_push,
                sequential_chain_len=seq_len,
                task_hint=_infer_task_hint(fn_name, sys_text),
                framework="TypeScript/JS",
            )
        )
        edges.append(
            GraphEdge(
                source=agent_id,
                target=node_id,
                label=f"{calls_per_run:.1f}x/run" if calls_per_run != 1.0 else "calls",
                kind="loops_to" if in_unbounded else "calls_llm",
                calls_per_run=calls_per_run,
                tokens_per_run=int((base_input + base_output) * calls_per_run),
            )
        )

    return signals, edges


def scan_codebase(root_path: str | Path) -> tuple[list[RawCallSignal], list[GraphEdge]]:
    """Scan a repository directory (or single Python/JS/TS file) for AI agent architecture & LLM call sites."""
    root = Path(root_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Path does not exist: {root}")

    files_to_scan: list[Path] = []
    if root.is_file():
        files_to_scan.append(root)
        base_dir = root.parent
    else:
        base_dir = root
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fname in sorted(filenames):
                if fname.endswith((".py", ".ts", ".tsx", ".js", ".jsx", ".mjs")):
                    files_to_scan.append(Path(dirpath) / fname)

    all_signals: list[RawCallSignal] = []
    all_edges: list[GraphEdge] = []
    seen_ids: set[str] = set()

    for fpath in files_to_scan:
        rel = str(fpath.relative_to(base_dir))
        try:
            source = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        if fpath.suffix == ".py":
            try:
                tree = ast.parse(source, filename=rel)
            except SyntaxError:
                continue
            visitor = _PythonFileVisitor(rel, source)
            sigs, edgs = visitor.analyze(tree)
        else:
            sigs, edgs = _scan_jsts_file(rel, source)

        for s in sigs:
            if s.id not in seen_ids:
                seen_ids.add(s.id)
                all_signals.append(s)
        all_edges.extend(edgs)

    return all_signals, all_edges
