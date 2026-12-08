"""Skills: specialists the router can hand a question to.

Each skill has a description (for the router), focused instructions, the tables it
needs, and its own tools: tested queries for common questions. Every skill also gets
run_sql as a fallback. To add a skill, copy one of the files in this folder and add
it to load_skills() below.
"""
from dataclasses import dataclass, field
from typing import Callable

from pumpbot.bot.db import run_query

# Column names used by the tools (they match clean.py and metrics.py)
ASSET = "assetnum"
WORK_ORDER = "wonum"
METRICS = "asset_metrics"
WORK_ORDERS = "work_orders_clean"
GROUP_COLUMNS = ["assetnum", "assetclass", "manufacturer"]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    func: Callable  # func(con, ctx, args) -> dict

    def spec(self):
        return {"type": "function",
                "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


@dataclass
class Skill:
    name: str
    description: str       # tells the router when to pick this skill
    instructions: str      # extra guidance for the specialist
    tables: list = None    # tables shown to the specialist (None = all)
    tools: list = field(default_factory=list)


# ---------- helpers for writing tools ----------

def rows(con, sql, params=(), limit=50):
    cols, data, truncated = run_query(con, sql, params)
    return {"columns": cols, "rows": [list(r) for r in data[:limit]],
            "total_rows": f"{len(data)}{'+' if truncated else ''}"}


def need(ctx, table, *cols):
    """Stop with a clear message if a table or column isn't available to the bot."""
    if table not in ctx.allowed:
        raise ValueError(f"Table {table} isn't available (check 'use' in schema.json).")
    missing = [c for c in cols if c not in ctx.allowed[table]]
    if missing:
        raise ValueError(f"{table} has no usable column(s): {', '.join(missing)}.")


def pick(ctx, table, cols):
    """The subset of cols the bot is allowed to read."""
    return [c for c in cols if c in ctx.allowed.get(table, set())]


def as_int(value, default, lo, hi):
    try:
        return max(lo, min(hi, int(value)))
    except (TypeError, ValueError):
        return default


def group_column(ctx, table, value, default="assetclass"):
    col = value or default
    if col not in GROUP_COLUMNS:
        raise ValueError(f"group_by must be one of: {', '.join(GROUP_COLUMNS)}")
    need(ctx, table, col)
    return col


def load_skills():
    from . import asset_history, explorer, reliability, upcoming
    skills = [upcoming.SKILL, reliability.SKILL, asset_history.SKILL, explorer.SKILL]
    return {s.name: s for s in skills}