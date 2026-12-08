"""What the bot knows about the data, loaded from config/schema.json."""
import json
from dataclasses import dataclass

from pumpbot.bot.db import QueryError, run_query
from pumpbot.paths import SCHEMA_PATH

MAX_VALUES = 30  # category values listed per column


@dataclass
class Context:
    schema: dict
    allowed: dict          # {table: {columns the bot may read}}
    as_of: str = None      # the date the data runs up to


def load():
    schema = json.loads(SCHEMA_PATH.read_text())
    allowed = {t: {c for c, ci in info["columns"].items() if ci.get("use")}
               for t, info in schema["tables"].items() if info.get("use", True)}
    return Context(schema, allowed)


def find_as_of(ctx, con):
    try:
        ctx.as_of = run_query(con, "SELECT MAX(as_of) FROM asset_metrics")[1][0][0]
    except QueryError:
        ctx.as_of = None


def date_note(ctx):
    if ctx.as_of:
        return (f"The data runs up to {ctx.as_of}. Treat {ctx.as_of} as 'today' for questions "
                f"about recent or upcoming work.")
    return "No as_of date is available; say so if a question depends on the current date."


def schema_text(ctx, tables=None):
    """Describe the given tables (or all tables in use): columns, links between them, business rules."""
    tables = [t for t in (tables or ctx.allowed) if t in ctx.allowed]
    lines = []
    for t in tables:
        info = ctx.schema["tables"][t]
        lines.append(f"\nTable {t} ({info['rows']} rows): {info.get('description', '')}")
        for c, ci in info["columns"].items():
            if c not in ctx.allowed[t]:
                continue
            line = f"- {c} ({ci.get('kind', '')})"
            if ci.get("description"):
                line += f": {ci['description']}"
            if ci.get("values"):
                vals = ci["values"][:MAX_VALUES]
                line += f". Values: {', '.join(map(str, vals))}{' ...' if len(ci['values']) > MAX_VALUES else ''}"
            lines.append(line)

    links = [r for r in ctx.schema.get("relations", [])
             if r.get("confirmed") and not r.get("rejected")
             and r["from"].split(".")[0] in tables and r["to"].split(".")[0] in tables]
    if links:
        lines.append("\nHow tables link (only join on these):")
        lines += [f"- {r['from']} = {r['to']}" + (f": {r['description']}" if r.get("description") else "")
                  for r in links]

    rules = ctx.schema.get("business_rules", {})
    rule_lines = [f"- {k.replace('_', ' ')}: {', '.join(map(str, v)) if isinstance(v, list) else v}"
                  for k, v in rules.items() if k != "notes" and not k.endswith("_column") and v]
    rule_lines += [f"- {n}" for n in rules.get("notes", [])]
    if rule_lines:
        lines.append("\nBusiness rules:")
        lines += rule_lines
    return "\n".join(lines)