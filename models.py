"""
Database models for UNI Compass.
Uses SQLite via the sqlite3 standard library — no ORM required.
"""

import csv
import re
import sqlite3
import os
import datetime
import tempfile
import collections
from zipfile import ZipFile
from io import BytesIO, StringIO
from contextlib import contextmanager
from config import DATABASE, EXPORT_DIR, COUNTRIES_CSV, ALLOWED_SECTORS, YEARS, DEFAULT_YEAR, NOTES_MAX_WORDS, sector_label, \
    LOGOS_DIR
from auth import organisation_country


def _get_valid_countries():
    """Return set of valid country names from countries.csv plus 'Europe'."""
    valid = {"Europe"}
    if os.path.exists(COUNTRIES_CSV):
        try:
            with open(COUNTRIES_CSV, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    cname = (r.get("country") or "").strip()
                    if cname:
                        valid.add(cname)
        except Exception:
            pass
    return valid


@contextmanager
def get_db():
    """Open a connection to the SQLite database, yielding a transaction context and closing it on exit."""
    os.makedirs(os.path.dirname(DATABASE), exist_ok=True)
    conn = sqlite3.connect(DATABASE, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    """Create all tables if they do not exist."""
    with get_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS login_attempts (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                user         TEXT    NOT NULL,
                attempted_at TEXT    NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS login_bans (
                user         TEXT    PRIMARY KEY,
                banned_until TEXT    NOT NULL
            );

            CREATE TABLE IF NOT EXISTS annual_results (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                organisation TEXT    NOT NULL,
                sector       TEXT    DEFAULT '',
                variable     TEXT    NOT NULL,
                year         INTEGER NOT NULL,
                value        NUMERIC DEFAULT NULL,
                comment      TEXT    DEFAULT '',
                qual_value   TEXT    DEFAULT '',
                row_mode     TEXT    DEFAULT '',
                UNIQUE(organisation, sector, variable, year)
            );

            CREATE TABLE IF NOT EXISTS agreements (
                id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                organisation       TEXT    NOT NULL,
                sector             TEXT    DEFAULT '',
                year               INTEGER NOT NULL,
                row_idx            INTEGER NOT NULL,
                company_name       TEXT    DEFAULT '',
                wage_increase      REAL    DEFAULT NULL,
                workers_affected   INTEGER DEFAULT NULL,
                level              TEXT    DEFAULT '',
                date_of_agreement  TEXT    DEFAULT '',
                lump_sum           REAL    DEFAULT NULL,
                bargaining_climate TEXT    DEFAULT '',
                comment            TEXT    DEFAULT '',
                duration           NUMERIC DEFAULT NULL,
                working_time_change TEXT   DEFAULT '',
                other_changes      TEXT    DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS companies (
                id                    INTEGER PRIMARY KEY AUTOINCREMENT,
                organisation          TEXT    NOT NULL,
                sector                TEXT    DEFAULT '',
                year                  INTEGER NOT NULL,
                row_idx               INTEGER NOT NULL,
                company_name          TEXT    DEFAULT '',
                agreement             TEXT    DEFAULT '',
                workers               INTEGER DEFAULT NULL,
                number_of_unions      INTEGER DEFAULT NULL,
                union_members         INTEGER DEFAULT NULL,
                ewc_presence          TEXT    DEFAULT '',
                mnc                   TEXT    DEFAULT '',
                bargaining_climate    TEXT    DEFAULT '',
                lump_sum              REAL    DEFAULT NULL,
                comment               TEXT    DEFAULT '',
                union_density         TEXT    DEFAULT '',
                worker_representation TEXT    DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS survey_responses (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                survey_id    TEXT    NOT NULL,
                user         TEXT    NOT NULL,
                organisation TEXT    DEFAULT '',
                country      TEXT    DEFAULT '',
                sector       TEXT    DEFAULT '',
                q1_rating    INTEGER DEFAULT NULL,
                q2_rating    INTEGER DEFAULT NULL,
                q3_rating    INTEGER DEFAULT NULL,
                q4_text      TEXT    DEFAULT '',
                hide_org     INTEGER DEFAULT 0,
                hide_sector  INTEGER DEFAULT 0,
                hide_country INTEGER DEFAULT 0,
                hide_user    INTEGER DEFAULT 0,
                created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
                updated_at   TEXT    NOT NULL DEFAULT (datetime('now')),
                UNIQUE(survey_id, user)
            );

            CREATE TABLE IF NOT EXISTS notes (
                organisation TEXT    NOT NULL,
                sector       TEXT    NOT NULL DEFAULT '',
                notes        TEXT    DEFAULT '',
                updated_by   TEXT    DEFAULT '',
                updated_at   TEXT    NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (organisation, sector)
            );

            -- Sectors an organisation marked as covered (1) or not covered (0); no row means covered
            CREATE TABLE IF NOT EXISTS sector_coverage (
                organisation TEXT    NOT NULL,
                sector       TEXT    NOT NULL,
                covered      INTEGER NOT NULL DEFAULT 1,
                updated_by   TEXT    DEFAULT '',
                updated_at   TEXT    NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (organisation, sector)
            );
        """)


def limit_words(text, max_words):
    """Cut free text to max_words words; line breaks within the kept part are preserved."""
    text = (text or "").strip()
    if not text or max_words is None:
        return text
    count = 0
    for i, ch in enumerate(text):
        if not ch.isspace() and (i == 0 or text[i - 1].isspace()):
            count += 1
            if count > max_words:
                return text[:i].rstrip()
    return text


def get_notes(organisation, sector=""):
    """Return the notes text of an organisation and sector, or an empty string."""
    if not organisation:
        return ""
    with get_db() as db:
        row = db.execute(
            "SELECT notes FROM notes WHERE organisation = ? AND sector = ?",
            (organisation, sector or ""),
        ).fetchone()
    return row["notes"] if row else ""


def save_notes(organisation, sector, text, username=""):
    """Store the notes of an organisation and sector (max NOTES_MAX_WORDS words); empty text deletes them."""
    if not organisation:
        return
    text = limit_words(text, NOTES_MAX_WORDS)
    with get_db() as db:
        if text:
            db.execute(
                """INSERT INTO notes (organisation, sector, notes, updated_by, updated_at)
                   VALUES (?, ?, ?, ?, datetime('now'))
                   ON CONFLICT(organisation, sector) DO UPDATE SET
                     notes = excluded.notes, updated_by = excluded.updated_by, updated_at = excluded.updated_at""",
                (organisation, sector or "", text, username or ""),
            )
        else:
            db.execute("DELETE FROM notes WHERE organisation = ? AND sector = ?", (organisation, sector or ""))


def get_sector_coverage(organisation):
    """{sector: covered} for the sectors an organisation marked; sectors without a row count as covered."""
    if not organisation:
        return {}
    with get_db() as db:
        rows = db.execute("SELECT sector, covered FROM sector_coverage WHERE organisation = ?",
                          (organisation,)).fetchall()
    return {r["sector"]: bool(r["covered"]) for r in rows}


def get_all_sector_coverage():
    """{(organisation, sector): covered} for every marked combination (admin overview)."""
    with get_db() as db:
        rows = db.execute("SELECT organisation, sector, covered FROM sector_coverage").fetchall()
    return {(r["organisation"], r["sector"]): bool(r["covered"]) for r in rows}


def save_sector_coverage(organisation, sector, covered, username=""):
    """Mark a sector of an organisation as covered or not covered."""
    if not organisation or sector not in ALLOWED_SECTORS:
        return
    with get_db() as db:
        db.execute(
            """INSERT INTO sector_coverage (organisation, sector, covered, updated_by, updated_at)
               VALUES (?, ?, ?, ?, datetime('now'))
               ON CONFLICT(organisation, sector) DO UPDATE SET
                 covered = excluded.covered, updated_by = excluded.updated_by, updated_at = excluded.updated_at""",
            (organisation, sector, 1 if covered else 0, username or ""),
        )


def check_login_rate_limit(user):
    """Return True if the user is allowed to attempt login, False if blocked or rate-limited."""
    user = user.strip().lower()
    try:
        from auth import is_user_blocked
        if is_user_blocked(user):
            return False
    except Exception:
        pass
    with get_db() as db:
        ban = db.execute("SELECT banned_until FROM login_bans WHERE user = ?", (user,)).fetchone()
        if ban:
            now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
            if now_iso < ban["banned_until"]:
                return False
            db.execute("DELETE FROM login_bans WHERE user = ?", (user,))
        return True


def record_failed_login(user):
    """
    Record a failed login attempt for a user.
    If the user reaches 5 failed attempts, removes access by setting their pincode to '9999' in users.csv.
    Returns the total count of failed login attempts for this user.
    """
    user = user.strip().lower()
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    with get_db() as db:
        db.execute("INSERT INTO login_attempts (user, attempted_at) VALUES (?, ?)", (user, now_utc.isoformat()))
        count = db.execute(
            "SELECT COUNT(*) FROM login_attempts WHERE LOWER(TRIM(user)) = ?",
            (user,)
        ).fetchone()[0]
        if count >= 5:
            from auth import set_user_pincode
            set_user_pincode(user, "9999")
        return count


def clear_login_attempts(user):
    """Clear failed login attempts for a user after a successful login or reset."""
    user = user.strip().lower()
    with get_db() as db:
        db.execute("DELETE FROM login_attempts WHERE LOWER(TRIM(user)) = ?", (user,))
        db.execute("DELETE FROM login_bans WHERE LOWER(TRIM(user)) = ?", (user,))


def get_annual_results(organisation, years=None, sector=None):
    """Return a dict: (variable, year) -> {'value': ..., 'comment': ..., 'qual_value': ..., 'row_mode': ...}"""
    if isinstance(years, int):
        years = [years]


    with get_db() as db:
        if years:
            placeholders = ",".join("?" for _ in years)
            if sector and sector.lower() != "all":
                rows = db.execute(
                    f"SELECT variable, year, value, comment, qual_value, row_mode FROM annual_results "
                    f"WHERE organisation = ? AND sector = ? AND year IN ({placeholders})",
                    (organisation, sector, *years)
                ).fetchall()
            else:
                rows = db.execute(
                    f"SELECT variable, year, value, comment, qual_value, row_mode FROM annual_results "
                    f"WHERE organisation = ? AND year IN ({placeholders})",
                    (organisation, *years)
                ).fetchall()
        else:
            if sector and sector.lower() != "all":
                rows = db.execute(
                    "SELECT variable, year, value, comment, qual_value, row_mode FROM annual_results "
                    "WHERE organisation = ? AND sector = ?",
                    (organisation, sector)
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT variable, year, value, comment, qual_value, row_mode FROM annual_results "
                    "WHERE organisation = ?",
                    (organisation,)
                ).fetchall()
    result = {}
    for r in rows:
        val = r["value"] if r["value"] is not None else ""  # 0 is a value, not missing
        qual = r["qual_value"] or ""
        comment = r["comment"] or ""
        row_mode = r["row_mode"] or ""

        result[(r["variable"], r["year"])] = {
            "value": val,
            "qual_value": qual,
            "row_mode": row_mode,
            "comment": comment
        }
    return result


def _annual_cell_has_content(d):
    v = d.get("value")
    return (v is not None and str(v).strip() != "") or bool(d.get("qual_value")) or bool(d.get("comment"))


def save_annual_results(organisation, data, sector=""):
    """
    data is list of dicts: [{'variable': ..., 'year': ..., 'value': ..., 'qual_value': ..., 'row_mode': ..., 'comment': ...}]
    Each listed cell replaces the stored one. A listed cell without value, proxy or comment is
    removed, so clearing a field stores a missing value (not a zero).
    """
    sec = sector if (sector and sector.lower() != "all") else ""
    if not sec or (sec not in ALLOWED_SECTORS and sec != "UNI"):
        return
    with get_db() as db:
        for d in data:
            item_sec = sec or d.get("sector", "")
            if item_sec not in ALLOWED_SECTORS and item_sec != "UNI":
                continue
            db.execute(
                "DELETE FROM annual_results WHERE organisation = ? AND sector = ? AND variable = ? AND year = ?",
                (organisation, item_sec, d["variable"], d["year"])
            )
            if not _annual_cell_has_content(d):
                continue
            db.execute(
                "INSERT INTO annual_results (organisation, sector, variable, year, value, comment, qual_value, row_mode) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (organisation, item_sec, d["variable"], d["year"], _numeric_or_none(d.get("value")),
                 d.get("comment", ""), d.get("qual_value", ""), d.get("row_mode", ""))
            )


def get_agreements(organisation, year, sector=None):
    """Return rows sorted by workers_affected descending."""
    with get_db() as db:
        if sector and sector.lower() != "all":
            rows = db.execute(
                "SELECT * FROM agreements WHERE organisation = ? AND sector = ? AND year = ? "
                "ORDER BY workers_affected DESC, row_idx",
                (organisation, sector, year)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM agreements WHERE organisation = ? AND year = ? "
                "ORDER BY workers_affected DESC, row_idx",
                (organisation, year)
            ).fetchall()
    return [dict(r) for r in rows]


# Thousands separators: "2.500", "2,500", "1.234.567", optionally followed by decimals ("2.500,50", "2,500.50")
_THOUSANDS_RE = re.compile(r"^-?\d{1,3}([.,'\s])\d{3}(\1\d{3})*([.,]\d{1,2})?$")


def _numeric_or_none(val):
    """Value for a NUMERIC column: None for empty input, otherwise the value (numbers stay numbers)."""
    if val is None or (isinstance(val, str) and val.strip() == ""):
        return None
    return val


def _parse_optional_number(val, max_decimals=2, amount=False):
    """
    Parse numeric input to int (if whole) or float rounded to max_decimals, or None if empty or not a number.
    A decimal comma is accepted ("2,5" -> 2.5). With amount=True (euro amounts), a separator followed by
    exactly three digits is read as a thousands separator ("2.500" -> 2500, "1.234,56" -> 1234.56);
    percentages and durations are never written that way, so they keep "2.500" as 2.5.
    """
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        num = float(val)
    else:
        s = str(val).strip().replace("\u00a0", " ").replace("\u202f", " ").replace("%", "").replace("€", "").strip()
        if not s:
            return None
        if amount and _THOUSANDS_RE.match(s):
            m = _THOUSANDS_RE.match(s)
            sep = m.group(1)
            decimals = m.group(3) or ""
            body = s[: len(s) - len(decimals)] if decimals else s
            s = body.replace(sep, "") + ("." + decimals[1:] if decimals else "")
        s = s.replace(" ", "").replace(",", ".")
        if not re.fullmatch(r"-?(\d+\.?\d*|\.\d+)", s):
            return None
        num = float(s)
    num = round(num, max_decimals)
    return int(num) if num == int(num) else num


def _parse_optional_int(val):
    """Parse a count (workers, unions): whole and not negative, thousands separators allowed; else None."""
    num = _parse_optional_number(val, max_decimals=0, amount=True)
    if num is None or num < 0:
        return None
    return int(num)


parse_optional_number = _parse_optional_number
parse_optional_int = _parse_optional_int


def save_agreements(organisation, year, rows, sector=""):
    """Replace all agreement rows for this org+sector+year."""
    sec = sector if (sector and sector.lower() != "all") else ""
    if not sec or (sec not in ALLOWED_SECTORS and sec != "UNI"):
        return
    with get_db() as db:
        db.execute("DELETE FROM agreements WHERE organisation = ? AND sector = ? AND year = ?", (organisation, sec, year))
        for i, r in enumerate(rows):
            wage_inc = _parse_optional_number(r.get("wage_increase"))
            workers_aff = _parse_optional_int(r.get("workers_affected"))
            lump_s = _parse_optional_number(r.get("lump_sum"))
            db.execute(
                "INSERT INTO agreements (organisation, sector, year, row_idx, company_name, wage_increase, workers_affected, level, date_of_agreement, lump_sum, bargaining_climate, comment, duration, working_time_change, other_changes) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (organisation, sec, year, i, r.get("company_name", ""), wage_inc,
                 workers_aff, r.get("level", ""), r.get("date_of_agreement", ""),
                 lump_s, r.get("bargaining_climate", ""), r.get("comment", ""),
                 _numeric_or_none(r.get("duration")), r.get("working_time_change", ""), r.get("other_changes", ""))
            )


AGREEMENT_CONTENT_FIELDS = ("company_name", "wage_increase", "workers_affected", "lump_sum", "other_changes", "comment")
COMPANY_CONTENT_FIELDS = ("company_name", "workers", "agreement", "union_density", "comment")


def get_years_with_data(table, organisation, sector=None):
    """Return the set of years with at least one non-empty row in agreements or companies."""
    fields = {"agreements": AGREEMENT_CONTENT_FIELDS, "companies": COMPANY_CONTENT_FIELDS}[table]
    with get_db() as db:
        if sector and sector.lower() != "all":
            rows = db.execute(
                f"SELECT year, {', '.join(fields)} FROM {table} WHERE organisation = ? AND sector = ?",
                (organisation, sector)
            ).fetchall()
        else:
            rows = db.execute(
                f"SELECT year, {', '.join(fields)} FROM {table} WHERE organisation = ?",
                (organisation,)
            ).fetchall()
    return {r["year"] for r in rows if any(r[k] is not None and str(r[k]).strip() != "" for k in fields)}


def get_report_years(organisation, sector=None):
    """Years of YEARS that have a PDF report, latest first: the years with data in that year's
    annual results, agreements or companies."""
    if not organisation:
        return []
    annual = get_annual_results(organisation, years=YEARS, sector=sector)
    years = {y for (_, y), cell in annual.items() if _annual_cell_has_content(cell)}
    years |= get_years_with_data("agreements", organisation, sector=sector)
    years |= get_years_with_data("companies", organisation, sector=sector)
    return sorted((y for y in years if y in YEARS), reverse=True)


def get_companies(organisation, year, sector=None):
    """Return rows sorted by workers descending."""
    with get_db() as db:
        if sector and sector.lower() != "all":
            rows = db.execute(
                "SELECT * FROM companies WHERE organisation = ? AND sector = ? AND year = ? "
                "ORDER BY workers DESC, row_idx",
                (organisation, sector, year)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM companies WHERE organisation = ? AND year = ? "
                "ORDER BY workers DESC, row_idx",
                (organisation, year)
            ).fetchall()
    return [dict(r) for r in rows]


def save_companies(organisation, year, rows, sector=""):
    """Replace all company rows for this org+sector+year."""
    sec = sector if (sector and sector.lower() != "all") else ""
    if not sec or (sec not in ALLOWED_SECTORS and sec != "UNI"):
        return
    with get_db() as db:
        db.execute("DELETE FROM companies WHERE organisation = ? AND sector = ? AND year = ?", (organisation, sec, year))
        for i, r in enumerate(rows):
            workers = _parse_optional_int(r.get("workers"))
            num_unions = _parse_optional_int(r.get("number_of_unions"))
            union_members = _parse_optional_int(r.get("union_members"))
            lump_s = _parse_optional_number(r.get("lump_sum"))
            db.execute(
                "INSERT INTO companies (organisation, sector, year, row_idx, company_name, agreement, workers, number_of_unions, union_members, ewc_presence, mnc, bargaining_climate, lump_sum, comment, union_density, worker_representation) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (organisation, sec, year, i, r.get("company_name", ""), r.get("agreement", ""),
                 workers, num_unions, union_members,
                 r.get("ewc_presence", ""), r.get("mnc", ""), r.get("bargaining_climate", ""),
                 lump_s, r.get("comment", ""), r.get("union_density", ""), r.get("worker_representation", ""))
            )


def get_all_organisations():
    """Return sorted list of distinct organisation names from results tables."""
    orgs = set()
    with get_db() as db:
        for table in ("annual_results", "agreements", "companies"):
            rows = db.execute(f"SELECT DISTINCT organisation FROM {table}").fetchall()
            orgs.update(r["organisation"] for r in rows)
    return sorted(orgs)


def compute_progress(org, years, sector=None):
    """Return dict with completion counts for an organisation."""
    annual_total = 0
    annual_filled = 0
    for y in years:
        data = get_annual_results(org, [y], sector=sector)
        for var_key in ("bargaining_climate", "collective_bargaining_coverage", "median_pay_increase",
                        "lump_sum", "multi_employer_agreements", "single_employer_agreements",
                        "median_monthly_wage", "inflation_rate", "sectoral_productivity", "outcome_reporting"):
            annual_total += 1
            cell = data.get((var_key, y), {})
            v = cell.get("value")
            has_val = v is not None and str(v).strip() != ""
            if has_val or cell.get("qual_value") or cell.get("comment"):
                annual_filled += 1

    agreements_filled = 0
    for y in years:
        rows = get_agreements(org, y, sector=sector)
        for r in rows:
            if any(r.get(k) is not None and str(r.get(k)).strip() != "" for k in ("company_name", "wage_increase", "workers_affected", "lump_sum", "other_changes", "comment")):
                agreements_filled += 1

    companies_filled = 0
    for y in years:
        rows = get_companies(org, y, sector=sector)
        for r in rows:
            if any(r.get(k) is not None and str(r.get(k)).strip() != "" for k in ("company_name", "workers", "agreement", "union_density", "comment")):
                companies_filled += 1

    return {
        "annual": {"filled": annual_filled, "total": annual_total},
        "agreements": {"filled": agreements_filled, "total": agreements_filled},
        "companies": {"filled": companies_filled, "total": companies_filled},
    }


def compute_all_progress_batch(combos, years, selected_year=None):
    """Batch compute completion counts across all combos in 3 fast SQL queries instead of thousands."""
    target_years = [selected_year] if selected_year else years
    placeholders = ",".join("?" for _ in target_years)
    var_keys = (
        "bargaining_climate", "collective_bargaining_coverage", "median_pay_increase",
        "lump_sum", "multi_employer_agreements", "single_employer_agreements",
        "median_monthly_wage", "inflation_rate", "sectoral_productivity", "outcome_reporting"
    )

    annual_filled_set = set()
    agreements_count = collections.defaultdict(int)
    companies_count = collections.defaultdict(int)

    with get_db() as db:
        annual_rows = db.execute(
            f"SELECT organisation, sector, year, variable, value, qual_value, comment "
            f"FROM annual_results WHERE year IN ({placeholders})",
            target_years
        ).fetchall()
        for r in annual_rows:
            v = r["value"]
            has_val = v is not None and str(v).strip() != ""
            if has_val or r["qual_value"] or r["comment"]:
                if r["variable"] in var_keys:
                    annual_filled_set.add((r["organisation"], r["sector"], r["year"], r["variable"]))

        ag_rows = db.execute(
            f"SELECT organisation, sector, year, company_name, wage_increase, workers_affected, lump_sum, other_changes, comment "
            f"FROM agreements WHERE year IN ({placeholders})",
            target_years
        ).fetchall()
        for r in ag_rows:
            if any(r[k] is not None and str(r[k]).strip() != "" for k in ("company_name", "wage_increase", "workers_affected", "lump_sum", "other_changes", "comment")):
                agreements_count[(r["organisation"], r["sector"])] += 1

        co_rows = db.execute(
            f"SELECT organisation, sector, year, company_name, workers, agreement, union_density, comment "
            f"FROM companies WHERE year IN ({placeholders})",
            target_years
        ).fetchall()
        for r in co_rows:
            if any(r[k] is not None and str(r[k]).strip() != "" for k in ("company_name", "workers", "agreement", "union_density", "comment")):
                companies_count[(r["organisation"], r["sector"])] += 1

    annual_total = len(var_keys) * len(target_years)
    progress_map = {}
    for c in combos:
        org = c["organisation"]
        sec = c["sector"]
        key = (org, sec)
        if key not in progress_map:
            filled_annual = sum(1 for y in target_years for vk in var_keys if (org, sec, y, vk) in annual_filled_set)
            filled_ag = agreements_count.get(key, 0)
            filled_co = companies_count.get(key, 0)
            progress_map[key] = {
                "annual": {"filled": filled_annual, "total": annual_total},
                "agreements": {"filled": filled_ag, "total": filled_ag},
                "companies": {"filled": filled_co, "total": filled_co},
            }

    return progress_map


def _export_xlsx(organisation=None, sector=None):
    """Write tables to a single XLSX workbook. If organisation and sector are given, filter by both."""
    try:
        from openpyxl import Workbook
    except ImportError:
        return None
    wb = Workbook()
    default = wb.active
    sheet_count = 0
    with get_db() as db:
        for table in ("annual_results", "agreements", "companies", "notes"):
            order = "organisation, sector" if table == "notes" else "organisation, year"
            if organisation and sector and sector.lower() != "all":
                rows = db.execute(
                    f"SELECT * FROM {table} WHERE organisation = ? AND sector = ? ORDER BY {order}",
                    (organisation, sector)
                ).fetchall()
            elif organisation:
                rows = db.execute(
                    f"SELECT * FROM {table} WHERE organisation = ? ORDER BY {order}",
                    (organisation,)
                ).fetchall()
            else:
                full_order = "organisation, sector" if table == "notes" else "organisation, sector, year"
                rows = db.execute(f"SELECT * FROM {table} ORDER BY {full_order}").fetchall()
            if not rows:
                continue
            ws = wb.create_sheet(title=table)
            sheet_count += 1
            headers = list(rows[0].keys())
            ws.append(headers)
            for r in rows:
                ws.append([r[h] for h in headers])
    if sheet_count == 0:
        return b""
    wb.remove(default)
    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def org_file_prefix(org):
    """Safe filename prefix for an organisation (spaces → underscores)."""
    return org.replace(" ", "_") if org else ""


def org_sector_file_prefix(org, sector=""):
    """Safe filename prefix for an organisation and sector combination."""
    safe_org = (org or "").replace(" ", "_")
    if sector:
        safe_sec = sector.replace(" ", "_")
        return f"{safe_org}_{safe_sec}"
    return safe_org


def export_all():
    """Write full database files and per-affiliate/sector CSVs and XLSX to EXPORT_DIR."""
    os.makedirs(EXPORT_DIR, exist_ok=True)
    pairs_set = set()
    orgs_set = set()

    with get_db() as db:
        for table in ("annual_results", "agreements", "companies", "notes"):
            order = "organisation, sector" if table == "notes" else "organisation, sector, year"
            rows = [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY {order}").fetchall()]
            if rows:
                # 1. Full database CSV (all affiliates and sectors)
                all_path = os.path.join(EXPORT_DIR, f"{table}.csv")
                with open(all_path, "w", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                    writer.writeheader()
                    writer.writerows(rows)
                
                # 2. Collect unique (org, sector) pairs
                for r in rows:
                    o = r.get("organisation", "").strip()
                    s = r.get("sector", "").strip()
                    if o:
                        orgs_set.add(o)
                        pairs_set.add((o, s))

                # 3. Per-(org, sector) and per-org CSV files
                for org, sec in pairs_set:
                    prefix = org_sector_file_prefix(org, sec)
                    filtered_rows = [
                        r for r in rows
                        if r.get("organisation") == org and (not sec or r.get("sector", "") == sec)
                    ]
                    if filtered_rows:
                        pair_path = os.path.join(EXPORT_DIR, f"{prefix}_{table}.csv")
                        with open(pair_path, "w", newline="") as f:
                            writer = csv.DictWriter(f, fieldnames=list(filtered_rows[0].keys()))
                            writer.writeheader()
                            writer.writerows(filtered_rows)

        # Full database survey responses CSV (for admin export)
        try:
            survey_rows = [dict(r) for r in db.execute("SELECT * FROM survey_responses ORDER BY survey_id, user").fetchall()]
            survey_path = os.path.join(EXPORT_DIR, "survey_responses.csv")
            if survey_rows:
                with open(survey_path, "w", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=list(survey_rows[0].keys()))
                    writer.writeheader()
                    writer.writerows(survey_rows)
            else:
                cols = [c[1] for c in db.execute("PRAGMA table_info(survey_responses)").fetchall()]
                if cols:
                    with open(survey_path, "w", newline="", encoding="utf-8") as f:
                        writer = csv.DictWriter(f, fieldnames=cols)
                        writer.writeheader()
        except Exception:
            pass

    # 4. Full database XLSX (all affiliates and sectors)
    full_xlsx = _export_xlsx()
    if full_xlsx:
        with open(os.path.join(EXPORT_DIR, "unicompass.xlsx"), "wb") as f:
            f.write(full_xlsx)

    # 5. Per-(org, sector) and per-org XLSX workbooks
    for org, sec in pairs_set:
        prefix = org_sector_file_prefix(org, sec)
        pair_xlsx = _export_xlsx(organisation=org, sector=sec)
        if pair_xlsx:
            with open(os.path.join(EXPORT_DIR, f"{prefix}_unicompass.xlsx"), "wb") as f:
                f.write(pair_xlsx)

    for org in orgs_set:
        safe = org_file_prefix(org)
        org_xlsx = _export_xlsx(organisation=org)
        if org_xlsx:
            with open(os.path.join(EXPORT_DIR, f"{safe}_unicompass.xlsx"), "wb") as f:
                f.write(org_xlsx)

    return sorted(orgs_set)


def generate_export_zip(org_filter=None, sector_filter=None, is_admin=False):
    """Create a zip archive of export files for a specific organisation and sector."""
    export_all()
    buf = BytesIO()
    with ZipFile(buf, "w") as zf:
        if is_admin and not org_filter:
            # Full database dump for administrator
            for fname in ("unicompass.xlsx", "unicompass_report.pdf", "annual_results.csv", "agreements.csv", "companies.csv", "notes.csv", "survey_responses.csv"):
                fpath = os.path.join(EXPORT_DIR, fname)
                if os.path.isfile(fpath) and fname not in zf.namelist():
                    zf.write(fpath, arcname=fname)
        else:
            prefix = org_sector_file_prefix(org_filter, sector_filter) + "_" if org_filter else None
            if org_filter:
                # One PDF report per year with data ({prefix}report_<year>.pdf), rebuilt on every download.
                # Earlier reports of this organisation and sector are removed first, so a year without
                # data (any more) has no report in the zip.
                for fname in os.listdir(EXPORT_DIR):
                    if fname.startswith(f"{prefix}report") and fname.endswith(".pdf"):
                        try:
                            os.remove(os.path.join(EXPORT_DIR, fname))
                        except OSError:
                            pass
                for report_year in get_report_years(org_filter, sector_filter):
                    try:
                        pdf_bytes = generate_pdf_report(organisation=org_filter, sector=sector_filter,
                                                        is_admin=is_admin, year=report_year)
                        with open(os.path.join(EXPORT_DIR, f"{prefix}report_{report_year}.pdf"), "wb") as f:
                            f.write(pdf_bytes)
                    except Exception:
                        pass

            for fname in os.listdir(EXPORT_DIR):
                if not (fname.endswith(".csv") or fname.endswith(".xlsx") or fname.endswith(".pdf")):
                    continue
                if prefix and not fname.startswith(prefix):
                    continue
                fpath = os.path.join(EXPORT_DIR, fname)
                if os.path.isfile(fpath) and fname not in zf.namelist():
                    zf.write(fpath, arcname=fname)
    return buf.getvalue()


def generate_all_exports_zip():
    """Create a zip archive of all export files (CSVs, XLSX, and PDFs) for all organisations and sectors in EXPORT_DIR."""
    export_all()
    buf = BytesIO()
    with ZipFile(buf, "w") as zf:
        for fname in sorted(os.listdir(EXPORT_DIR)):
            if fname.endswith(".csv") or fname.endswith(".xlsx") or fname.endswith(".pdf"):
                fpath = os.path.join(EXPORT_DIR, fname)
                if os.path.isfile(fpath) and fname not in zf.namelist():
                    zf.write(fpath, arcname=fname)
    return buf.getvalue()


ANNUAL_VARIABLES_EXPORT = [
    ("bargaining_climate", "Bargaining climate"),
    ("collective_bargaining_coverage", "Collective bargaining coverage"),
    ("median_pay_increase", "Collectively agreed pay increase"),
    ("lump_sum", "Lump sum"),
    ("multi_employer_agreements", "Number of multi-employer agreements"),
    ("single_employer_agreements", "Number of single-employer agreements"),
    ("median_monthly_wage", "Median full-time monthly wage"),
    ("inflation_rate", "National inflation rate"),
    ("sectoral_productivity", "Sectoral productivity evolution"),
    ("outcome_reporting", "Qualitative reporting"),
]


def format_duration(value):
    """Display a stored agreement duration in years ("1 year", "2.5 years"); empty if missing."""
    num = _parse_optional_number(value, max_decimals=1)
    if num is None:
        return ""
    return f"{num} year" if num == 1 else f"{num} years"


def _fmt_number(value, thousands=False):
    """Display a stored number without a trailing '.0' (300.0 -> 300); None or '' -> ''."""
    if value is None or str(value).strip() == "":
        return ""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value).strip()
    if num == int(num):
        return f"{int(num):,}" if thousands else str(int(num))
    return f"{num:,}" if thousands else str(num)


def _extract_title(text):
    """Return only the title (first line) of a multi-line comment or other aspects field."""
    if not text:
        return ""
    lines = str(text).strip().split("\n")
    return lines[0].strip() if lines else ""


# UNI Europa logo in the top right corner of the PDF report (skipped when the file is missing)
PDF_LOGO = os.path.join(LOGOS_DIR, "Uni-Global-Europa-Logo-LANDSCAPE-CMYK-297x300.jpg")
PDF_LOGO_HEIGHT = 40  # points; the width follows the image's aspect ratio


def _sentence(text):
    """Text cell in the PDF: starts with a capital ('entire sector' -> 'Entire sector'); the rest is kept."""
    text = str(text or "").strip()
    return text[:1].upper() + text[1:]


def generate_pdf_report(organisation=None, sector=None, is_admin=False, *, year):
    """Generate the styled landscape A4 PDF report of one year, with title-limited comments.

    1. Annual results of year-2 to year+1 (years without data show empty cells)
    2. Major agreements in year
    3. Major companies in year
    4. Notes (not tied to a year: the same in every report)
    """
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, Image
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from xml.sax.saxutils import escape

    # Paragraph parses its text as markup: user text such as "< 10%" or "A & B" must be escaped.
    # Markup is used only through RawParagraph, with escaped values.
    RawParagraph = Paragraph

    def Paragraph(text, style):  # noqa: N802 (shadows the reportlab class on purpose)
        # Every text cell starts with a capital (sentence case); the rest of the text is kept as entered
        return RawParagraph(escape(_sentence(text)), style)

    def NameParagraph(text, style):  # noqa: N802
        # Name cells (company, agreement reference) keep the case of the input ("bpost", "de Volksbank")
        return RawParagraph(escape(str(text).strip()), style)

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=24,
        rightMargin=24,
        topMargin=24,
        bottomMargin=24
    )
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'RepTitle', parent=styles['Heading1'],
        fontName='Helvetica-Bold', fontSize=15, leading=18,
        textColor=colors.HexColor('#1a3a5c'), spaceAfter=2
    )
    sub_style = ParagraphStyle(
        'RepSub', parent=styles['Normal'],
        fontName='Helvetica', fontSize=8.5, leading=11,
        textColor=colors.HexColor('#555555'), spaceAfter=8
    )
    h2_style = ParagraphStyle(
        'RepH2', parent=styles['Heading2'],
        fontName='Helvetica-Bold', fontSize=10.5, leading=13,
        textColor=colors.HexColor('#1a3a5c'), spaceBefore=8, spaceAfter=4
    )
    cell_style = ParagraphStyle(
        'RepCell', parent=styles['Normal'],
        fontName='Helvetica', fontSize=7.5, leading=9.5,
        alignment=TA_LEFT, textColor=colors.HexColor('#222222')
    )
    cell_bold = ParagraphStyle(
        'RepCellBold', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=7.5, leading=9.5,
        alignment=TA_LEFT, textColor=colors.HexColor('#1a3a5c')
    )
    cell_center = ParagraphStyle(
        'RepCellCenter', parent=styles['Normal'],
        fontName='Helvetica', fontSize=7.5, leading=9.5,
        alignment=TA_CENTER, textColor=colors.HexColor('#222222')
    )
    th_style = ParagraphStyle(
        'RepTh', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=8, leading=10,
        alignment=TA_CENTER, textColor=colors.white
    )
    th_left = ParagraphStyle(
        'RepThLeft', parent=styles['Normal'],
        fontName='Helvetica-Bold', fontSize=8, leading=10,
        alignment=TA_LEFT, textColor=colors.white
    )

    story = []
    
    org_label = organisation or ('All affiliates' if is_admin else 'General')
    org_country = organisation_country(organisation) if organisation else ''
    if org_country:
        org_label = f'{org_label} ({org_country})'
    sec_label = sector_label(sector) if sector else 'All sectors'
    now_str = datetime.datetime.now().strftime('%Y-%m-%d')
    
    heading = [
        Paragraph(f'UNI Compass — Collective Bargaining Report {year}', title_style),
        RawParagraph(f'Organisation: <b>{escape(org_label)}</b> &nbsp;|&nbsp; Sector: <b>{escape(sec_label)}</b> &nbsp;|&nbsp; Generated: <b>{now_str}</b>', sub_style),
    ]
    logo = None
    try:
        from reportlab.lib.utils import ImageReader
        img_w, img_h = ImageReader(PDF_LOGO).getSize()
        logo = Image(PDF_LOGO, width=PDF_LOGO_HEIGHT * img_w / img_h, height=PDF_LOGO_HEIGHT)
    except Exception:
        logo = None  # no logo file: the heading takes the full width
    if logo is not None:
        # Heading on the left, logo in the top right corner (same 790 pt width as the tables)
        t_head = Table([[heading, logo]], colWidths=[790 - logo.drawWidth - 6, logo.drawWidth + 6])
        t_head.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(t_head)
    else:
        story.extend(heading)
    story.append(HRFlowable(width='100%', thickness=1, color=colors.HexColor('#1a3a5c'), spaceBefore=0, spaceAfter=6))

    # Annual results: two years before the report year to one year after it
    years = list(range(year - 2, year + 2))

    # --- 1. Annual Results ---
    story.append(Paragraph(f'1. Annual results {years[0]}–{years[-1]}', h2_style))
    saved_annual = get_annual_results(organisation, years=years, sector=sector) if organisation else {}
    
    ann_headers = [Paragraph('Variable', th_left)] + [Paragraph(str(y), th_style) for y in years]
    ann_data = [ann_headers]
    for vkey, vname in ANNUAL_VARIABLES_EXPORT:
        row = [Paragraph(vname, cell_bold)]
        for y in years:
            cdata = saved_annual.get((vkey, y), {})
            val = cdata.get('value')
            qual = cdata.get('qual_value') or ''
            cmt = _extract_title(cdata.get('comment', ''))
            
            if val is not None and str(val).strip() != '':
                val_str = _fmt_number(val)
                if vkey in ('collective_bargaining_coverage', 'median_pay_increase', 'inflation_rate', 'sectoral_productivity'):
                    display_text = f"{val_str}%" if not val_str.endswith('%') else val_str
                elif vkey in ('lump_sum', 'median_monthly_wage'):
                    display_text = val_str if val_str.startswith('€') else f"€\u00a0{val_str}"
                else:
                    display_text = val_str
            elif qual:
                display_text = qual
            elif cmt:
                display_text = cmt
            else:
                display_text = '—'
            row.append(Paragraph(display_text, cell_center))
        ann_data.append(row)
    
    # Same total width as the agreement and company tables (790 pt), whatever the number of years
    t_ann = Table(ann_data, colWidths=[240] + [550 / len(years)] * len(years))
    t_ann.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1a3a5c')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dddddd')),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
    ]))
    story.append(t_ann)
    story.append(Spacer(1, 10))

    # --- 2. Major agreements in the report year ---
    ag_rows = []
    if organisation:
        ag_rows = [r for r in get_agreements(organisation, year, sector=sector)
                   if any(r.get(k) is not None and str(r.get(k)).strip() != '' for k in AGREEMENT_CONTENT_FIELDS)]
    story.append(Paragraph(f'2. Major agreements in {year}', h2_style))
    ag_headers = [
        Paragraph('#', th_style),
        Paragraph('Reference / Company', th_left),
        Paragraph('Level', th_left),
        Paragraph('Date', th_style),
        Paragraph('Duration', th_style),
        Paragraph('Workers', th_style),
        Paragraph('Pay increase', th_style),
        Paragraph('Lump sum', th_style),
        Paragraph('Other aspects', th_left),
        Paragraph('Comments', th_left),
    ]
    ag_table_data = [ag_headers]
    if ag_rows:
        for idx, r in enumerate(ag_rows, 1):
            wage_str = _fmt_number(r.get('wage_increase'))
            wage_disp = f"{wage_str}%" if wage_str else '—'
            lump_str = _fmt_number(r.get('lump_sum'))
            lump_disp = f"€\u00a0{lump_str}" if lump_str else '—'
            workers_disp = _fmt_number(r.get('workers_affected'), thousands=True) or '—'

            ag_table_data.append([
                Paragraph(str(idx), cell_center),
                NameParagraph(r.get('company_name', '') or '—', cell_bold),
                Paragraph(r.get('level', '') or '—', cell_style),
                Paragraph(r.get('date_of_agreement', '') or '—', cell_center),
                Paragraph(format_duration(r.get('duration')) or '—', cell_center),
                Paragraph(workers_disp, cell_center),
                Paragraph(wage_disp, cell_center),
                Paragraph(lump_disp, cell_center),
                Paragraph(_extract_title(r.get('other_changes', '')) or '—', cell_style),
                Paragraph(_extract_title(r.get('comment', '')) or '—', cell_style),
            ])
    else:
        ag_table_data.append([Paragraph('—', cell_center)] + [Paragraph('No recorded agreements', cell_style)] + [Paragraph('—', cell_center)]*8)

    t_ag = Table(ag_table_data, colWidths=[20, 115, 80, 55, 55, 55, 65, 60, 142.5, 142.5])
    t_ag.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1a3a5c')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dddddd')),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
    ]))
    story.append(t_ag)
    story.append(Spacer(1, 10))

    # --- 3. Major companies in the report year ---
    co_rows = []
    if organisation:
        co_rows = [r for r in get_companies(organisation, year, sector=sector)
                   if any(r.get(k) is not None and str(r.get(k)).strip() != '' for k in COMPANY_CONTENT_FIELDS)]
    story.append(Paragraph(f'3. Major companies in {year}', h2_style))
    co_headers = [
        Paragraph('#', th_style),
        Paragraph('Company name', th_left),
        Paragraph('Workers', th_style),
        Paragraph('MNC', th_style),
        Paragraph('CLA', th_style),
        Paragraph('Unions', th_style),
        Paragraph('Density', th_style),
        Paragraph('Representation', th_style),
        Paragraph('EWC', th_style),
        Paragraph('Comments', th_left),
    ]
    co_table_data = [co_headers]
    if co_rows:
        for idx, r in enumerate(co_rows, 1):
            co_table_data.append([
                Paragraph(str(idx), cell_center),
                NameParagraph(r.get('company_name', '') or '—', cell_bold),
                Paragraph(_fmt_number(r.get('workers'), thousands=True) or '—', cell_center),
                Paragraph(r.get('mnc', '') or '—', cell_center),
                Paragraph(r.get('agreement', '') or '—', cell_center),
                Paragraph(_fmt_number(r.get('number_of_unions')) or '—', cell_center),
                Paragraph(r.get('union_density', '') or '—', cell_center),
                Paragraph(r.get('worker_representation', '') or '—', cell_center),
                Paragraph(r.get('ewc_presence', '') or '—', cell_center),
                Paragraph(_extract_title(r.get('comment', '')) or '—', cell_style),
            ])
    else:
        co_table_data.append([Paragraph('—', cell_center)] + [Paragraph('No recorded companies', cell_style)] + [Paragraph('—', cell_center)]*8)

    t_co = Table(co_table_data, colWidths=[20, 135, 50, 40, 105, 45, 55, 80, 40, 220])
    t_co.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1a3a5c')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dddddd')),
        ('TOPPADDING', (0, 0), (-1, -1), 2.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f8fafc')]),
    ]))
    story.append(t_co)
    story.append(Spacer(1, 10))

    # --- 4. Notes ---
    notes_text = get_notes(organisation, sector or "") if organisation else ""
    if notes_text:
        story.append(Paragraph('4. Notes', h2_style))
        story.append(RawParagraph(escape(_sentence(notes_text)).replace('\n', '<br/>'), cell_style))

    doc.build(story)
    return buf.getvalue()


def backup_database():
    """Create a consistent copy of the SQLite database using SQLite's backup API and return its bytes."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = tmp.name

    try:
        dest = sqlite3.connect(tmp_path)
        with get_db() as src:
            src.backup(dest)
        dest.close()
        with open(tmp_path, "rb") as f:
            data = f.read()
        return data
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def backup_database_csv_zip():
    """Export all database tables into individual CSV files and package them into a zip archive."""
    buf = BytesIO()
    with get_db() as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT IN ('login_attempts', 'login_bans')").fetchall()]
        ordered_tables = []
        for pref in ("annual_results", "agreements", "companies", "notes", "survey_responses"):
            if pref in tables:
                ordered_tables.append(pref)
        for t in tables:
            if t not in ordered_tables:
                ordered_tables.append(t)

        with ZipFile(buf, "w") as zf:
            for table in ordered_tables:
                rows = [dict(r) for r in db.execute(f"SELECT * FROM {table}").fetchall()]
                csv_buf = StringIO()
                if rows:
                    writer = csv.DictWriter(csv_buf, fieldnames=list(rows[0].keys()))
                    writer.writeheader()
                    writer.writerows(rows)
                else:
                    cols = [c[1] for c in db.execute(f"PRAGMA table_info({table})").fetchall()]
                    writer = csv.DictWriter(csv_buf, fieldnames=cols)
                    writer.writeheader()
                zf.writestr(f"{table}.csv", csv_buf.getvalue())
    return buf.getvalue()


def backup_database_xlsx():
    """Export all database tables into an Excel workbook (.xlsx) with a sheet per table."""
    from openpyxl import Workbook
    wb = Workbook()
    default = wb.active
    sheet_count = 0
    with get_db() as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT IN ('login_attempts', 'login_bans')").fetchall()]
        ordered_tables = []
        for pref in ("annual_results", "agreements", "companies", "notes", "survey_responses"):
            if pref in tables:
                ordered_tables.append(pref)
        for t in tables:
            if t not in ordered_tables:
                ordered_tables.append(t)

        for table in ordered_tables:
            rows = [dict(r) for r in db.execute(f"SELECT * FROM {table}").fetchall()]
            ws = wb.create_sheet(title=table)
            sheet_count += 1
            if rows:
                headers = list(rows[0].keys())
                ws.append(headers)
                for r in rows:
                    ws.append([r[h] for h in headers])
            else:
                cols = [c[1] for c in db.execute(f"PRAGMA table_info({table})").fetchall()]
                ws.append(cols)
    if sheet_count > 0 and default in wb.worksheets:
        wb.remove(default)
    output = BytesIO()
    wb.save(output)
    return output.getvalue()


# -----------------------------------------------------------------------------
# Ad Hoc Surveys Registry & Operations
# -----------------------------------------------------------------------------

SURVEYS = {
    "2026": {
        "id": "2026",
        "title": "Ad hoc survey 2026",
        "subtitle": "development feedback",
        "intro": (
            "Please fill in this short questionnaire to evaluate the UNI-COMPASS platform and leave suggestions for further development."
        ),
        "questions": [
            {
                "id": "q1",
                "field": "q1_rating",
                "text": "Rate the accessibility of UNI-COMPASS in terms of ease-of-use and clarity",
                "type": "stars",
                "max_stars": 5,
            },
            {
                "id": "q2",
                "field": "q2_rating",
                "text": "Rate the usefulness of UNI-COMPASS for monitoring your sector's bargaining results over time.",
                "type": "stars",
                "max_stars": 5,
            },
            {
                "id": "q3",
                "field": "q3_rating",
                "text": "Rate the value of annual reports with bargaining results across Europe for your organisation.",
                "type": "stars",
                "max_stars": 5,
            },
            {
                "id": "q4",
                "field": "q4_text",
                "text": "Would you like to share other ideas, comments or suggestions?",
                "type": "text",
                "placeholder": "Share any ideas, feedback or suggestions for the UNI-COMPASS platform...",
            },
        ],
    }
}


def get_survey(survey_id="2026"):
    """Return survey definition dictionary by survey ID."""
    return SURVEYS.get(str(survey_id))


def get_user_survey_response(survey_id, username):
    """
    Return existing survey response dictionary for a given user and survey, or None.
    """
    if not username:
        return None
    with get_db() as db:
        row = db.execute(
            """SELECT * FROM survey_responses
               WHERE survey_id = ? AND LOWER(TRIM(user)) = LOWER(TRIM(?))""",
            (str(survey_id), str(username))
        ).fetchone()
        if row:
            return dict(row)
    return None


def save_survey_response(survey_id, username, organisation="", country="", sector="",
                         q1_rating=None, q2_rating=None, q3_rating=None, q4_text="",
                         hide_org=0, hide_sector=0, hide_country=0, hide_user=0):
    """
    Insert or update survey response for a user account, preserving single row per user.
    """
    def _clean_int(val):
        if val is None or val == "":
            return None
        try:
            v = int(val)
            return max(1, min(5, v))
        except (ValueError, TypeError):
            return None

    q1 = _clean_int(q1_rating)
    q2 = _clean_int(q2_rating)
    q3 = _clean_int(q3_rating)
    text = (q4_text or "").strip()
    h_org = 1 if str(hide_org).lower() in ("1", "true", "on", "yes") else 0
    h_sec = 1 if str(hide_sector).lower() in ("1", "true", "on", "yes") else 0
    h_cnt = 1 if str(hide_country).lower() in ("1", "true", "on", "yes") else 0
    h_usr = 1 if str(hide_user).lower() in ("1", "true", "on", "yes") else 0

    valid_countries = _get_valid_countries()
    if country in ("", "None", None):
        clean_country = ""
    elif country in valid_countries or country == "Europe":
        clean_country = country
    else:
        clean_country = "Europe"

    if sector in ("", "None", None):
        clean_sector = ""
    elif sector in ALLOWED_SECTORS or sector == "UNI":
        clean_sector = sector
    else:
        clean_sector = ALLOWED_SECTORS[0]

    clean_org = "" if organisation == "None" else (organisation or "")

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_db() as db:
        existing = db.execute(
            "SELECT id FROM survey_responses WHERE survey_id = ? AND LOWER(TRIM(user)) = LOWER(TRIM(?))",
            (str(survey_id), str(username))
        ).fetchone()

        if existing:
            db.execute(
                """UPDATE survey_responses
                   SET organisation = ?, country = ?, sector = ?,
                       q1_rating = ?, q2_rating = ?, q3_rating = ?, q4_text = ?,
                       hide_org = ?, hide_sector = ?, hide_country = ?, hide_user = ?,
                       updated_at = ?
                   WHERE id = ?""",
                (clean_org, clean_country, clean_sector,
                 q1, q2, q3, text,
                 h_org, h_sec, h_cnt, h_usr,
                 now, existing["id"])
            )
        else:
            db.execute(
                """INSERT INTO survey_responses
                   (survey_id, user, organisation, country, sector,
                    q1_rating, q2_rating, q3_rating, q4_text,
                    hide_org, hide_sector, hide_country, hide_user, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(survey_id), str(username), clean_org, clean_country, clean_sector,
                 q1, q2, q3, text,
                 h_org, h_sec, h_cnt, h_usr, now, now)
            )


def get_survey_feedback_summary(survey_id="2026"):
    """
    Calculate summary metrics and list of qualitative feedback entries for the live right panel.
    Honors user privacy preferences (hide_org, hide_sector, hide_country).
    """
    with get_db() as db:
        rows = [dict(r) for r in db.execute(
            """SELECT * FROM survey_responses
               WHERE survey_id = ? AND (
                   q1_rating IS NOT NULL OR
                   q2_rating IS NOT NULL OR
                   q3_rating IS NOT NULL OR
                   (q4_text IS NOT NULL AND TRIM(q4_text) != '')
               )
               ORDER BY updated_at DESC, id DESC""",
            (str(survey_id),)
        ).fetchall()]

    total_responses = len(rows)

    q1_vals = [r["q1_rating"] for r in rows if r.get("q1_rating") is not None]
    q2_vals = [r["q2_rating"] for r in rows if r.get("q2_rating") is not None]
    q3_vals = [r["q3_rating"] for r in rows if r.get("q3_rating") is not None]

    avg_q1 = round(sum(q1_vals) / len(q1_vals), 1) if q1_vals else 0.0
    avg_q2 = round(sum(q2_vals) / len(q2_vals), 1) if q2_vals else 0.0
    avg_q3 = round(sum(q3_vals) / len(q3_vals), 1) if q3_vals else 0.0

    comments = []
    for r in rows:
        comment_text = (r.get("q4_text") or "").strip()
        if not comment_text:
            continue

        h_org = str(r.get("hide_org", 0)).strip().lower() in ("1", "true") if not isinstance(r.get("hide_org"), (int, bool)) else bool(r.get("hide_org"))
        h_sec = str(r.get("hide_sector", 0)).strip().lower() in ("1", "true") if not isinstance(r.get("hide_sector"), (int, bool)) else bool(r.get("hide_sector"))
        h_cnt = str(r.get("hide_country", 0)).strip().lower() in ("1", "true") if not isinstance(r.get("hide_country"), (int, bool)) else bool(r.get("hide_country"))
        h_usr = str(r.get("hide_user", 0)).strip().lower() in ("1", "true") if not isinstance(r.get("hide_user"), (int, bool)) else bool(r.get("hide_user"))

        org = r.get("organisation", "").strip() if not h_org else ""
        sec = sector_label(r.get("sector", "").strip()) if not h_sec else ""
        cnt = r.get("country", "").strip() if not h_cnt else ""
        usr = r.get("user", "").strip() if not h_usr else ""

        badges = []
        if org:
            badges.append({"label": org, "type": "org", "icon": "🏢"})
        if sec:
            badges.append({"label": sec, "type": "sec", "icon": "💼"})
        if cnt:
            badges.append({"label": cnt, "type": "cnt", "icon": "📍"})
        if usr:
            badges.append({"label": usr, "type": "usr", "icon": "👤"})

        comments.append({
            "id": r["id"],
            "text": comment_text,
            "badges": badges,
            "organisation": org,
            "sector": sec,
            "country": cnt,
            "user": usr,
            "is_anonymous": not (org or sec or cnt or usr),
            "updated_at": r.get("updated_at", ""),
        })

    return {
        "survey_id": str(survey_id),
        "total_responses": total_responses,
        "avg_q1": avg_q1,
        "count_q1": len(q1_vals),
        "avg_q2": avg_q2,
        "count_q2": len(q2_vals),
        "avg_q3": avg_q3,
        "count_q3": len(q3_vals),
        "comments": comments,
        "comments_count": len(comments),
    }


