"""Check config/schema.json against the actual data.

    python run.py check

Prints FAIL for things that are wrong, WARN for things worth a look, and OK otherwise.
"""
import json
import sys

from pumpbot.explore.summary import connect, get_tables
from pumpbot.paths import SCHEMA_PATH
from pumpbot.schema.build import DATE_PATTERN

problems = {"FAIL": 0, "WARN": 0}


def report(level, message):
    if level in problems:
        problems[level] += 1
    print(f"  [{level}] {message}")


def db_columns(con, table):
    return [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]


def check_structure(con, schema):
    """Does the schema describe the tables and columns that are really in the database?"""
    print("\n1. Schema matches the database")
    db_tables = set(get_tables(con))
    for t in sorted(set(schema["tables"]) - db_tables):
        report("FAIL", f"table '{t}' is in the schema but not the database")
    for t in sorted(db_tables - set(schema["tables"])):
        report("WARN", f"table '{t}' is in the database but not the schema (re-run: python run.py schema)")
    for t in sorted(db_tables & set(schema["tables"])):
        in_schema, in_db = set(schema["tables"][t]["columns"]), set(db_columns(con, t))
        for c in sorted(in_schema - in_db):
            report("FAIL", f"{t}.{c} is in the schema but not the database")
        for c in sorted(in_db - in_schema):
            report("WARN", f"{t}.{c} is in the database but not the schema (re-run: python run.py schema)")
    if not problems["FAIL"] and not problems["WARN"]:
        report("OK", "every table and column matches")


def check_descriptions(schema):
    """Has everything the bot will use been described?"""
    print("\n2. Descriptions filled in")
    missing = []
    for t, info in schema["tables"].items():
        if not info.get("use", True):
            continue
        if not info.get("description"):
            missing.append(t)
        missing += [f"{t}.{c}" for c, ci in info["columns"].items() if ci.get("use") and not ci.get("description")]
    if missing:
        report("WARN", f"{len(missing)} missing: {', '.join(missing[:10])}{' ...' if len(missing) > 10 else ''}")
    else:
        report("OK", "all tables and columns in use are described")


def check_relations(con, schema):
    """Do the links actually hold up in the data?"""
    print("\n3. Relations hold up in the data")
    for r in schema["relations"]:
        if r.get("rejected"):
            continue  # you've marked it as not a real link
        (ta, ca), (tb, cb) = r["from"].split(".", 1), r["to"].split(".", 1)
        label = f"{r['from']} -> {r['to']}"
        if ca not in db_columns(con, ta) or cb not in db_columns(con, tb):
            report("FAIL", f"{label}: a column doesn't exist")
            continue
        if not r.get("confirmed"):
            report("WARN", f"{label}: not confirmed yet")

        values, orphans = con.execute(
            f'SELECT COUNT(DISTINCT "{ca}"), COUNT(DISTINCT CASE WHEN "{ca}" NOT IN '
            f'(SELECT "{cb}" FROM "{tb}" WHERE "{cb}" IS NOT NULL) THEN "{ca}" END) FROM "{ta}"').fetchone()
        pct = 100 * orphans / values if values else 0
        level = "FAIL" if pct > 50 else "WARN" if pct > 5 else "OK"
        report(level, f"{label}: {orphans} of {values} values ({pct:.0f}%) have no match in {tb}")

        def is_unique(t, c):
            filled, distinct = con.execute(f'SELECT COUNT("{c}"), COUNT(DISTINCT "{c}") FROM "{t}"').fetchone()
            return filled == distinct
        if not is_unique(tb, cb):
            hint = " (try reversing it: the 'from' side is unique)" if is_unique(ta, ca) else ""
            report("WARN", f"{label}: {tb}.{cb} has repeated values, so joining on it will duplicate rows{hint}")


def check_rules(con, schema):
    """Do the business rule values actually appear in the data?"""
    print("\n4. Business rules match real values")
    rules = schema.get("business_rules", {})
    for rule, values in rules.items():
        if rule.endswith("_column") and values:
            found = [t for t in get_tables(con)
                     if str(values).strip().lower() in [c.lower() for c in db_columns(con, t)]]
            report("OK" if found else "FAIL",
                   f"{rule}: column '{values}' " + (f"found in {', '.join(found)}" if found else "doesn't exist"))
            continue
        if rule == "notes" or not isinstance(values, list):
            continue
        if not values:
            report("WARN", f"'{rule}' is empty")
            continue
        for v in values:
            found = [f"{t}.{c}" for t in get_tables(con) for c in db_columns(con, t)
                     if con.execute(f'SELECT 1 FROM "{t}" WHERE UPPER(TRIM("{c}")) = UPPER(TRIM(?)) LIMIT 1',
                                    (v,)).fetchone()]
            if found:
                report("OK", f"{rule}: '{v}' found in {', '.join(found)}")
            else:
                report("FAIL", f"{rule}: '{v}' doesn't appear anywhere (check spelling)")


def check_dates(con, schema):
    """Are date columns consistently formatted?"""
    print("\n5. Date columns")
    for t, info in schema["tables"].items():
        for c, ci in info["columns"].items():
            if ci.get("kind") != "date" or c not in db_columns(con, t):
                continue
            values = [r[0] for r in con.execute(f'SELECT "{c}" FROM "{t}" WHERE "{c}" IS NOT NULL')]
            bad = sum(1 for v in values if not DATE_PATTERN.match(str(v)))
            report("WARN" if bad else "OK", f"{t}.{c}: {bad} of {len(values)} values aren't recognizable dates")


def main():
    if not SCHEMA_PATH.exists():
        sys.exit(f"{SCHEMA_PATH} not found. Run: python run.py schema")
    schema = json.loads(SCHEMA_PATH.read_text())
    con = connect()
    check_structure(con, schema)
    check_descriptions(schema)
    check_relations(con, schema)
    check_rules(con, schema)
    check_dates(con, schema)
    print(f"\nDone: {problems['FAIL']} failures, {problems['WARN']} warnings")
    print("What each message means: docs/schema_guide.md")
    sys.exit(1 if problems["FAIL"] else 0)


if __name__ == "__main__":
    main()