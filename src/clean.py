"""Step 1b: clean layer. Reads the raw work_orders table and writes work_orders_clean.

- Converts date columns from '10/30/2024  10:37:11 AM' to '2024-10-30 10:37:11',
  a format SQLite can sort and calculate with.
- Adds calculated columns: response_hours, repair_hours, days_late.
- Adds flags is_failure, is_pm, is_open, using the column names and codes you set
  in business_rules in config/schema.json (nothing is hard-coded here).
The raw table is never modified.

    python src/clean.py      (run after ingest.py, before build_schema.py)
"""
import json
import re
import sqlite3

import pandas as pd

from explore import DB_PATH, ROOT

SCHEMA_PATH = ROOT / "config" / "schema.json"

SOURCE_TABLE = "work_orders"
CLEAN_TABLE = "work_orders_clean"
DATE_COLUMNS = ["statusdate", "changedate", "targcompdate", "targstartdate",
                "reportdate", "actstart", "actfinish"]
DATE_FORMATS = ["%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
                "%m/%d/%Y", "%m/%d/%y %I:%M:%S %p", "%m/%d/%y %I:%M %p", "%m/%d/%y %H:%M", "%m/%d/%y",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"]
# Spreadsheet exports sometimes put special spaces before AM/PM; if the file was read with the
# Windows encoding they show up as these character sequences instead.
ODD_SPACES = ["\u00e2\u20ac\u00af", "\u00c2\u00a0", "\u00c2", "\u202f", "\u00a0"]


def shape(value):
    """Show a value's format without its content: '10/30/2024 10:37 AM' -> '99/99/9999 99:99 AA'."""
    text = re.sub(r"[0-9]", "9", str(value))
    text = re.sub(r"[A-Za-z]", "A", text)
    return ascii(text)  # makes invisible characters visible, e.g. \u202f


def parse_dates(series):
    """Try each known format in turn; returns (parsed, number unreadable, example shapes of unreadable)."""
    text = series.astype("string")
    for odd in ODD_SPACES:
        text = text.str.replace(odd, " ", regex=False)
    text = text.str.replace(r"\s+", " ", regex=True).str.strip()
    text = text.mask(text == "")
    parsed = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    for fmt in DATE_FORMATS:
        missing = parsed.isna() & text.notna()
        if not missing.any():
            break
        parsed[missing] = pd.to_datetime(text[missing], format=fmt, errors="coerce")
    bad = parsed.isna() & text.notna()
    examples = sorted({shape(v) for v in text[bad].head(200)})[:3]
    return parsed, int(bad.sum()), examples


def hours_between(start, end):
    return ((end - start).dt.total_seconds() / 3600).round(2)


def load_rules():
    if not SCHEMA_PATH.exists():
        return {}
    return json.loads(SCHEMA_PATH.read_text()).get("business_rules", {})


def add_flags(df, rules):
    """1/0 flags from business_rules. Matching ignores capitals and extra spaces."""
    flags = [("is_failure", "work_type_column", "corrective_work_order_types"),
             ("is_pm", "work_type_column", "preventive_work_order_types"),
             ("is_open", "status_column", "open_statuses")]
    for flag, col_key, values_key in flags:
        col, values = rules.get(col_key), rules.get(values_key)
        if not col or not values:
            print(f"  {flag:<15} skipped: set '{col_key}' and '{values_key}' in business_rules")
            continue
        actual = {c.lower(): c for c in df.columns}.get(str(col).strip().lower())  # ignore capitals
        if actual is None:
            print(f"  {flag:<15} skipped: column '{col}' not found")
            continue
        col = actual
        wanted = {str(v).strip().upper() for v in values}
        df[flag] = df[col].astype("string").str.strip().str.upper().isin(wanted).astype(int)
        print(f"  {flag:<15} {int(df[flag].sum()):>7} rows flagged")


def main():
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql(f'SELECT * FROM "{SOURCE_TABLE}"', con)
    print(f"Read {len(df)} rows from {SOURCE_TABLE}\n")

    dates = {}
    for col in DATE_COLUMNS:
        if col not in df.columns:
            print(f"  {col:<15} not found, skipped")
            continue
        parsed, failed, examples = parse_dates(df[col])
        dates[col] = parsed
        df[col] = parsed.dt.strftime("%Y-%m-%d %H:%M:%S")
        note = f", {failed} could not be read (left blank)" if failed else ""
        print(f"  {col:<15} {parsed.notna().sum():>7} converted{note}")
        if examples:
            print(f"  {'':<15} unreadable values look like: {', '.join(examples)}")

    def add(name, values, warn_negative=True):
        df[name] = values
        negative = int((values < 0).sum())
        if warn_negative and negative:
            print(f"  {name:<15} {negative} rows are negative (check: end before start?)")

    print()
    if {"reportdate", "actstart"} <= dates.keys():
        add("response_hours", hours_between(dates["reportdate"], dates["actstart"]))
    if {"actstart", "actfinish"} <= dates.keys():
        add("repair_hours", hours_between(dates["actstart"], dates["actfinish"]))
    if {"targcompdate", "actfinish"} <= dates.keys():
        add("days_late", (hours_between(dates["targcompdate"], dates["actfinish"]) / 24).round(1),
            warn_negative=False)  # negative just means finished early

    print()
    add_flags(df, load_rules())

    df.to_sql(CLEAN_TABLE, con, if_exists="replace", index=False)
    con.close()
    print(f"\nSaved {CLEAN_TABLE} ({len(df)} rows). Next: python src/build_schema.py")


if __name__ == "__main__":
    main()