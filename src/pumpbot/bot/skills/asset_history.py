"""Everything about one asset."""
from pumpbot.bot.skills import ASSET, METRICS, WORK_ORDERS, Skill, Tool, as_int, need, pick, rows

ASSET_PARAM = {"type": "string", "description": "The asset number."}


def asset_summary(con, ctx, args):
    need(ctx, METRICS, ASSET)
    asset = str(args.get("assetnum", "")).strip()
    if not asset:
        raise ValueError("Give an assetnum.")
    cols = sorted(ctx.allowed[METRICS])
    result = rows(con, f"SELECT {', '.join(cols)} FROM {METRICS} WHERE UPPER(TRIM({ASSET})) = UPPER(?)", (asset,))
    if not result["rows"]:
        result["note"] = f"No asset found with number {asset}."
    return result


def recent_work_orders(con, ctx, args):
    need(ctx, WORK_ORDERS, ASSET, "reportdate")
    asset = str(args.get("assetnum", "")).strip()
    if not asset:
        raise ValueError("Give an assetnum.")
    n = as_int(args.get("top_n"), 10, 1, 100)
    cols = pick(ctx, WORK_ORDERS, ["wonum", "worktype", "status", "reportdate", "actfinish", "repair_hours",
                                  "is_failure", "is_pm", "description"])
    cond = " AND is_failure = 1" if args.get("failures_only") in (True, "true", "True") else ""
    return rows(con, f"SELECT {', '.join(cols)} FROM {WORK_ORDERS} WHERE UPPER(TRIM({ASSET})) = UPPER(?){cond} "
                    f"ORDER BY reportdate DESC LIMIT ?", (asset, n))


SKILL = Skill(
    name="asset_history",
    description="Everything about one specific asset (identified by its asset number): its metrics, "
                "failure and PM history, and recent work orders.",
    instructions="You answer questions about a single asset. Start with asset_summary, then use "
                "recent_work_orders if the question needs individual jobs.",
    tables=[METRICS, WORK_ORDERS],
    tools=[
        Tool("asset_summary", "All metrics for one asset: failures, MTBF, last PM, next PM due, and more.",
            {"type": "object", "properties": {"assetnum": ASSET_PARAM}, "required": ["assetnum"]},
            asset_summary),
        Tool("recent_work_orders", "The most recent work orders for one asset.",
            {"type": "object", "properties": {
                "assetnum": ASSET_PARAM,
                "top_n": {"type": "integer", "description": "How many (default 10)."},
                "failures_only": {"type": "boolean", "description": "Only failures (default false)."}},
            "required": ["assetnum"]},
            recent_work_orders),
    ],
)