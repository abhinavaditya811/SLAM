"""Draft the metadata layer (config/schema.json) from the database.

Fills in the facts automatically. You fill in the descriptions and business rules.
Safe to re-run: descriptions and choices you've already written are kept.

    python run.py schema
"""
import json
import re

from pumpbot.explore.summary import connect, find_links, get_tables, table_stats
from pumpbot.paths import SCHEMA_PATH
CATEGORY_MAX = 25
RULES_TEMPLATE = {
    "pump_asset_classes": [],
    "work_type_column": "",
    "corrective_work_order_types": [],
    "preventive_work_order_types": [],
    "status_column": "",
    "open_statuses": [],
    "notes": [],
}
# Columns added by clean.py get these descriptions unless you write your own
CALCULATED = {
    "response_hours": "Hours from reportdate to actstart (how long until work began)",
    "repair_hours": "Hours from actstart to actfinish (how long the work took)",
    "days_late": "Days actfinish was after targcompdate; negative means finished early",
    "is_failure": "1 if this is unplanned corrective work (a failure), else 0",
    "is_pm": "1 if this is planned preventive maintenance, else 0",
    "is_open": "1 if the work order is still open, else 0",
    # asset_metrics (metrics.py), one row per asset, all measured from as_of
    "work_orders": "Number of work orders for this asset",
    "failures": "Number of failure (corrective) work orders",
    "failures_last_365_days": "Failures in the 365 days before as_of",
    "first_failure": "Date of the first failure",
    "last_failure": "Date of the most recent failure",
    "mtbf_days": "Mean days between failures (needs 2+ failures)",
    "days_since_last_failure": "Days from the last failure to as_of",
    "failure_due_ratio": "days_since_last_failure / mtbf_days. Near or above 1 = at or past its usual failure interval",
    "pms": "Number of preventive maintenance work orders",
    "last_pm": "Date of the most recent PM",
    "pm_interval_days": "Typical (median) days between PMs",
    "next_pm_due": "Estimated next PM date: last_pm + pm_interval_days",
    "days_until_pm_due": "Days from as_of to next_pm_due; negative = overdue",
    "avg_repair_hours": "Average repair_hours for this asset's failures",
    "as_of": "The date all metrics are measured from (latest reportdate in the data)",
}
DATE_PATTERN = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}|^\d{1,2}/\d{1,2}/\d{2,4}")


def guess_kind(con, table, col):
    """Rough guess at what a column holds, to help you write descriptions."""
    if col["filled"] == 0:
        return "empty"
    samples = [r[0] for r in con.execute(
        f'SELECT "{col["name"]}" FROM "{table}" WHERE "{col["name"]}" IS NOT NULL LIMIT 20')]
    texts = [str(v) for v in samples]
    if all(DATE_PATTERN.match(t) for t in texts):
        return "date"
    if col["distinct"] <= CATEGORY_MAX:
        return "category"
    if all(isinstance(v, (int, float)) for v in samples):
        return "id" if col["distinct"] == col["filled"] else "number"
    if sum(len(t) for t in texts) / len(texts) > 30:
        return "free_text"
    return "id" if col["distinct"] == col["filled"] else "code_or_name"


def links_by_values(con, stats, kinds):
    """Find links between columns with DIFFERENT names whose values overlap (e.g. asset_id_tag -> asset_id)."""
    candidates = [(t, c["name"], c["distinct"]) for t, s in stats.items() for c in s["columns"]
                  if kinds[t][c["name"]] in ("id", "code_or_name", "category") and c["distinct"] >= 5]
    links = []
    for i, (ta, ca, da) in enumerate(candidates):
        for tb, cb, db in candidates[i + 1:]:
            if ta == tb or ca == cb:
                continue
            # Try both directions: at least half of the 'from' column's values must exist in the 'to' column
            for (t1, c1, d1), (t2, c2) in (((ta, ca, da), (tb, cb)), ((tb, cb, db), (ta, ca))):
                matches = con.execute(
                    f'SELECT COUNT(DISTINCT "{c1}") FROM "{t1}" WHERE "{c1}" IN (SELECT "{c2}" FROM "{t2}")').fetchone()[0]
                if matches >= 0.5 * d1:
                    links.append({"a": t1, "a_col": c1, "b": t2, "b_col": c2, "matches": matches})
                    break
    return links


def build():
    con = connect()
    stats = {t: table_stats(con, t) for t in get_tables(con)}
    kinds = {t: {c["name"]: guess_kind(con, t, c) for c in s["columns"]} for t, s in stats.items()}

    old = json.loads(SCHEMA_PATH.read_text()) if SCHEMA_PATH.exists() else {}
    old_tables = old.get("tables", {})

    tables = {}
    for t, s in stats.items():
        old_t = old_tables.get(t, {})
        # A new cleaned table starts with the descriptions you wrote for its source table
        source_t = old_tables.get(t[:-len("_clean")], {}) if t.endswith("_clean") and t not in old_tables else {}
        if source_t:
            old_t = {"description": source_t.get("description", ""), "columns": source_t.get("columns", {})}
        columns = {}
        for c in s["columns"]:
            old_c = old_t.get("columns", {}).get(c["name"], {})
            kind = kinds[t][c["name"]]
            entry = {
                "description": old_c.get("description") or CALCULATED.get(c["name"], ""),
                "use": old_c.get("use", kind != "empty" and c["filled"] / max(s["rows"], 1) >= 0.2),
                "kind": kind,
                "filled_pct": round(100 * c["filled"] / max(s["rows"], 1)),
                "distinct": c["distinct"],
            }
            if kind == "category":
                entry["values"] = [r[0] for r in con.execute(
                    f'SELECT "{c["name"]}", COUNT(*) n FROM "{t}" WHERE "{c["name"]}" IS NOT NULL '
                    f'GROUP BY 1 ORDER BY n DESC')]
            columns[c["name"]] = entry
        tables[t] = {"description": old_t.get("description", ""), "use": old_t.get("use", True),
                     "rows": s["rows"], "columns": columns}

    old_rel = {(r["from"], r["to"]): r for r in old.get("relations", [])}
    relations = []
    # Only look for links between tables in use, and never between a table and its own cleaned copy
    in_use = {t: s for t, s in stats.items() if tables[t]["use"]}
    def clean_pair(a, b):
        return a == f"{b}_clean" or b == f"{a}_clean"
    found = [(f"{l['a']}.{l['column']}", f"{l['b']}.{l['column']}", l["matches"], "same column name")
             for l in find_links(con, in_use) if not clean_pair(l["a"], l["b"])]
    found += [(f"{l['a']}.{l['a_col']}", f"{l['b']}.{l['b_col']}", l["matches"], "matching values")
              for l in links_by_values(con, in_use, kinds) if not clean_pair(l["a"], l["b"])]
    def unique(ref):
        t, c = ref.split(".", 1)
        col = next(x for x in stats[t]["columns"] if x["name"] == c)
        return col["filled"] > 0 and col["distinct"] == col["filled"]
    # Point each link at the side with unique values (e.g. work orders -> asset list)
    found = [(to, frm, m, how) if unique(frm) and not unique(to) else (frm, to, m, how)
             for frm, to, m, how in found]
    for frm, to, matches, how in found:
        prev = old_rel.pop((frm, to), {})
        t, c = frm.split(".", 1)
        total = next(col["distinct"] for col in stats[t]["columns"] if col["name"] == c)
        relations.append({"from": frm, "to": to,
                          "matching_values": f"{matches} of {total} ({round(100 * matches / total) if total else 0}%)",
                          "found_by": how,
                          "confirmed": prev.get("confirmed", False), "rejected": prev.get("rejected", False),
                          "description": prev.get("description", "")})
    relations += [r for r in old_rel.values() if r.get("found_by") == "added by hand"]  # keep manual ones

    schema = {
        "_how_to_use": ("Fill in every empty 'description'. Set 'use' to false for tables or columns the bot "
                        "should ignore. Set 'confirmed' to true for relations that are real, or 'rejected' to true for ones "
                        "that aren't (they stay rejected on re-runs). Add missing relations "
                        "with \"found_by\": \"added by hand\". Fill in business_rules."),
        "tables": tables,
        "relations": relations,
        "business_rules": {**RULES_TEMPLATE, **old.get("business_rules", {})},
    }
    SCHEMA_PATH.parent.mkdir(exist_ok=True)
    SCHEMA_PATH.write_text(json.dumps(schema, indent=2, ensure_ascii=False, default=str))
    return schema


def main():
    schema = build()
    blanks = sum(1 for t in schema["tables"].values() for c in t["columns"].values() if c["use"] and not c["description"])
    blanks += sum(1 for t in schema["tables"].values() if t["use"] and not t["description"])
    unconfirmed = sum(1 for r in schema["relations"] if not r["confirmed"] and not r.get("rejected"))
    print(f"Wrote {SCHEMA_PATH}")
    print(f"  {len(schema['tables'])} tables, {len(schema['relations'])} possible relations")
    print(f"  To do: {blanks} descriptions to write, {unconfirmed} relations to confirm, business_rules to fill in")


if __name__ == "__main__":
    main()