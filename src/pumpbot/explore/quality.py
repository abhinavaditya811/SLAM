"""Data quality scorecard: completeness, validity, uniqueness, integrity and consistency.

Compares the raw and cleaned tables so improvements can be backed by numbers.
Prints the report and saves it to reports/quality_report.md. Only column names,
counts and percentages are included, never data values.

    python run.py quality
"""
import json
from datetime import datetime

from pumpbot.explore.summary import connect, get_tables
from pumpbot.paths import DB_PATH, REPORTS_DIR, SCHEMA_PATH
from pumpbot.pipeline.clean import DATE_COLUMNS

RAW = "work_orders"
CLEAN = "work_orders_clean"
ASSETS = "assets"
METRICS = "asset_metrics"
ASSET_KEY = "assetnum"
WORK_ORDER_KEY = "wonum"


def pct(part, whole):
    return f"{100 * part / whole:.1f}%" if whole else "n/a"


def columns(con, table):
    return [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]


def count(con, sql, params=()):
    return con.execute(sql, params).fetchone()[0] or 0


def filled(con, table, col):
    """Rows where the column has a non-blank value."""
    return count(con, f'SELECT COUNT(*) FROM "{table}" WHERE "{col}" IS NOT NULL '
                      f'AND TRIM(CAST("{col}" AS TEXT)) != \'\'')


# ---------- sections ----------

def completeness(con, tables):
    lines = ["## 1. Completeness", "",
             "Share of values present (not blank), per table.", "",
             "| Table | Rows | Columns | Cells filled | Columns ≥80% filled | 20–80% | <20% |",
             "|---|---|---|---|---|---|---|"]
    detail = []
    for t in tables:
        rows, cols = count(con, f'SELECT COUNT(*) FROM "{t}"'), columns(con, t)
        fills = {c: filled(con, t, c) for c in cols}
        rates = [fills[c] / rows if rows else 0 for c in cols]
        lines.append(f"| {t} | {rows:,} | {len(cols)} | {pct(sum(fills.values()), rows * len(cols))} | "
                     f"{sum(r >= 0.8 for r in rates)} | {sum(0.2 <= r < 0.8 for r in rates)} | "
                     f"{sum(r < 0.2 for r in rates)} |")
        detail += [f"\n### {t}", "", "| Column | Filled |", "|---|---|"]
        detail += [f"| {c} | {pct(fills[c], rows)} |" for c in sorted(cols, key=lambda c: fills[c])]
    return lines, detail


def validity(con, tables):
    lines = ["## 2. Validity", ""]
    if RAW in tables and CLEAN in tables:
        raw_cols, clean_cols = set(columns(con, RAW)), set(columns(con, CLEAN))
        lines += ["Dates are stored as text in the raw export and can't be used for date math until converted.", "",
                  "| Date column | Filled in raw | Usable after cleaning | Conversion success |",
                  "|---|---|---|---|"]
        rows = count(con, f'SELECT COUNT(*) FROM "{RAW}"')
        for col in DATE_COLUMNS:
            if col in raw_cols and col in clean_cols:
                raw_n, clean_n = filled(con, RAW, col), filled(con, CLEAN, col)
                lines.append(f"| {col} | {pct(raw_n, rows)} | {pct(clean_n, rows)} | {pct(clean_n, raw_n)} |")
        lines.append("")
        checks = [("response_hours", "Work started before it was reported"),
                  ("repair_hours", "Work finished before it started")]
        found = [(c, d) for c, d in checks if c in clean_cols]
        if found:
            lines += ["| Check | Rows affected | Share of rows with a value |", "|---|---|---|"]
            for col, desc in found:
                bad, total = count(con, f'SELECT COUNT(*) FROM "{CLEAN}" WHERE "{col}" < 0'), filled(con, CLEAN, col)
                lines.append(f"| {desc} ({col} < 0) | {bad:,} | {pct(bad, total)} |")
    else:
        lines.append("Run clean first to compare raw and cleaned tables.")
    return lines


def uniqueness(con, tables):
    lines = ["## 3. Uniqueness", "", "| Key | Rows | Distinct | Duplicates |", "|---|---|---|---|"]
    for table, key in ((CLEAN if CLEAN in tables else RAW, WORK_ORDER_KEY), (ASSETS, ASSET_KEY)):
        if table in tables and key in columns(con, table):
            n = filled(con, table, key)
            d = count(con, f'SELECT COUNT(DISTINCT "{key}") FROM "{table}"')
            lines.append(f"| {table}.{key} | {n:,} | {d:,} | {n - d:,} ({pct(n - d, n)}) |")
    return lines


def integrity(con, tables):
    lines = ["## 4. Referential integrity", "",
             "Do values that point to another table actually exist there?", "",
             "| Link | Distinct values | Missing from target | Rows affected |", "|---|---|---|---|"]
    links = []
    if SCHEMA_PATH.exists():
        rel = json.loads(SCHEMA_PATH.read_text()).get("relations", [])
        links = [(r["from"], r["to"]) for r in rel if r.get("confirmed") and not r.get("rejected")]
    if not links and CLEAN in tables and ASSETS in tables:
        links = [(f"{CLEAN}.{ASSET_KEY}", f"{ASSETS}.{ASSET_KEY}")]
    for frm, to in links:
        (ta, ca), (tb, cb) = frm.split(".", 1), to.split(".", 1)
        if ta not in tables or tb not in tables:
            continue
        sub = f'SELECT "{cb}" FROM "{tb}" WHERE "{cb}" IS NOT NULL'
        distinct = count(con, f'SELECT COUNT(DISTINCT "{ca}") FROM "{ta}"')
        missing = count(con, f'SELECT COUNT(DISTINCT "{ca}") FROM "{ta}" WHERE "{ca}" NOT IN ({sub})')
        rows_bad = count(con, f'SELECT COUNT(*) FROM "{ta}" WHERE "{ca}" IS NOT NULL AND "{ca}" NOT IN ({sub})')
        lines.append(f"| {frm} → {to} | {distinct:,} | {missing:,} ({pct(missing, distinct)}) | {rows_bad:,} |")
    if len(lines) == 6:
        lines.append("| (no confirmed links) | | | |")
    return lines


def consistency(con, tables):
    lines = ["## 5. Consistency between tables", "",
             f"For columns in both {CLEAN} and {ASSETS}, how often a work order agrees with its asset record "
             "(ignoring capitals and spaces; rows where either side is blank are left out).", "",
             "| Column | Rows compared | Agree |", "|---|---|---|"]
    if CLEAN not in tables or ASSETS not in tables:
        return lines[:2] + ["Needs both tables."]
    shared = (set(columns(con, CLEAN)) & set(columns(con, ASSETS))) - {ASSET_KEY}
    for col in sorted(shared):
        norm = lambda x: f"UPPER(TRIM(CAST({x} AS TEXT)))"
        base = (f'FROM "{CLEAN}" w JOIN (SELECT "{ASSET_KEY}" k, MIN("{col}") v FROM "{ASSETS}" '
                f'GROUP BY "{ASSET_KEY}") a ON w."{ASSET_KEY}" = a.k '
                f'WHERE w."{col}" IS NOT NULL AND a.v IS NOT NULL '
                f'AND TRIM(CAST(w."{col}" AS TEXT)) != \'\' AND TRIM(CAST(a.v AS TEXT)) != \'\'')
        compared = count(con, f"SELECT COUNT(*) {base}")
        agree = count(con, f'SELECT COUNT(*) {base} AND {norm(f"w.{chr(34)}{col}{chr(34)}")} = {norm("a.v")}')
        lines.append(f"| {col} | {compared:,} | {pct(agree, compared)} |")
    return lines


def derived(con, tables):
    lines = ["## 6. Derived fields", ""]
    if CLEAN in tables:
        cols, rows = set(columns(con, CLEAN)), count(con, f'SELECT COUNT(*) FROM "{CLEAN}"')
        if {"is_failure", "is_pm"} <= cols:
            f = count(con, f'SELECT COUNT(*) FROM "{CLEAN}" WHERE is_failure = 1')
            p = count(con, f'SELECT COUNT(*) FROM "{CLEAN}" WHERE is_pm = 1')
            lines += [f"Work orders classified: {pct(f + p, rows)} "
                      f"(failures {pct(f, rows)}, preventive {pct(p, rows)}, other {pct(rows - f - p, rows)})", ""]
        else:
            lines += ["Failure/PM flags not created yet: fill in the work type rules and run clean.", ""]
    if METRICS in tables:
        n, cols = count(con, f'SELECT COUNT(*) FROM "{METRICS}"'), set(columns(con, METRICS))
        lines += [f"| Asset metric | Assets with a value (of {n:,}) |", "|---|---|"]
        for col, label in (("last_failure", "At least one failure"), ("mtbf_days", "MTBF (2+ failures)"),
                           ("pm_interval_days", "PM interval (2+ PMs)"), ("next_pm_due", "Next PM due date")):
            if col in cols:
                lines.append(f"| {label} | {pct(filled(con, METRICS, col), n)} |")
    return lines


def main():
    if not DB_PATH.exists():
        raise SystemExit(f"{DB_PATH} not found. Run: python run.py refresh")
    con = connect()
    tables = get_tables(con)
    comp, detail = completeness(con, tables)
    report = ["# Data quality report", "", f"Generated {datetime.now():%Y-%m-%d %H:%M}.", "",
              *comp, "", *validity(con, tables), "", *uniqueness(con, tables), "", *integrity(con, tables), "",
              *consistency(con, tables), "", *derived(con, tables), "",
              "## Appendix: fill rate of every column (least filled first)", *detail]
    text = "\n".join(report)
    print(text[:text.index("## Appendix")].rstrip())
    REPORTS_DIR.mkdir(exist_ok=True)
    path = REPORTS_DIR / "quality_report.md"
    path.write_text(text)
    print(f"\nFull report, including every column's fill rate: {path}")


if __name__ == "__main__":
    main()