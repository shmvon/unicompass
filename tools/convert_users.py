#!/usr/bin/env python3
"""
Convert a users.csv to the account rules of 5 December 2026 (see project/_instructions/06_accounts.md).

Rules:
1. No Finance sector. A test account test-xx-finance-N becomes two accounts, test-xx-banking-N
   (organisation "Test XX Banking N", sector Banking) and test-xx-insurances-N ("Test XX Insurances N",
   sector Insurances), with the same PIN and country. Other accounts with sector Finance are dropped;
   with --db, the conversion stops instead if their organisation holds data.
2. The sector Insurance is renamed Insurances.
3. BE-ABVV-Commerce is an affiliate for Commerce, not an admin.
4. The institutional test accounts (TESTERS) are added when missing: sector UNI, Europe, with the PIN
   given by --tester-pin (not stored here: this repository is public).
5. Long format: one row per account, organisation, country and sector. The output is checked:
   every row has a known sector (admins excepted), and an organisation name belongs to one country only.

The input file is never modified.

Usage (from the repository root, unicompass-gh/):
    python tools/convert_users.py --input <users.csv> --output <converted.csv>
    python tools/convert_users.py --input <users.csv> --output <converted.csv> --db <unicompass.db> --tester-pin <PIN>

Requires: Python 3 standard library only.
Input:    a users.csv (columns user, pincode, organisation, is_admin, country, sector); optionally the database.
Output:   the converted users.csv at --output, and a summary of the changes (no PINs) on screen.
"""

import argparse
import csv
import os
import re
import sqlite3
import sys

FIELDS = ["user", "pincode", "organisation", "is_admin", "country", "sector"]
SECTORS = ["Commerce", "Banking", "Insurances", "ICT"]
TEST_SECTOR = "UNI"
TEST_FINANCE_HANDLE = re.compile(r"^test-([a-z]{2})-finance-(\d+)$", re.IGNORECASE)
SECTOR_RENAMES = {"insurance": "Insurances"}
FIXES = {"be-abvv-commerce": {"is_admin": "0", "sector": "Commerce"}}
TESTERS = [("OECD-Test", "OECD"), ("AIAS-Test", "AIAS"), ("ETUI-Wouter", "ETUI"), ("ETUI-Torsten", "ETUI")]


def organisations_with_data(db_path):
    """Organisation names that hold data in the database (read-only)."""
    if not db_path:
        return None
    conn = sqlite3.connect(f"file:{os.path.abspath(db_path)}?mode=ro", uri=True)
    try:
        orgs = set()
        for table in ("annual_results", "agreements", "companies", "notes"):
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                orgs.update(r[0] for r in conn.execute(f"SELECT DISTINCT organisation FROM {table}"))
        return orgs
    finally:
        conn.close()


def convert(rows, orgs_with_data, tester_pin=None):
    """Return (converted rows, list of change messages, list of errors)."""
    out, changes, errors = [], [], []
    for row in rows:
        row = {k: (row.get(k) or "").strip() for k in FIELDS}
        handle = row["user"]
        fix = FIXES.get(handle.lower())
        if fix:
            row.update(fix)
            changes.append(f"{handle}: " + ", ".join(f"{k} {v}" for k, v in fix.items()))
        if row["sector"].lower() == "finance":
            match = TEST_FINANCE_HANDLE.match(handle)
            if match:
                code, number = match.group(1), match.group(2)
                for sector in ("Banking", "Insurances"):
                    out.append(dict(row, user=f"test-{code.lower()}-{sector.lower()}-{number}",
                                    organisation=f"Test {code.upper()} {sector} {number}", sector=sector))
                changes.append(f"{handle}: replaced by test-{code.lower()}-banking-{number} and "
                               f"test-{code.lower()}-insurances-{number}")
                continue
            if orgs_with_data is not None and row["organisation"] in orgs_with_data:
                errors.append(f"{handle}: sector Finance and organisation {row['organisation']} holds data; "
                              "decide by hand")
                continue
            changes.append(f"{handle}: dropped (sector Finance)")
            continue
        renamed = SECTOR_RENAMES.get(row["sector"].lower())
        if renamed:
            row["sector"] = renamed
        out.append(row)

    present = {r["user"].lower() for r in out}
    for handle, org in TESTERS:
        if handle.lower() not in present:
            if not tester_pin:
                errors.append(f"{handle}: missing; give --tester-pin to add it")
                continue
            out.append({"user": handle, "pincode": tester_pin, "organisation": org, "is_admin": "0",
                        "country": "Europe", "sector": TEST_SECTOR})
            changes.append(f"{handle}: added (tester)")

    # Checks: known sectors; one country per organisation name (data are stored per organisation and sector)
    org_countries = {}
    for r in out:
        is_admin = r["is_admin"].lower() in ("1", "true", "yes")
        if not is_admin and r["sector"] not in SECTORS + [TEST_SECTOR]:
            errors.append(f"{r['user']}: unknown sector '{r['sector']}'")
        if not is_admin and r["sector"] != TEST_SECTOR:
            org_countries.setdefault(r["organisation"], set()).add(r["country"])
    for org, countries in sorted(org_countries.items()):
        if len(countries) > 1:
            errors.append(f"organisation '{org}' in several countries {sorted(countries)}: "
                          "use one name per country, e.g. 'Union X AT', 'Union X DE'")
    return out, changes, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", required=True, help="users.csv to convert (read-only)")
    parser.add_argument("--output", required=True, help="path of the converted users.csv")
    parser.add_argument("--db", help="database to check that dropped Finance accounts hold no data (read-only)")
    parser.add_argument("--tester-pin", help="PIN for the institutional test accounts that are missing")
    parser.add_argument("--force", action="store_true", help="overwrite --output if it exists")
    args = parser.parse_args()

    in_path, out_path = os.path.abspath(args.input), os.path.abspath(args.output)
    if in_path == out_path:
        sys.exit("Output must differ from input; the input is never modified.")
    if os.path.exists(out_path) and not args.force:
        sys.exit(f"Output exists: {out_path} (use --force to overwrite)")

    with open(in_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out, changes, errors = convert(rows, organisations_with_data(args.db), args.tester_pin)
    for message in changes:
        print("  " + message)
    if errors:
        for message in errors:
            print("  ERROR " + message)
        sys.exit("Not written: fix the errors above.")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(out)
    print(f"Written: {out_path} ({len(rows)} rows in, {len(out)} rows out, {len(changes)} changes)")


if __name__ == "__main__":
    main()
