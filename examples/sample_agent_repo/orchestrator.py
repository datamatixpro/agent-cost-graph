"""Example multi-agent Python orchestrator with common Token-Bleed anti-patterns."""

import openai
import anthropic

STATIC_COMPANY_HANDBOOK = (
    "You are the enterprise support and compliance orchestrator for AcmeCloud. "
    "Follow every SLA, billing policy, GDPR rule, and escalation playbook strictly. "
) * 65  # ~1,600+ tokens resent uncached on every call

client = openai.OpenAI()
claude = anthropic.Anthropic()


def classify_ticket_intent(ticket_text: str) -> str:
    """Frontier overkill: uses gpt-4o just to classify into 4 buckets."""
    resp = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "Classify intent into billing, bug, sales, or security."},
            {"role": "user", "content": ticket_text},
        ],
    )
    return resp.choices[0].message.content


def sql_self_correcting_agent(question: str, db_tool):
    """Unbounded while loop + raw history append without pruning."""
    messages = [{"role": "system", "content": STATIC_COMPANY_HANDBOOK}]
    while True:
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=messages,
            tools=[db_tool],
        )
        messages.append({"role": "assistant", "content": str(resp)})
        if "FINAL_SQL" in str(resp):
            return resp


def compliance_review_pipeline(draft_text: str):
    """Redundant sequential calls on claude-3-5-sonnet without prompt caching or max_tokens."""
    tone = claude.messages.create(
        model="claude-3-5-sonnet",
        system=STATIC_COMPANY_HANDBOOK,
        messages=[{"role": "user", "content": f"Check tone: {draft_text}"}],
    )
    pii = claude.messages.create(
        model="claude-3-5-sonnet",
        system=STATIC_COMPANY_HANDBOOK,
        messages=[{"role": "user", "content": f"Extract PII: {draft_text}"}],
    )
    return tone, pii
