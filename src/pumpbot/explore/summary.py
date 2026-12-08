"""Look inside the database: every table and column, and possible links between tables.

    python run.py explore          (add --safe to mask example values)
"""
import argparse
import re
import sqlite3

from pumpbot.paths import DB_PATH


def connect():
    return sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)  # read-only


def get_tables(con):
    return [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]


def table_stats(con, table):
    """Row count, plus filled / distinct / example value for every column."""
    rows = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    columns = []
    for c in [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]:
        distinct, filled = con.execute(f'SELECT COUNT(DISTINCT "{c}"), COUNT("{c}") FROM "{table}"').fetchone()
        sample = con.execute(f'SELECT "{c}" FROM "{table}" WHERE "{c}" IS NOT NULL LIMIT 1').fetchone()
        columns.append({"name": c, "filled": filled, "distinct": distinct, "sample": sample[0] if sample else None})
    return {"rows": rows, "columns": columns}


def find_links(con, stats):
    """Columns with the same name in two tables, and how many values match."""
    tables = list(stats)
    links = []
    for i, a in enumerate(tables):
        for b in tables[i + 1:]:
            shared = {c["name"] for c in stats[a]["columns"]} & {c["name"] for c in stats[b]["columns"]}
            for c in sorted(shared):
                matches = con.execute(
                    f'SELECT COUNT(DISTINCT "{c}") FROM "{a}" WHERE "{c}" IN (SELECT "{c}" FROM "{b}")').fetchone()[0]
                links.append({"a": a, "b": b, "column": c, "matches": matches})
    return links


def mask(value):
    """Show the shape of a value without the value: 'P-101' -> 'A-999', 'Seal leak' -> 'Aaaa aaaa'."""
    if value is None:
        return "-"
    text = re.sub(r"[0-9]", "9", str(value))
    text = re.sub(r"[A-Z]", "A", text)
    text = re.sub(r"[a-z]", "a", text)
    return text if len(text) <= 25 else text[:25] + "..."


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--safe", action="store_true", help="Mask example values so the output is safe to share")
    safe = parser.parse_args().safe

    con = connect()
    stats = {t: table_stats(con, t) for t in get_tables(con)}
    for t, s in stats.items():
        print(f"\n=== {t} ({s['rows']} rows) ===")
        for c in s["columns"]:
            print(f"  {c['name']:<30} filled {c['filled']:>6}/{s['rows']:<6} "
                f"distinct {c['distinct']:>6}   e.g. {mask(c['sample']) if safe else c['sample']}")
    print("\n=== Possible links between tables ===")
    for link in find_links(con, stats):
        print(f"  {link['a']}.{link['column']} <-> {link['b']}.{link['column']}: {link['matches']} matching values")


if __name__ == "__main__":
    main()