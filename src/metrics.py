"""Step 1c: asset metrics layer. One row per asset in a new table, asset_metrics.

Reads work_orders_clean (run clean.py first, with the work type rules filled in)
and summarizes each asset's failure and PM history. Everything is measured from
'as_of', the latest reportdate in the data, not from today.

    python src/metrics.py      (run after clean.py, before build_schema.py)
"""
import sqlite3

import pandas as pd

from explore import DB_PATH

SOURCE_TABLE = "work_orders_clean"
METRICS_TABLE = "asset_metrics"
ASSET_COLUMN = "assetnum"         # identifies the asset on each work order
WORK_ORDER_COLUMN = "wonum"       # identifies the work order (used to avoid double counting)
DATE_COLUMN = "reportdate"        # when each work order was raised
ATTRIBUTE_COLUMNS = ["assetclass", "manufacturer"]  # copied over if present


def intervals(dates):
    """Days between consecutive events. Several events on the same day count as one."""
    days = pd.Series(sorted(set(dates.dt.normalize())))
    return days.diff().dt.days.dropna()


def summarize(group, as_of):
    fail = group.loc[group["is_failure"] == 1, DATE_COLUMN].dropna()
    pm = group.loc[group["is_pm"] == 1, DATE_COLUMN].dropna()
    row = {"work_orders": len(group), "failures": len(fail),
           "failures_last_365_days": int((fail > as_of - pd.Timedelta(days=365)).sum()),
           "first_failure": fail.min(), "last_failure": fail.max(),
           "mtbf_days": None, "days_since_last_failure": None, "failure_due_ratio": None,
           "pms": len(pm), "last_pm": pm.max(), "pm_interval_days": None,
           "next_pm_due": None, "days_until_pm_due": None}

    if len(fail):
        row["days_since_last_failure"] = (as_of - fail.max()).days
        gaps = intervals(fail)
        if len(gaps) and gaps.mean() > 0:
            row["mtbf_days"] = round(gaps.mean(), 1)
            row["failure_due_ratio"] = round(row["days_since_last_failure"] / gaps.mean(), 2)

    if len(pm):
        gaps = intervals(pm)
        if len(gaps) and gaps.median() > 0:
            row["pm_interval_days"] = round(gaps.median(), 1)
            due = pm.max() + pd.Timedelta(days=gaps.median())
            row["next_pm_due"] = due
            row["days_until_pm_due"] = (due - as_of).days

    if "repair_hours" in group:
        repairs = group.loc[(group["is_failure"] == 1) & (group["repair_hours"] >= 0), "repair_hours"]
        row["avg_repair_hours"] = round(repairs.mean(), 1) if len(repairs) else None

    for col in ATTRIBUTE_COLUMNS:
        if col in group:
            common = group[col].dropna().mode()
            row[col] = common.iloc[0] if len(common) else None
    return pd.Series(row)


def main():
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql(f'SELECT * FROM "{SOURCE_TABLE}"', con)

    missing = [c for c in (ASSET_COLUMN, DATE_COLUMN, "is_failure", "is_pm") if c not in df.columns]
    if missing:
        raise SystemExit(f"Missing columns in {SOURCE_TABLE}: {', '.join(missing)}. If is_failure/is_pm are "
                         "missing, fill in the work type rules in schema.json and re-run clean.py.")

    df[DATE_COLUMN] = pd.to_datetime(df[DATE_COLUMN], errors="coerce")
    if WORK_ORDER_COLUMN in df.columns:
        df = df.drop_duplicates(WORK_ORDER_COLUMN)
    df = df.dropna(subset=[ASSET_COLUMN])
    as_of = df[DATE_COLUMN].max()

    metrics = df.groupby(ASSET_COLUMN).apply(summarize, as_of=as_of, include_groups=False).reset_index()
    for col in ("first_failure", "last_failure", "last_pm", "next_pm_due"):
        metrics[col] = pd.to_datetime(metrics[col]).dt.strftime("%Y-%m-%d")
    metrics["as_of"] = as_of.strftime("%Y-%m-%d")

    metrics.to_sql(METRICS_TABLE, con, if_exists="replace", index=False)
    con.close()

    print(f"Saved {METRICS_TABLE}: {len(metrics)} assets, measured as of {as_of:%Y-%m-%d}")
    print(f"  {metrics['failures'].gt(0).sum()} assets have failures, "
          f"{metrics['mtbf_days'].notna().sum()} have enough (2+) for an MTBF")
    print(f"  {metrics['pms'].gt(0).sum()} assets have PMs, "
          f"{metrics['pm_interval_days'].notna().sum()} have enough (2+) for a PM interval")
    print("Next: python src/build_schema.py")


if __name__ == "__main__":
    main()