"""Failure history and reliability."""
from pumpbot.bot.skills import (METRICS, WORK_ORDER, WORK_ORDERS, Skill, Tool, as_int, group_column, need, rows)


def _count(ctx):
    return f"COUNT(DISTINCT {WORK_ORDER})" if WORK_ORDER in ctx.allowed.get(WORK_ORDERS, set()) else "COUNT(*)"


def _since(ctx, days):
    """SQL condition and params for 'in the last N days before as_of' (0 = all time)."""
    if not days or not ctx.as_of:
        return "", ()
    return " AND reportdate >= date(?, ?)", (ctx.as_of, f"-{days} days")


def top_failing(con, ctx, args):
    group = group_column(ctx, WORK_ORDERS, args.get("group_by"), default="assetnum")
    need(ctx, WORK_ORDERS, "is_failure", "reportdate")
    n = as_int(args.get("top_n"), 10, 1, 100)
    cond, params = _since(ctx, as_int(args.get("days"), 365, 0, 36500))
    return rows(con, f"SELECT {group}, {_count(ctx)} AS failures FROM {WORK_ORDERS} "
                    f"WHERE is_failure = 1{cond} GROUP BY {group} ORDER BY failures DESC LIMIT ?",
                params + (n,))


def mtbf(con, ctx, args):
    group = group_column(ctx, METRICS, args.get("group_by"))
    need(ctx, METRICS, "mtbf_days", "failures")
    min_failures = as_int(args.get("min_failures"), 2, 2, 1000)
    n = as_int(args.get("top_n"), 20, 1, 200)
    if group == "assetnum":
        return rows(con, f"SELECT assetnum, failures, mtbf_days FROM {METRICS} WHERE mtbf_days IS NOT NULL "
                        f"AND failures >= ? ORDER BY mtbf_days ASC LIMIT ?", (min_failures, n))
    result = rows(con, f"SELECT {group}, COUNT(*) AS assets, ROUND(AVG(mtbf_days), 1) AS avg_mtbf_days, "
                      f"MIN(mtbf_days) AS min_mtbf_days, MAX(mtbf_days) AS max_mtbf_days FROM {METRICS} "
                      f"WHERE mtbf_days IS NOT NULL AND failures >= ? GROUP BY {group} "
                      f"ORDER BY avg_mtbf_days ASC LIMIT ?", (min_failures, n))
    result["note"] = "avg_mtbf_days is the average of each asset's own MTBF in the group."
    return result


def failures_by_month(con, ctx, args):
    need(ctx, WORK_ORDERS, "is_failure", "reportdate")
    months = as_int(args.get("months"), 24, 1, 600)
    cond, params = ("", ())
    if ctx.as_of:
        cond, params = " AND reportdate >= date(?, ?)", (ctx.as_of, f"-{months} months")
    return rows(con, f"SELECT substr(reportdate, 1, 7) AS month, {_count(ctx)} AS failures FROM {WORK_ORDERS} "
                    f"WHERE is_failure = 1{cond} GROUP BY month ORDER BY month", params, limit=600)


GROUP_PARAM = {"type": "string", "enum": ["assetnum", "assetclass", "manufacturer"],
              "description": "Group by asset, asset class, or manufacturer."}

SKILL = Skill(
    name="reliability",
    description="Failure history and reliability: which assets, asset classes or manufacturers fail most, "
                "failure counts and trends over time, MTBF.",
    instructions="You answer questions about failures and reliability. A failure is a work order with "
                "is_failure = 1. Time windows are measured back from the as_of date.",
    tables=[METRICS, WORK_ORDERS],
    tools=[
        Tool("top_failing", "Rank assets, asset classes or manufacturers by number of failures.",
            {"type": "object", "properties": {
                "group_by": GROUP_PARAM,
                "top_n": {"type": "integer", "description": "How many to return (default 10)."},
                "days": {"type": "integer", "description": "Only failures in the last N days (default 365, "
                                                          "0 = all time)."}}},
            top_failing),
        Tool("mtbf", "Mean time between failures, per asset or averaged per asset class / manufacturer.",
            {"type": "object", "properties": {
                "group_by": GROUP_PARAM,
                "min_failures": {"type": "integer", "description": "Only assets with at least this many "
                                                                  "failures (default 2)."},
                "top_n": {"type": "integer", "description": "How many rows (default 20)."}}},
            mtbf),
        Tool("failures_by_month", "Number of failures per month, for spotting trends.",
            {"type": "object", "properties": {
                "months": {"type": "integer", "description": "How many months back (default 24)."}}},
            failures_by_month),
    ],
)