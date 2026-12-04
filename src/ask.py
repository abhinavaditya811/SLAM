"""Step 4: ask questions about the data in plain English.

    python src/ask.py

The model (via Ollama) writes SQL, the query runs read-only, and the model
answers from the results. Every SQL query is shown so you can check it.
"""
import json
import os
import urllib.error
import urllib.request
from datetime import date

from build_schema import SCHEMA_PATH
from db import QueryError, connect_for_bot, run_query

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("MODEL", "qwen3:4b")
THINK = os.environ.get("THINK", "0") == "1"  # slower, sometimes more accurate
MAX_STEPS = 6          # tool calls allowed per question
ROWS_TO_MODEL = 50     # rows of each result sent to the model
MAX_VALUES = 30        # category values listed per column in the prompt

TOOLS = [{
    "type": "function",
    "function": {
        "name": "run_sql",
        "description": "Run one read-only SQLite SELECT query and get the results.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "A single SQLite SELECT statement."}},
            "required": ["query"],
        },
    },
}]


def load_schema():
    """Returns (schema_text_for_prompt, {table: allowed columns})."""
    schema = json.loads(SCHEMA_PATH.read_text())
    lines, allowed = [], {}

    for t, info in schema["tables"].items():
        if not info.get("use", True):
            continue
        cols = {c: ci for c, ci in info["columns"].items() if ci.get("use")}
        allowed[t] = set(cols)
        lines.append(f"\nTable {t} ({info['rows']} rows): {info.get('description', '')}")
        for c, ci in cols.items():
            line = f"- {c} ({ci.get('kind', '')})"
            if ci.get("description"):
                line += f": {ci['description']}"
            if ci.get("values"):
                vals = ci["values"][:MAX_VALUES]
                line += f". Values: {', '.join(map(str, vals))}{' ...' if len(ci['values']) > MAX_VALUES else ''}"
            lines.append(line)

    links = [r for r in schema.get("relations", []) if r.get("confirmed") and not r.get("rejected")]
    if links:
        lines.append("\nHow tables link (only join on these):")
        lines += [f"- {r['from']} = {r['to']}" + (f": {r['description']}" if r.get("description") else "")
                  for r in links]

    rules = schema.get("business_rules", {})
    rule_lines = [f"- {k.replace('_', ' ')}: {', '.join(map(str, v)) if isinstance(v, list) else v}"
                  for k, v in rules.items() if k != "notes" and v]
    rule_lines += [f"- {n}" for n in rules.get("notes", [])]
    if rule_lines:
        lines.append("\nBusiness rules:")
        lines += rule_lines
    return "\n".join(lines), allowed


SYSTEM_PROMPT = """You answer questions about maintenance work order data by querying a SQLite database.

Rules:
- Use the run_sql tool to get data. Answer ONLY from query results; never invent numbers.
- Use only the tables and columns listed below. Name columns explicitly; never use SELECT *.
- Only join tables using the links listed below. Many questions need just one table.
- Count work orders with COUNT(DISTINCT <work order id column>) in case of repeated rows.
- If a query fails, read the error, fix the query, and try again.
- If the data can't answer the question, say so.
- Keep answers short. Mention what the numbers are based on.

Today's date is {today}.

Database:
{schema}
"""


def chat(messages):
    body = {"model": MODEL, "messages": messages, "tools": TOOLS, "stream": False,
            "think": THINK, "options": {"temperature": 0.1}}
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())["message"]


def run_tool(con, call):
    fn = call.get("function", {})
    args = fn.get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return {"error": "Arguments must be JSON with a 'query' field."}
    if fn.get("name") != "run_sql":
        return {"error": f"Unknown tool {fn.get('name')}. Use run_sql."}
    query = str(args.get("query", ""))
    print(f"\n  SQL> {query}")
    try:
        cols, rows, truncated = run_query(con, query)
    except QueryError as e:
        print(f"  !  {e}")
        return {"error": str(e)}
    print(f"  ({len(rows)}{'+' if truncated else ''} rows)")
    return {"columns": cols, "rows": [list(r) for r in rows[:ROWS_TO_MODEL]],
            "total_rows": f"{len(rows)}{'+' if truncated else ''}",
            "note": "Only the first rows are shown." if len(rows) > ROWS_TO_MODEL else ""}


def ask(con, system_prompt, question, history):
    messages = [{"role": "system", "content": system_prompt}, *history, {"role": "user", "content": question}]
    for _ in range(MAX_STEPS):
        msg = chat(messages)
        calls = msg.get("tool_calls") or []
        if not calls:
            return (msg.get("content") or "").strip()
        messages.append(msg)
        for call in calls:
            result = run_tool(con, call)
            messages.append({"role": "tool", "tool_name": call.get("function", {}).get("name", ""),
                             "content": json.dumps(result, default=str)})
    return "I couldn't finish within the allowed number of steps. Try a simpler or more specific question."


def main():
    schema_text, allowed = load_schema()
    con = connect_for_bot(allowed)
    system_prompt = SYSTEM_PROMPT.format(today=date.today().isoformat(), schema=schema_text)
    history = []
    print(f"Model: {MODEL}. Ask a question about the work orders, or type 'exit'.")
    while True:
        try:
            q = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if q.lower() in {"exit", "quit"}:
            break
        if not q:
            continue
        try:
            answer = ask(con, system_prompt, q, history)
        except urllib.error.URLError as e:
            print(f"Can't reach Ollama at {OLLAMA_URL} ({e.reason}). Is the Ollama app running?")
            continue
        print(f"\nbot> {answer}")
        history = (history + [{"role": "user", "content": q}, {"role": "assistant", "content": answer}])[-6:]


if __name__ == "__main__":
    main()