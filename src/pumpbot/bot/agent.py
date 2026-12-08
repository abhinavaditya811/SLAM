"""Runs one specialist (sub-agent) on one standalone task."""
import json

from pumpbot.bot.context import date_note, schema_text
from pumpbot.bot.db import QueryError
from pumpbot.bot.llm import chat, clean_answer
from pumpbot.bot.skills import Tool, rows

MAX_STEPS = 6  # tool calls allowed per task

AGENT_PROMPT = """You are the {name} specialist for maintenance work order data.
{instructions}

Rules:
- Get data with your tools. Answer ONLY from tool results; never invent numbers.
- Prefer the specific tools. Use run_sql only if none fits. In SQL, use only the tables and columns
  below, name columns explicitly (no SELECT *), and only join on the listed links.
- Failures are is_failure = 1; preventive maintenance is is_pm = 1.
- Dates are text in 'YYYY-MM-DD HH:MM:SS' format. Use date() and julianday() for date math.
- If a tool returns an error, read it, fix the call, and try again.
- If the question could mean different things, say which meaning you used.
- Keep answers short. Mention what the numbers are based on.

{date_note}

Data available:
{schema}
"""


def _run_sql(con, ctx, args):
    return rows(con, str(args.get("query", "")))


RUN_SQL = Tool("run_sql", "Run one read-only SQLite SELECT query. Use only if no other tool fits.",
               {"type": "object", "properties": {"query": {"type": "string", "description": "One SELECT."}},
                "required": ["query"]},
               _run_sql)


def system_prompt(skill, ctx):
    return AGENT_PROMPT.format(name=skill.name, instructions=skill.instructions,
                               date_note=date_note(ctx), schema=schema_text(ctx, skill.tables))


def _execute(tool, con, ctx, raw_args):
    args = raw_args or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return {"error": "Arguments must be a JSON object."}
    if tool.name == "run_sql":
        print(f"  SQL> {args.get('query', '')}")
    else:
        print(f"  tool> {tool.name} {json.dumps(args)}")
    try:
        result = tool.func(con, ctx, args)
    except (QueryError, ValueError) as e:
        print(f"  !  {e}")
        return {"error": str(e)}
    print(f"  ({result.get('total_rows', '?')} rows)")
    return result


def run_skill(skill, task, con, ctx):
    tools = {t.name: t for t in skill.tools}
    tools["run_sql"] = RUN_SQL
    messages = [{"role": "system", "content": system_prompt(skill, ctx)}, {"role": "user", "content": task}]
    for _ in range(MAX_STEPS):
        msg = chat(messages, tools=[t.spec() for t in tools.values()])
        calls = msg.get("tool_calls") or []
        if not calls:
            return clean_answer(msg.get("content"))
        messages.append(msg)
        for call in calls:
            name = call.get("function", {}).get("name", "")
            tool = tools.get(name)
            result = (_execute(tool, con, ctx, call["function"].get("arguments")) if tool
                      else {"error": f"Unknown tool {name}. Available: {', '.join(tools)}"})
            messages.append({"role": "tool", "tool_name": name, "content": json.dumps(result, default=str)})
    return "I couldn't finish within the allowed number of steps. Try a simpler or more specific question."