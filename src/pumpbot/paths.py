"""Every file and folder location in one place."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # the project folder
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"                   # CSV exports go here
DB_PATH = DATA_DIR / "pumps.db"
SCHEMA_PATH = ROOT / "config" / "schema.json"
REPORTS_DIR = ROOT / "reports"