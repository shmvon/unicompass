"""
Idempotent data migrations for UNI Compass.

Runs on every start (from models.init_db) and from tools/convert_db.py. Each step is safe
to repeat: it only changes rows that still carry a legacy value. Kept free of config imports
so the conversion tool can run it on any database file.

Steps (see project/legacy.md):
1. Annual variables renamed from average to median:
   avg_monthly_wage -> median_monthly_wage, avg_pay_increase -> median_pay_increase.
2. Sector "Finance" no longer exists (5 December 2026). Data of the test organisations
   "Test XX Finance N" move to "Test XX Banking N" (sector Banking); only the French case
   ("Test FR Finance N", the insurance pilot) moves to "Test FR Insurances N" (sector Insurances).
   Other Finance rows move to Banking. Then the sector "Insurance" is renamed "Insurances".
3. Agreement duration becomes a number of years: "1 year" -> "1", "2 years" -> "2".
   The bracket labels "3-5 years" and "+5 years" have no exact number: they become missing (step 4).
4. Numeric columns stored as numbers (5 December 2026): annual_results.value and
   agreements.duration were TEXT columns, so figures were stored and exported as text.
   Both tables are rebuilt with NUMERIC columns: numbers become numbers, empty strings become
   NULL (missing). Durations that are still text afterwards (the bracket labels) become NULL too.
"""

import re

VARIABLE_RENAMES = {
    "avg_monthly_wage": "median_monthly_wage",
    "avg_pay_increase": "median_pay_increase",
}

FINANCE_SECTOR = "Finance"
TEST_FINANCE_ORG = re.compile(r"^Test ([A-Z]{2}) Finance (\d+)$")
SECTOR_RENAMES = {"Insurance": "Insurances"}
# Tables holding data per organisation and sector
SECTOR_TABLES = ("annual_results", "agreements", "companies", "survey_responses", "notes")

DURATION_RENAMES = {
    "1 year": "1",
    "2 years": "2",
}


def _table_exists(db, table):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


# (table, column) pairs that must hold numbers; see step 4
NUMERIC_COLUMNS = (("annual_results", "value"), ("agreements", "duration"))


def _column_type(db, table, column):
    for row in db.execute(f"PRAGMA table_info({table})"):
        if row[1] == column:
            return (row[2] or "").upper()
    return None


def _make_column_numeric(db, table, column):
    """Rebuild table with column declared NUMERIC DEFAULT NULL; returns the number of rows copied, or 0."""
    if _column_type(db, table, column) in (None, "NUMERIC"):
        return 0
    create_sql = db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()[0]
    new_sql, n_subs = re.subn(
        rf"(\b{column}\s+)TEXT(\s+DEFAULT\s+'')?", r"\1NUMERIC DEFAULT NULL", create_sql, count=1
    )
    if n_subs != 1:
        raise RuntimeError(f"Cannot convert {table}.{column}: unexpected schema")
    tmp = f"{table}__numeric"
    new_sql = new_sql.replace(f"CREATE TABLE {table}", f"CREATE TABLE {tmp}", 1)
    cols = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
    select = ", ".join(f"NULLIF(TRIM({c}), '')" if c == column else c for c in cols)
    col_list = ", ".join(cols)
    db.execute(f"DROP TABLE IF EXISTS {tmp}")
    db.execute(new_sql)
    db.execute(f"INSERT INTO {tmp} ({col_list}) SELECT {select} FROM {table}")
    n = db.execute(f"SELECT COUNT(*) FROM {tmp}").fetchone()[0]
    db.execute(f"DROP TABLE {table}")
    db.execute(f"ALTER TABLE {tmp} RENAME TO {table}")
    return n


def _move_finance_data(db):
    """Step 2: move Finance data and test Finance organisations to Banking (France: Insurances)."""
    n = 0
    for table in SECTOR_TABLES:
        if not _table_exists(db, table):
            continue
        pairs = db.execute(
            f"SELECT DISTINCT organisation, sector FROM {table} "
            f"WHERE sector = ? OR organisation LIKE 'Test % Finance %'", (FINANCE_SECTOR,)
        ).fetchall()
        for org, sector in pairs:
            match = TEST_FINANCE_ORG.match(org or "")
            if match:
                country_code, number = match.groups()
                target_sector = "Insurances" if country_code == "FR" else "Banking"
                target_org = f"Test {country_code} {target_sector} {number}"
            elif sector == FINANCE_SECTOR:
                target_sector, target_org = "Banking", org
            else:
                continue
            n += db.execute(
                f"UPDATE OR IGNORE {table} SET organisation = ?, sector = ? WHERE organisation = ? AND sector = ?",
                (target_org, target_sector, org, sector),
            ).rowcount
    return n


def migrate(db):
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

    changes["finance_rows_moved"] = _move_finance_data(db)
    n = 0
    for table in SECTOR_TABLES:
        if _table_exists(db, table):
            for old, new in SECTOR_RENAMES.items():
                n += db.execute(f"UPDATE OR IGNORE {table} SET sector = ? WHERE sector = ?", (new, old)).rowcount
    changes["sectors_renamed"] = n

    if _table_exists(db, "agreements"):
        n = 0
        for old, new in DURATION_RENAMES.items():
            n += db.execute(
                "UPDATE agreements SET duration = ? WHERE duration = ?", (new, old)
            ).rowcount
        changes["durations_converted"] = n

    n = 0
    for table, column in NUMERIC_COLUMNS:
        if _table_exists(db, table):
            n += _make_column_numeric(db, table, column)
    changes["rows_in_tables_made_numeric"] = n

    if _table_exists(db, "agreements"):
        changes["duration_labels_cleared"] = db.execute(
            "UPDATE agreements SET duration = NULL WHERE typeof(duration) = 'text'"
        ).rowcount

    return changes
