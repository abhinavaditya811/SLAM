"""Read-only, guarded database access for the bot.

The model can only read tables and columns marked "use": true in schema.json.
Writes, PRAGMA, ATTACH and anything else are refused by SQLite itself.
"""
import re
import sqlite3
import time

from pumpbot.paths import DB_PATH


class QueryError(Exception):
    pass


def connect_for_bot(allowed):
    """allowed: {table_name: {column names the bot may read}}"""
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.execute("PRAGMA query_only = ON")
    allowed = {t.lower(): {c.lower() for c in cols} for t, cols in allowed.items()}

    def check(action, arg1, arg2, _db, _src):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:  # arg1 = table, arg2 = column
            cols = allowed.get((arg1 or "").lower())
            if cols is None:
                return sqlite3.SQLITE_DENY
            # An empty column name means the whole row is counted, as in COUNT(*)
            return sqlite3.SQLITE_OK if not arg2 or arg2.lower() in cols else sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION:
            return sqlite3.SQLITE_DENY if (arg2 or "").lower() == "load_extension" else sqlite3.SQLITE_OK
        if action == getattr(sqlite3, "SQLITE_RECURSIVE", -1):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    con.set_authorizer(check)
    return con


def run_query(con, sql, params=(), max_rows=200, timeout_s=10):
    """Returns (columns, rows, truncated). Raises QueryError with a message the model can act on."""
    sql = re.sub(r"^```(?:sql)?\s*|\s*```$", "", sql.strip(), flags=re.IGNORECASE).strip().rstrip(";")
    if not re.match(r"^(select|with)\b", sql, re.IGNORECASE):
        raise QueryError("Only SELECT queries are allowed.")

    deadline = time.monotonic() + timeout_s
    con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        cur = con.execute(sql, params)
        rows = cur.fetchmany(max_rows + 1)
        cols = [d[0] for d in cur.description or []]
    except sqlite3.Error as e:
        msg = str(e)
        if "not authorized" in msg or "prohibited" in msg:
            raise QueryError("Query uses a table or column that isn't available. Use only the tables and columns "
                             "listed in the schema, and name columns explicitly instead of SELECT *.") from e
        if "interrupted" in msg:
            raise QueryError(f"Query took longer than {timeout_s}s. Simplify it or add filters.") from e
        raise QueryError(f"SQL error: {msg}") from e
    finally:
        con.set_progress_handler(None, 0)
    return cols, rows[:max_rows], len(rows) > max_rows