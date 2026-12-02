"""Step 1: load the exported Google Sheets CSVs into one SQLite database.

Each CSV (one per sheet tab) becomes its own table.
"""
import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent  # project folder, one level up from src/
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "pumps.db"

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


def read_csv_any_encoding(path: Path) -> pd.DataFrame:
    """Try UTF-8 first, then Windows encoding (common when a file was saved from Excel)."""
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            df = pd.read_csv(path, encoding=encoding, low_memory=False)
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


with sqlite3.connect(DB_PATH) as con:
    for filename, table in TABLES.items():
        path = DATA_DIR / filename
        if not path.exists():
            print(f"Skipping {table}: file not found ({filename})")
            continue
        df = load_csv(path)
        df.to_sql(table, con, if_exists="replace", index=False)
        print(f"\n{table}: {len(df)} rows, {len(df.columns)} columns")
        print("  " + ", ".join(df.columns))

print(f"\nSaved to {DB_PATH}")