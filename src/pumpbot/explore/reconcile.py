"""Reconcile pipeline numbers against the Summary sheet (an independent answer key).

Each check in config/reconcile.json pairs a SQL query on the database with where
to find the expected number in the Summary CSV (by its row label, and optionally
its column label), or a number you type in. The script reports MATCH or MISMATCH.

    python run.py reconcile            run the checks
    python run.py reconcile --labels   list the text labels in the Summary sheet, to write checks
"""
import argparse
import json
import re
import sqlite3

import pandas as pd

from pumpbot.explore.summary import connect
from pumpbot.paths import DB_PATH, RAW_DIR, ROOT

CONFIG_PATH = ROOT / "config" / "reconcile.json"
STARTER = {
    "_how_to_use": ("Each check: a SQL query that returns one number, and 'expected' as either a number, or "
                    "{\"row\": \"<label in the Summary sheet>\", \"column\": \"<optional column label>\"}. "
                    "Without 'column', the first number to the right of the row label is used. "
                    "Run 'python run.py reconcile --labels' to see the labels."),
    "summary_file": "MDA Assets Census Analysis(Summary).csv",
    "tolerance_pct": 0.5,
    "checks": [
        {"name": "Total work orders", "sql": "SELECT COUNT(DISTINCT wonum) FROM work_orders_clean",
         "expected": {"row": "FILL IN: label of the total work orders row"}},
        {"name": "Assets with work orders", "sql": "SELECT COUNT(*) FROM asset_metrics",
         "expected": {"row": "FILL IN"}},
        {"name": "Total assets", "sql": "SELECT COUNT(*) FROM assets",
         "expected": {"row": "FILL IN"}},
        {"name": "Failure work orders", "sql": "SELECT COUNT(*) FROM work_orders_clean WHERE is_failure = 1",
         "expected": {"row": "FILL IN"}},
    ],
}


def read_grid(path):
    """The Summary sheet as a plain grid of text cells (no header row assumed)."""
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            grid = pd.read_csv(path, header=None, dtype=str, encoding=encoding, keep_default_na=False,
                               engine="python", on_bad_lines="skip")
            return grid.map(lambda v: str(v).strip())
        except UnicodeDecodeError:
            continue


def to_number(text):
    """'1,234' -> 1234, '$5.2' -> 5.2, '12%' -> 12, '(30)' -> -30. None if not a number."""
    t = str(text).strip().replace(",", "").replace("$", "").replace("%", "")
    if re.fullmatch(r"\(\s*[\d.]+\s*\)", t):
        t = "-" + t.strip("() ")
    try:
        return float(t)
    except ValueError:
        return None


def norm(text):
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def lookup(grid, row_label, column_label=None):
    """Find the expected value by label. Returns (number, where it was found) or (None, reason)."""
    hits = [(r, c) for r in range(grid.shape[0]) for c in range(grid.shape[1])
            if norm(grid.iat[r, c]) == norm(row_label)]
    if not hits:
        return None, f"row label '{row_label}' not found"
    r, c = hits[0]
    if column_label:
        cols = [cc for rr in range(grid.shape[0]) for cc in range(grid.shape[1])
                if norm(grid.iat[rr, cc]) == norm(column_label)]
        if not cols:
            return None, f"column label '{column_label}' not found"
        value = to_number(grid.iat[r, cols[0]])
        return (value, f"found at row {r + 1}, column {cols[0] + 1}") if value is not None else \
            (None, f"no number at row '{row_label}', column '{column_label}'")
    for cc in range(c + 1, grid.shape[1]):
        value = to_number(grid.iat[r, cc])
        if value is not None:
            return value, f"found at row {r + 1}, column {cc + 1}"
    return None, f"no number to the right of '{row_label}'"


def show_labels(grid):
    labels = sorted({v for v in grid.values.ravel() if v and to_number(v) is None})
    print(f"{len(labels)} text labels in the Summary sheet:")
    for label in labels:
        print(f"  {label}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", action="store_true", help="List the text labels in the Summary sheet")
    args = parser.parse_args()

    if not CONFIG_PATH.exists():
        CONFIG_PATH.parent.mkdir(exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(STARTER, indent=2))
        print(f"Created {CONFIG_PATH} with example checks. Fill in the row labels, then run this again.")
        print("Tip: python run.py reconcile --labels")
        return
    config = json.loads(CONFIG_PATH.read_text())
    path = RAW_DIR / config["summary_file"]
    if not path.exists():
        raise SystemExit(f"Summary file not found: {path}")
    grid = read_grid(path)
    if args.labels:
        show_labels(grid)
        return
    if not DB_PATH.exists():
        raise SystemExit(f"{DB_PATH} not found. Run: python run.py refresh")

    con = connect()
    tolerance = float(config.get("tolerance_pct", 0.5))
    results = {"MATCH": 0, "MISMATCH": 0, "SKIPPED": 0}
    print(f"Reconciling against {path.name} (tolerance {tolerance}%)\n")
    for check in config.get("checks", []):
        name = check.get("name", check.get("sql", "?"))
        try:
            actual = con.execute(check["sql"]).fetchone()[0]
        except sqlite3.Error as e:
            print(f"  [SKIPPED]  {name}: SQL error: {e}")
            results["SKIPPED"] += 1
            continue
        expected = check.get("expected")
        if isinstance(expected, dict):
            if "FILL IN" in str(expected.get("row", "")):
                print(f"  [SKIPPED]  {name}: ours = {actual:,}; fill in the Summary row label")
                results["SKIPPED"] += 1
                continue
            expected, where = lookup(grid, expected.get("row", ""), expected.get("column"))
        else:
            expected, where = to_number(expected), "typed in"
        if expected is None or actual is None:
            print(f"  [SKIPPED]  {name}: ours = {actual}; {where}")
            results["SKIPPED"] += 1
            continue
        diff = actual - expected
        diff_pct = 100 * abs(diff) / abs(expected) if expected else (0 if diff == 0 else float("inf"))
        status = "MATCH" if diff_pct <= tolerance else "MISMATCH"
        results[status] += 1
        fmt = lambda x: f"{x:,.0f}" if float(x).is_integer() else f"{x:,.2f}"
        print(f"  [{status:<8}] {name}: ours {fmt(actual)} vs summary {fmt(expected)} "
              f"(diff {'+' if diff >= 0 else '-'}{fmt(abs(diff))}, {diff_pct:.2f}%; {where})")
    print(f"\nDone: {results['MATCH']} match, {results['MISMATCH']} mismatch, {results['SKIPPED']} skipped")
    if results["MISMATCH"]:
        print("A mismatch usually means a different definition (filters, date range, what counts as a failure), "
              "not necessarily an error. Check how the Summary figure was calculated.")


if __name__ == "__main__":
    main()