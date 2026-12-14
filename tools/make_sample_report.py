#!/usr/bin/env python3
"""
Build the sample export offered under Assistance > Documents: the 2026 PDF report of a fictional
banking union, filled with made-up figures.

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
SECTOR = "finance-banking"
YEAR = 2026  # report year: annual results 2024-2027, agreements and companies of 2026

# Fictional annual results of a banking union: variable -> {year: (value, proxy label, comment)}.
# 2027: the second step of the sector agreement and forecasts.
ANNUAL = {
    "bargaining_climate": {2024: ("", "neutral", ""), 2025: ("", "rather unfavourable", ""),
                           2026: ("", "neutral", ""), 2027: ("", "neutral", "")},
    "collective_bargaining_coverage": {2024: ("76", "", ""), 2025: ("75", "", ""), 2026: ("74", "", ""),
                                       2027: ("74", "", "Estimate\nNo change expected.")},
    "median_pay_increase": {2024: ("4.5", "", ""), 2025: ("3.1", "", ""), 2026: ("2.6", "", ""),
                            2027: ("2.4", "", "Agreed\nSecond step of the 2026-2027 sector agreement.")},
    "lump_sum": {2024: ("1500", "", ""), 2025: ("750", "", ""), 2026: ("0", "", ""), 2027: ("0", "", "")},
    "multi_employer_agreements": {2024: ("2", "", ""), 2025: ("2", "", ""), 2026: ("2", "", ""),
                                  2027: ("2", "", "")},
    "single_employer_agreements": {2024: ("14", "", ""), 2025: ("16", "", ""), 2026: ("17", "", ""),
                                   2027: ("", "common", "")},
    "median_monthly_wage": {2024: ("4350", "", ""), 2025: ("4480", "", ""), 2026: ("4590", "", ""),
                            2027: ("4700", "", "Estimate\n2026 wage plus the agreed increase.")},
    "inflation_rate": {2024: ("2.9", "", ""), 2025: ("2.4", "", ""), 2026: ("2.1", "", ""),
                       2027: ("2.0", "", "Forecast\nCentral bank projection.")},
    "sectoral_productivity": {2024: ("3.1", "", ""), 2025: ("2.4", "", ""), 2026: ("", "moderate growth", ""),
                              2027: ("", "moderate growth", "")},
    "outcome_reporting": {
        2024: ("", "", "Inflation premium\nOne-off premium of 1,500 euro next to a 4.5% pay increase."),
        2025: ("", "", "Branch closures\nSocial plan for 900 jobs: voluntary departures and redeployment."),
        2026: ("", "", "Telework and AI\nRight to two telework days and consultation on AI tools."),
        2027: ("", "", "Pension top-up\nTalks on a higher employer pension contribution."),
    },
}

AGREEMENTS_2026 = [
    {"company_name": "Banking sector CLA 2026-2027", "level": "entire sector", "date_of_agreement": "05-02-26",
     "duration": "2", "workers_affected": 52000, "wage_increase": 5.0, "lump_sum": 0,
     "other_changes": "Telework\nRight to two telework days per week.",
     "comment": "Indexation\nIncludes the automatic indexation of 2.1%."},
    {"company_name": "Savings and cooperative banks", "level": "multi-employer", "date_of_agreement": "18-03-26",
     "duration": "2", "workers_affected": 9800, "wage_increase": 4.6, "lump_sum": 400,
     "other_changes": "Training\nFive paid training days per year.", "comment": "Lump sum\nPaid in June 2026."},
    {"company_name": "Northbank Group", "level": "single-employer", "date_of_agreement": "30-04-26",
     "duration": "3", "workers_affected": 11200, "wage_increase": 7.2, "lump_sum": 600,
     "other_changes": "Job security\nNo forced redundancies until 2029.",
     "comment": "Restructuring\nSigned with the plan to close 60 branches."},
    {"company_name": "Meridian Bank", "level": "single-employer", "date_of_agreement": "12-06-26",
     "duration": "1", "workers_affected": 6400, "wage_increase": 3.0, "lump_sum": 500,
     "other_changes": "Profit bonus\nCollective bonus capped at 500 euro.",
     "comment": "Strike\nAgreement after a one-day strike."},
]

COMPANIES_2026 = [
    {"company_name": "Northbank Group", "workers": 11200, "mnc": "yes", "agreement": "Combination",
     "number_of_unions": 3, "union_density": "50-74%", "worker_representation": "yes", "ewc_presence": "yes",
     "comment": "Restructuring\nBranch closures and IT outsourcing under negotiation."},
    {"company_name": "Meridian Bank", "workers": 6400, "mnc": "yes", "agreement": "Combination",
     "number_of_unions": 3, "union_density": "25-49%", "worker_representation": "yes", "ewc_presence": "yes",
     "comment": "Bonus\nCompany agreement on the profit bonus."},
    {"company_name": "Hanse Savings Bank", "workers": 3100, "mnc": "no", "agreement": "Multi-employer CLA",
     "number_of_unions": 2, "union_density": "25-49%", "worker_representation": "yes", "ewc_presence": "no",
     "comment": "Savings banks\nCovered by the savings and cooperative banks agreement."},
    {"company_name": "Clearpay Digital", "workers": 850, "mnc": "yes", "agreement": "No CLA",
     "number_of_unions": 1, "union_density": "< 10%", "worker_representation": "no", "ewc_presence": "no",
     "comment": "Recognition\nUnion seeks recognition; works council elections planned for 2027."},
]

NOTES = ("Fictional data for illustration. Bank and agreement names are invented. Pay increases are the full "
         "increase over the duration of each agreement, including the automatic indexation of 2.1% in January 2026.")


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
        pdf = generate_pdf_report(organisation=ORG, sector=SECTOR, year=YEAR)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(pdf)
    print(f"Written: {out_path} ({len(pdf) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
