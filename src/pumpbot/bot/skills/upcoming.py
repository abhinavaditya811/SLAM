"""Upcoming and overdue service."""
from pumpbot.bot.skills import ASSET, METRICS, Skill, Tool, as_int, need, pick, rows


def pm_due(con, ctx, args):
    need(ctx, METRICS, ASSET, "days_until_pm_due")
    within = as_int(args.get("within_days"), 30, 0, 3650)
    include_overdue = args.get("include_overdue", True) not in (False, "false", "False")
    cols = pick(ctx, METRICS, [ASSET, "assetclass", "last_pm", "pm_interval_days", "next_pm_due", "days_until_pm_due"])
    where = "days_until_pm_due <= ?" + ("" if include_overdue else " AND days_until_pm_due >= 0")
    return rows(con, f"SELECT {', '.join(cols)} FROM {METRICS} WHERE {where} ORDER BY days_until_pm_due", (within,))


def failure_watchlist(con, ctx, args):
    need(ctx, METRICS, ASSET, "failure_due_ratio", "failures")
    n = as_int(args.get("top_n"), 10, 1, 100)
    min_failures = as_int(args.get("min_failures"), 3, 2, 1000)
    cols = pick(ctx, METRICS, [ASSET, "assetclass", "failures", "mtbf_days", "days_since_last_failure",
                              "failure_due_ratio"])
    return rows(con, f"SELECT {', '.join(cols)} FROM {METRICS} WHERE failure_due_ratio IS NOT NULL "
                    f"AND failures >= ? ORDER BY failure_due_ratio DESC LIMIT ?", (min_failures, n))


SKILL = Skill(
    name="upcoming_service",
    description="Upcoming or overdue service: PMs due soon or overdue, assets at or past their usual "
                "failure interval, which assets are likely to need service soon.",
    instructions="You answer questions about upcoming and overdue service. PM due dates are estimates "
                "from each asset's typical PM interval. failure_due_ratio compares days since the last "
                "failure with the asset's MTBF: it is a statistical signal, not a certainty, so say so.",
    tables=[METRICS],
    tools=[
        Tool("pm_due", "Assets with a PM due within N days of the as_of date (and overdue ones).",
            {"type": "object", "properties": {
                "within_days": {"type": "integer", "description": "Days ahead to look (default 30)."},
                "include_overdue": {"type": "boolean", "description": "Include overdue PMs (default true)."}}},
            pm_due),
        Tool("failure_watchlist", "Assets most past their usual failure interval (highest failure_due_ratio).",
            {"type": "object", "properties": {
                "top_n": {"type": "integer", "description": "How many assets (default 10)."},
                "min_failures": {"type": "integer", "description": "Only assets with at least this many "
                                                                    "failures (default 3)."}}},
            failure_watchlist),
    ],
)