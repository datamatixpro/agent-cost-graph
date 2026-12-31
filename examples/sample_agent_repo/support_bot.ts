// Example TypeScript support agent with Anthropic & OpenAI calls
import Anthropic from "@anthropic-ai/sdk";

const SYSTEM_PROMPT =
  "You are an enterprise billing & compliance specialist for AcmeCloud. " +
  "Always cite policy sections, audit trails, and refund eligibility rules. ".repeat(45);

export async function routeSupportTicket(anthropic: Anthropic, ticket: string) {
  const messages: Array<{ role: string; content: string }> = [
    { role: "user", content: ticket },
  ];

  while (true) {
    const res = await anthropic.messages.create({
      model: "claude-opus-4",
      system: SYSTEM_PROMPT,
      messages,
    });
    messages.push({ role: "assistant", content: JSON.stringify(res) });
    if (res) {
      return res;
    }
  }
}
