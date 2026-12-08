"""Picks a specialist for each message and turns follow-ups into standalone questions."""
import json

from pumpbot.bot.llm import chat, clean_answer

ROUTER_PROMPT = """You route questions about maintenance work order data to the right specialist.

Specialists:
{skills}

Read the conversation so far and the new message, then reply with JSON:
- "skill": the specialist that fits best. Use "explorer" if none fits clearly.
- "task": the new message rewritten as a complete, standalone question. If it's a follow-up
  (for example "same but for last year" or "those assets"), fill in what it refers to from the
  conversation. If it's a new topic, keep it as asked. Don't answer the question yourself.
"""


def route(question, history, skills):
    """Returns (skill name, standalone task). history: list of (task, answer) pairs."""
    listing = "\n".join(f"- {s.name}: {s.description}" for s in skills.values())
    convo = "\n".join(f"User: {q}\nAssistant: {a[:400]}" for q, a in history) or "(none)"
    messages = [{"role": "system", "content": ROUTER_PROMPT.format(skills=listing)},
                {"role": "user", "content": f"Conversation so far:\n{convo}\n\nNew message: {question}"}]
    fmt = {"type": "object", "required": ["skill", "task"], "properties": {
        "skill": {"type": "string", "enum": list(skills)}, "task": {"type": "string"}}}
    try:
        data = json.loads(clean_answer(chat(messages, fmt=fmt).get("content")))
        skill, task = data.get("skill"), (data.get("task") or "").strip()
    except (json.JSONDecodeError, AttributeError, TypeError):
        return "explorer", question
    return (skill if skill in skills else "explorer"), (task or question)