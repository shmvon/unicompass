#!/usr/bin/env python3
"""
Build the sample export offered under Assistance > Documents: the PDF report of a fictional
organisation, filled with made-up figures (the former Example tab).

Writes into a temporary data folder, so the working database is never touched.

Usage (from the repository root, unicompass-gh/):
    python tools/make_sample_report.py
    python tools/make_sample_report.py --output documents/unicompass_sample_report.pdf --force

Requires: the packages in requirements.txt (reportlab).
Input:    none (the fictional data below).
Output:   the PDF report at --output (default: documents/unicompass_sample_report.pdf).
"""

import argparse
import os
import sys
import tempfile

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_OUTPUT = os.path.join("documents", "unicompass_sample_report.pdf")

ORG = "Sample union"
SECTOR = "Commerce"

# Fictional annual results: variable -> {year: (value, proxy label, comment)}
ANNUAL = {
    "bargaining_climate": {2024: ("", "neutral", ""), 2025: ("", "rather favourable", ""),
                           2026: ("", "rather favourable", "")},
    "collective_bargaining_coverage": {2024: ("78", "", ""), 2025: ("81", "", ""), 2026: ("83", "", "")},
    "median_pay_increase": {2024: ("3.2", "", ""), 2025: ("4.0", "", ""), 2026: ("3.8", "", "")},
    "lump_sum": {2024: ("500", "", ""), 2025: ("550", "", ""), 2026: ("0", "", "")},
    "multi_employer_agreements": {2024: ("12", "", ""), 2025: ("14", "", ""), 2026: ("15", "", "")},
    "single_employer_agreements": {2024: ("45", "", ""), 2025: ("42", "", ""), 2026: ("", "common", "")},
    "median_monthly_wage": {2024: ("2450", "", ""), 2025: ("2550", "", ""), 2026: ("2640", "", "")},
    "inflation_rate": {2024: ("2.8", "", ""), 2025: ("3.1", "", ""), 2026: ("2.5", "", "")},
    "sectoral_productivity": {2024: ("1.5", "", ""), 2025: ("", "moderate growth", ""), 2026: ("1.6", "", "")},
    "outcome_reporting": {2024: ("", "", "Wage accord\nTwo-year sector accord on wages and training."),
                          2025: ("", "", "Pension framework\nSector pension fund extended to part-time workers."),
                          2026: ("", "", "Sector renewal\nNew sector agreement after two strike days.")},
}

AGREEMENTS_2026 = [
    {"company_name": "Retail sector (national)", "level": "entire sector", "date_of_agreement": "15-03-26",
     "duration": "2", "workers_affected": 120000, "wage_increase": 5.2, "lump_sum": 0,
     "other_changes": "Working time\nOne extra day off per year.", "comment": ""},
    {"company_name": "Wholesale food (regional)", "level": "multi-employer", "date_of_agreement": "01-04-26",
     "duration": "1", "workers_affected": 18500, "wage_increase": 4.5, "lump_sum": 300,
     "other_changes": "", "comment": "Lump sum\nOne-off payment in June."},
    {"company_name": "Supermarket chain A", "level": "single-employer", "date_of_agreement": "20-06-26",
     "duration": "3", "workers_affected": 9200, "wage_increase": 7.5, "lump_sum": None,
     "other_changes": "Scheduling\nRosters published four weeks ahead.", "comment": ""},
]

COMPANIES_2026 = [
    {"company_name": "Supermarket chain A", "workers": 9200, "mnc": "yes", "agreement": "Combination",
     "number_of_unions": 3, "union_density": "25-49%", "worker_representation": "yes", "ewc_presence": "yes",
     "comment": ""},
    {"company_name": "Fashion retailer B", "workers": 4100, "mnc": "yes", "agreement": "Sectoral CLA",
     "number_of_unions": 2, "union_density": "10-24%", "worker_representation": "yes", "ewc_presence": "no",
     "comment": ""},
    {"company_name": "Discount store C", "workers": 2600, "mnc": "no", "agreement": "No CLA",
     "number_of_unions": 0, "union_density": "< 10%", "worker_representation": "no", "ewc_presence": "no",
     "comment": "Recognition\nNo union recognised so far."},
]

NOTES = ("Fictional data for illustration. The pay increases for 2026 include the automatic indexation "
         "of 2.1% in January.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="path of the PDF (default: %(default)s)")
    parser.add_argument("--force", action="store_true", help="overwrite --output if it exists")
    args = parser.parse_args()

    out_path = os.path.abspath(args.output)
    if os.path.exists(out_path) and not args.force:
        sys.exit(f"Output exists: {out_path} (use --force to overwrite)")

    with tempfile.TemporaryDirectory() as tmp:
        # Point the app at an empty scratch data folder before its modules are imported
        os.environ["CAAS_DEPLOYED"] = "1"
        os.environ["DATA_DIR"] = tmp
        os.environ.pop("CAAS_VOLUME_PATH", None)
        sys.path.insert(0, REPO_ROOT)
        from models import init_db, save_annual_results, save_agreements, save_companies, save_notes, \
            generate_pdf_report

        init_db()
        cells = [
            {"variable": var, "year": year, "value": value, "qual_value": qual,
             "row_mode": "qual" if qual and not value else "num", "comment": comment, "sector": SECTOR}
            for var, years in ANNUAL.items()
            for year, (value, qual, comment) in years.items()
        ]
        save_annual_results(ORG, cells, sector=SECTOR)
        save_agreements(ORG, 2026, AGREEMENTS_2026, sector=SECTOR)
        save_companies(ORG, 2026, COMPANIES_2026, sector=SECTOR)
        save_notes(ORG, SECTOR, NOTES)
        pdf = generate_pdf_report(organisation=ORG, sector=SECTOR)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(pdf)
    print(f"Written: {out_path} ({len(pdf) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
