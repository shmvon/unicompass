#!/usr/bin/env python3
"""
Convert an exported UNI Compass database to the current data model.

Reads the input database read-only, writes a converted copy, and applies the migrations in
migrations.py (median variable names, Finance -> Insurance, numeric agreement durations).
The input file is never modified.

Usage (from the repository root, unicompass-gh/):
    python tools/convert_db.py --input <exported.db> --output data/unicompass.db
    python tools/convert_db.py --input <exported.db> --output <file> --finance-target Banking --force

Requires: Python 3 standard library only.
Input:    an SQLite database downloaded from the admin page (Download .db) or the FTP volume.
Output:   the converted SQLite database at --output.
"""

import argparse
import os
import sqlite3
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from migrations import migrate, LEGACY_FINANCE_TARGET  # noqa: E402


def summarise(conn):
    """Return row counts per table and sector for the data tables."""
    lines = []
    for table in ("annual_results", "agreements", "companies", "survey_responses"):
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        if not exists:
            continue
        for sector, n in conn.execute(f"SELECT sector, COUNT(*) FROM {table} GROUP BY sector ORDER BY sector"):
            lines.append(f"  {table:<17} {sector or '(none)':<10} {n:>5} rows")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", required=True, help="exported database (read-only)")
    parser.add_argument("--output", required=True, help="path of the converted database")
    parser.add_argument("--finance-target", default=LEGACY_FINANCE_TARGET, choices=["Banking", "Insurance"],
                        help="sector that receives the legacy Finance rows (default: %(default)s)")
    parser.add_argument("--force", action="store_true", help="overwrite --output if it exists")
    args = parser.parse_args()

    src_path = os.path.abspath(args.input)
    out_path = os.path.abspath(args.output)
    if not os.path.isfile(src_path):
        sys.exit(f"Input not found: {src_path}")
    if src_path == out_path:
        sys.exit("Output must differ from input; the input is never modified.")
    if os.path.exists(out_path) and not args.force:
        sys.exit(f"Output exists: {out_path} (use --force to overwrite)")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    for suffix in ("", "-wal", "-shm", "-journal"):
        if os.path.exists(out_path + suffix):
            os.remove(out_path + suffix)

    # Copy with the SQLite backup API from a read-only connection: consistent, and the input stays untouched
    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    dst = sqlite3.connect(out_path)
    try:
        src.backup(dst)
        print("Before conversion:")
        print("\n".join(summarise(dst)))
        with dst:
            changes = migrate(dst, finance_target=args.finance_target)
        print("Changes:")
        for key, n in changes.items():
            print(f"  {key:<26} {n:>5}")
        print("After conversion:")
        print("\n".join(summarise(dst)))
    finally:
        src.close()
        dst.close()
    print(f"Written: {out_path}")


if __name__ == "__main__":
    main()
