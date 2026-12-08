"""Load the exported Google Sheets CSVs (from data/raw/) into one SQLite database.

Each CSV (one per sheet tab) becomes its own table.

    python run.py ingest
"""
import csv
import re
import sqlite3
from pathlib import Path

import pandas as pd

from pumpbot.paths import DATA_DIR, DB_PATH, RAW_DIR

PREFIX = "MDA Assets Census Analysis"
# CSV file (sheet name in brackets) -> table name in the database
TABLES = {
    f"{PREFIX}(MDA WorkorderData).csv": "work_orders",
    f"{PREFIX}(MDA Asset List).csv": "assets",
    f"{PREFIX}(AssetClass).csv": "asset_classes",
    # Calculated/summary sheets: off for now, the bot should compute these from the raw tables
    # f"{PREFIX}(Cost Analysis).csv": "cost_analysis",
    # f"{PREFIX}(Summary).csv": "summary",
}


def clean_column(name) -> str:
    """'Asset ID (Tag)' -> 'asset_id_tag'"""
    return re.sub(r"[^0-9a-z]+", "_", str(name).strip().lower()).strip("_")


def read_uneven_csv(path: Path, encoding: str) -> pd.DataFrame:
    """Read a CSV whose rows don't all have the same number of values.

    Rows whose extra values are empty (trailing commas) are trimmed and kept.
    Rows with real extra values are skipped and reported, since there's no safe way
    to tell which value belongs in which column.
    """
    trimmed, skipped = 0, []

    def fix(fields):
        nonlocal trimmed
        width = fix.width
        if all(not str(f).strip() for f in fields[width:]):
            trimmed += 1
            return fields[:width]
        skipped.append(fields)
        return None

    with open(path, encoding=encoding, newline="") as f:
        fix.width = len(next(csv.reader(f)))  # number of columns in the header
    df = pd.read_csv(path, encoding=encoding, engine="python", on_bad_lines=fix)
    if trimmed:
        print(f"  ({path.name}: {trimmed} rows had extra empty values at the end; trimmed and kept)")
    if skipped:
        print(f"  ({path.name}: {len(skipped)} rows had more values than columns and were SKIPPED. "
              f"Check the CSV for unquoted commas in text.)")
    return df


def read_csv_any_encoding(path: Path) -> pd.DataFrame:
    """Try UTF-8 first, then Windows encoding (common when a file was saved from Excel)."""
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            try:
                df = pd.read_csv(path, encoding=encoding, low_memory=False)
            except pd.errors.ParserError:
                df = read_uneven_csv(path, encoding)
            if encoding != "utf-8-sig":
                print(f"  (read {path.name} as {encoding})")
            return df
        except UnicodeDecodeError:
            continue


def load_csv(path: Path) -> pd.DataFrame:
    df = read_csv_any_encoding(path)
    df = df.dropna(how="all").dropna(axis=1, how="all")  # blank rows/columns from the export
    df.columns = [clean_column(c) for c in df.columns]
    return df


def main():
    with sqlite3.connect(DB_PATH) as con:
        for filename, table in TABLES.items():
            path = RAW_DIR / filename
            if not path.exists() and (DATA_DIR / filename).exists():
                path = DATA_DIR / filename  # older layout: CSVs directly in data/
            if not path.exists():
                print(f"Skipping {table}: file not found in data/raw/ ({filename})")
                continue
            df = load_csv(path)
            df.to_sql(table, con, if_exists="replace", index=False)
            print(f"\n{table}: {len(df)} rows, {len(df.columns)} columns")
            print("  " + ", ".join(df.columns))

    print(f"\nSaved to {DB_PATH}. Next: python run.py clean")


if __name__ == "__main__":
    main()