"""Up-to-date LLM token pricing table (USD per 1M tokens) and cost math."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelSpec:
    name: str
    provider: str
    tier: str  # "frontier" | "mid" | "fast"
    input_per_1m: float
    cached_input_per_1m: float
    output_per_1m: float
    recommended_fast_alt: str


MODEL_PRICING: dict[str, ModelSpec] = {
    # OpenAI
    "gpt-5": ModelSpec("gpt-5", "openai", "frontier", 5.00, 1.25, 15.00, "gpt-5-mini"),
    "gpt-5-mini": ModelSpec("gpt-5-mini", "openai", "fast", 0.30, 0.075, 1.20, "gpt-5-mini"),
    "gpt-4o": ModelSpec("gpt-4o", "openai", "frontier", 2.50, 1.25, 10.00, "gpt-4o-mini"),
    "gpt-4o-mini": ModelSpec("gpt-4o-mini", "openai", "fast", 0.15, 0.075, 0.60, "gpt-4o-mini"),
    "gpt-4.1": ModelSpec("gpt-4.1", "openai", "frontier", 2.00, 0.50, 8.00, "gpt-4.1-mini"),
    "gpt-4.1-mini": ModelSpec("gpt-4.1-mini", "openai", "fast", 0.40, 0.10, 1.60, "gpt-4.1-nano"),
    "gpt-4.1-nano": ModelSpec("gpt-4.1-nano", "openai", "fast", 0.10, 0.025, 0.40, "gpt-4.1-nano"),
    "gpt-4-turbo": ModelSpec("gpt-4-turbo", "openai", "frontier", 10.00, 5.00, 30.00, "gpt-4o-mini"),
    "o1": ModelSpec("o1", "openai", "frontier", 15.00, 7.50, 60.00, "o4-mini"),
    "o1-mini": ModelSpec("o1-mini", "openai", "mid", 1.10, 0.55, 4.40, "gpt-4o-mini"),
    "o3": ModelSpec("o3", "openai", "frontier", 10.00, 2.50, 40.00, "o4-mini"),
    "o3-mini": ModelSpec("o3-mini", "openai", "mid", 1.10, 0.55, 4.40, "gpt-4o-mini"),
    "o4-mini": ModelSpec("o4-mini", "openai", "mid", 1.10, 0.275, 4.40, "gpt-4.1-mini"),
    # Anthropic
    "claude-opus-4": ModelSpec("claude-opus-4", "anthropic", "frontier", 15.00, 1.50, 75.00, "claude-3-5-haiku"),
    "claude-3-opus": ModelSpec("claude-3-opus", "anthropic", "frontier", 15.00, 1.50, 75.00, "claude-3-5-haiku"),
    "claude-sonnet-4": ModelSpec("claude-sonnet-4", "anthropic", "frontier", 3.00, 0.30, 15.00, "claude-3-5-haiku"),
    "claude-3-7-sonnet": ModelSpec("claude-3-7-sonnet", "anthropic", "frontier", 3.00, 0.30, 15.00, "claude-3-5-haiku"),
    "claude-3-5-sonnet": ModelSpec("claude-3-5-sonnet", "anthropic", "frontier", 3.00, 0.30, 15.00, "claude-3-5-haiku"),
    "claude-3-5-haiku": ModelSpec("claude-3-5-haiku", "anthropic", "fast", 0.80, 0.08, 4.00, "claude-3-5-haiku"),
    "claude-haiku-4": ModelSpec("claude-haiku-4", "anthropic", "fast", 0.80, 0.08, 4.00, "claude-haiku-4"),
    # Google Gemini
    "gemini-2.5-pro": ModelSpec("gemini-2.5-pro", "google", "frontier", 1.25, 0.31, 10.00, "gemini-2.5-flash"),
    "gemini-1.5-pro": ModelSpec("gemini-1.5-pro", "google", "frontier", 1.25, 0.31, 5.00, "gemini-2.0-flash"),
    "gemini-2.5-flash": ModelSpec("gemini-2.5-flash", "google", "fast", 0.15, 0.0375, 0.60, "gemini-2.5-flash"),
    "gemini-2.0-flash": ModelSpec("gemini-2.0-flash", "google", "fast", 0.10, 0.025, 0.40, "gemini-2.0-flash"),
    "gemini-1.5-flash": ModelSpec("gemini-1.5-flash", "google", "fast", 0.075, 0.01875, 0.30, "gemini-1.5-flash"),
    # DeepSeek / Mistral / Open Weights
    "deepseek-reasoner": ModelSpec("deepseek-reasoner", "deepseek", "mid", 0.55, 0.14, 2.19, "deepseek-chat"),
    "deepseek-chat": ModelSpec("deepseek-chat", "deepseek", "fast", 0.27, 0.07, 1.10, "deepseek-chat"),
    "mistral-large": ModelSpec("mistral-large", "mistral", "frontier", 2.00, 1.00, 6.00, "mistral-small"),
    "mistral-small": ModelSpec("mistral-small", "mistral", "fast", 0.20, 0.10, 0.60, "mistral-small"),
    "llama-3.3-70b": ModelSpec("llama-3.3-70b", "meta", "fast", 0.59, 0.30, 0.79, "llama-3.3-70b"),
}

DEFAULT_UNKNOWN_MODEL = ModelSpec(
    name="unknown-llm",
    provider="unknown",
    tier="mid",
    input_per_1m=2.00,
    cached_input_per_1m=1.00,
    output_per_1m=8.00,
    recommended_fast_alt="gpt-4o-mini",
)


def resolve_model(model_name: str | None) -> ModelSpec:
    """Resolve a raw or versioned model string to its ModelSpec."""
    if not model_name:
        return DEFAULT_UNKNOWN_MODEL
    cleaned = model_name.strip().lower()
    # Strip provider prefix like "openai/gpt-4o" or "anthropic:claude-3-5-sonnet"
    for sep in ("/", ":"):
        if sep in cleaned:
            cleaned = cleaned.split(sep, 1)[1]

    if cleaned in MODEL_PRICING:
        return MODEL_PRICING[cleaned]

    # Longest-prefix match so "gpt-4o-mini-2024-07-18" matches "gpt-4o-mini" before "gpt-4o"
    best_match: ModelSpec | None = None
    best_len = 0
    for key, spec in MODEL_PRICING.items():
        if key in cleaned and len(key) > best_len:
            best_match = spec
            best_len = len(key)
    if best_match is not None:
        return best_match

    # Heuristic fallback by family keywords
    if "opus" in cleaned:
        return MODEL_PRICING["claude-opus-4"]
    if "sonnet" in cleaned:
        return MODEL_PRICING["claude-3-5-sonnet"]
    if "haiku" in cleaned:
        return MODEL_PRICING["claude-3-5-haiku"]
    if "gpt-4o-mini" in cleaned or "mini" in cleaned:
        return MODEL_PRICING["gpt-4o-mini"]
    if "gpt-4" in cleaned:
        return MODEL_PRICING["gpt-4o"]
    if "gemini" in cleaned and "flash" in cleaned:
        return MODEL_PRICING["gemini-2.5-flash"]
    if "gemini" in cleaned:
        return MODEL_PRICING["gemini-2.5-pro"]
    return DEFAULT_UNKNOWN_MODEL


def calculate_call_cost(
    model_name: str | None,
    input_tokens: float,
    output_tokens: float,
    cached_tokens: float = 0.0,
) -> float:
    """Return USD cost for a single LLM call."""
    spec = resolve_model(model_name)
    cached = max(0.0, min(cached_tokens, input_tokens))
    uncached_input = max(0.0, input_tokens - cached)
    out = max(0.0, output_tokens)
    cost = (
        (uncached_input / 1_000_000.0) * spec.input_per_1m
        + (cached / 1_000_000.0) * spec.cached_input_per_1m
        + (out / 1_000_000.0) * spec.output_per_1m
    )
    return cost
