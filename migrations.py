"""
Idempotent data migrations for UNI Compass.

Runs on every start (from models.init_db) and from tools/convert_db.py. Each step is safe
to repeat: it only changes rows that still carry a legacy value. Kept free of config imports
so the conversion tool can run it on any database file.

Steps (see project/legacy.md):
1. Annual variables renamed from average to median:
   avg_monthly_wage -> median_monthly_wage, avg_pay_increase -> median_pay_increase.
2. Sector "Finance" split into "Banking" and "Insurance": existing Finance rows move to
   LEGACY_FINANCE_TARGET (the only Finance data so far is the French insurance pilot).
3. Agreement duration becomes a number of years: "1 year" -> "1", "2 years" -> "2".
   The bracket labels "3-5 years" and "+5 years" have no exact number and are kept as text.
"""

VARIABLE_RENAMES = {
    "avg_monthly_wage": "median_monthly_wage",
    "avg_pay_increase": "median_pay_increase",
}

LEGACY_FINANCE_SECTOR = "Finance"
LEGACY_FINANCE_TARGET = "Insurance"

DURATION_RENAMES = {
    "1 year": "1",
    "2 years": "2",
}


def _table_exists(db, table):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def migrate(db, finance_target=LEGACY_FINANCE_TARGET):
    """Apply all legacy migrations on an open sqlite3 connection. Returns a dict of changed row counts."""
    changes = {}

    if _table_exists(db, "annual_results"):
        # UPDATE OR IGNORE skips a row whose new key already exists; the leftover legacy row is then removed.
        n = 0
        for old, new in VARIABLE_RENAMES.items():
            n += db.execute(
                "UPDATE OR IGNORE annual_results SET variable = ? WHERE variable = ?", (new, old)
            ).rowcount
            db.execute("DELETE FROM annual_results WHERE variable = ?", (old,))
        changes["annual_variables_renamed"] = n

    n = 0
    for table in ("annual_results", "agreements", "companies", "survey_responses"):
        if _table_exists(db, table):
            n += db.execute(
                f"UPDATE OR IGNORE {table} SET sector = ? WHERE sector = ?",
                (finance_target, LEGACY_FINANCE_SECTOR),
            ).rowcount
    changes["finance_rows_moved"] = n

    if _table_exists(db, "agreements"):
        n = 0
        for old, new in DURATION_RENAMES.items():
            n += db.execute(
                "UPDATE agreements SET duration = ? WHERE duration = ?", (new, old)
            ).rowcount
        changes["durations_converted"] = n

    return changes
