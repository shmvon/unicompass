import unittest
import os
import json
from app import app, compute_cell_colors, ANNUAL_VARIABLES
from auth import (
    authenticate,
    load_users,
    get_user,
    set_user_pincode,
    is_user_blocked,
    get_all_sectors,
    get_all_org_sector_combinations,
)
from models import (
    init_db, get_annual_results, save_annual_results,
    get_agreements, save_agreements, get_companies, save_companies,
    compute_progress, export_all, generate_export_zip,
    clear_login_attempts, record_failed_login,
    save_survey_response, get_user_survey_response,
    get_survey_feedback_summary, get_survey
)

# Accounts used only by the tests, added to the scratch users.csv (long format: one row per combination)
TEST_ACCOUNTS = [
    # An affiliate covering two sectors in one country
    ("BE-ACV", "1234", "ACV", "0", "Belgium", "finance-banking"),
    ("BE-ACV", "1234", "ACV", "0", "Belgium", "finance-insurance"),
    # A union in two countries: one organisation name per country; two different PINs
    ("MULTI-Union", "4321", "Union M AT", "0", "Austria", "commerce-food-retail"),
    ("MULTI-Union", "4322", "Union M DE", "0", "Germany", "commerce-food-retail"),
    ("MULTI-Union", "4322", "Union M DE", "0", "Germany", "finance-banking"),
    # Testers with their own PIN (the live testers' PIN stays out of the public repository)
    ("TEST-Tester-1", "5151", "Tester org 1", "0", "Europe", "UNI"),
    ("TEST-Tester-2", "5252", "Tester org 2", "0", "France", "UNI"),
    # Fictional sectoral test accounts (not in the live users.csv), one sector each
    ("test-al-banking-1", "1234", "Test AL Banking 1", "0", "Albania", "finance-banking"),
    ("test-al-commerce-1", "1234", "Test AL Commerce 1", "0", "Albania", "commerce-food-retail"),
    ("test-at-banking-1", "1234", "Test AT Banking 1", "0", "Austria", "finance-banking"),
    ("test-at-insurances-2", "1234", "Test AT Insurances 2", "0", "Austria", "finance-insurance"),
    ("test-at-banking-3", "1234", "Test AT Banking 3", "0", "Austria", "finance-banking"),
    ("test-at-commerce-1", "1234", "Test AT Commerce 1", "0", "Austria", "commerce-food-retail"),
    ("test-at-ict-1", "1234", "Test AT ICT 1", "0", "Austria", "icts-telecom"),
    ("test-be-banking-1", "1234", "Test BE Banking 1", "0", "Belgium", "finance-banking"),
    ("test-be-insurances-1", "1234", "Test BE Insurances 1", "0", "Belgium", "finance-insurance"),
    ("test-be-commerce-1", "1234", "Test BE Commerce 1", "0", "Belgium", "commerce-food-retail"),
    ("test-be-ict-1", "1234", "Test BE ICT 1", "0", "Belgium", "icts-telecom"),
    ("test-fr-banking-1", "1234", "Test FR Banking 1", "0", "France", "finance-banking"),
    ("test-fr-commerce-1", "1234", "Test FR Commerce 1", "0", "France", "commerce-food-retail"),
    ("test-de-insurances-1", "1234", "Test DE Insurances 1", "0", "Germany", "finance-insurance"),
    ("test-it-commerce-1", "1234", "Test IT Commerce 1", "0", "Italy", "commerce-food-retail"),
    ("test-uk-banking-1", "1234", "Test UK Banking 1", "0", "United Kingdom", "finance-banking"),
    ("BE-ABVV-Commerce", "1234", "ABVV", "0", "Belgium", "commerce-food-retail"),
    ("TK-ORG-Commerce", "1234", "TK-ORG", "0", "Turkey", "commerce-food-retail"),
    ("TK-ORG-ICT", "1234", "TK-ORG", "0", "Turkey", "icts-telecom"),
]


class UniCompassTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The tests write data and accounts: only ever into a scratch data folder
        from config import DATA_DIR, BASE_DIR
        if os.path.abspath(DATA_DIR) == os.path.abspath(os.path.join(BASE_DIR, "data")):
            raise unittest.SkipTest("Run the tests with a scratch DATA_DIR (see project/_instructions/05_local_run_and_ports.md)")
        import csv
        from auth import _ensure_users_csv
        path = _ensure_users_csv()
        with open(path, newline="", encoding="utf-8") as f:
            present = {(r["user"], r["organisation"], r["country"], r["sector"]) for r in csv.DictReader(f)}
        with open(path, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            for row in TEST_ACCOUNTS:
                if (row[0], row[2], row[4], row[5]) not in present:
                    writer.writerow(row)

    def setUp(self):
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
        self.client = app.test_client()
        init_db()

    def test_auth_users_csv(self):
        users = load_users()
        self.assertTrue(len(users) > 0)
        # Check admin user
        u = authenticate("admin", "1984")
        self.assertIsNotNone(u)
        self.assertTrue(u["is_admin"])
        self.assertIn("commerce-food-retail", u["sectors"])

        # Check BE-ACV
        u2 = authenticate("BE-ACV", "1234")
        self.assertIsNotNone(u2)
        self.assertEqual(u2["organisation"], "ACV")
        self.assertEqual(u2["sector"], "finance-banking")  # first row; the account has Banking and Insurances
        self.assertEqual(u2["sectors"], ["finance-banking", "finance-insurance"])
        self.assertEqual(u2["country"], "Belgium")

    def test_sector_scoped_data_storage(self):
        org = "ACV"
        sec1 = "finance-banking"
        sec2 = "commerce-food-retail"
        year = 2026

        # Save data in Banking sector
        save_annual_results(org, [{
            "variable": "bargaining_climate",
            "year": year,
            "value": "",
            "qual_value": "very favourable",
            "row_mode": "qual",
            "comment": "Good year"
        }], sector=sec1)

        # Save different data in Commerce sector
        save_annual_results(org, [{
            "variable": "bargaining_climate",
            "year": year,
            "value": "",
            "qual_value": "very unfavourable",
            "row_mode": "qual",
            "comment": "Tough year"
        }], sector=sec2)

        # Retrieve Banking
        res1 = get_annual_results(org, sector=sec1)
        self.assertEqual(res1[("bargaining_climate", year)]["qual_value"], "very favourable")
        self.assertEqual(res1[("bargaining_climate", year)]["comment"], "Good year")

        # Retrieve Commerce
        res2 = get_annual_results(org, sector=sec2)
        self.assertEqual(res2[("bargaining_climate", year)]["qual_value"], "very unfavourable")
        self.assertEqual(res2[("bargaining_climate", year)]["comment"], "Tough year")

    def test_likert_heatmap_colors_blue_to_orange(self):
        saved = {
            ("bargaining_climate", 2024): {"qual_value": "very favourable", "value": ""},
            ("bargaining_climate", 2025): {"qual_value": "neutral", "value": ""},
            ("bargaining_climate", 2026): {"qual_value": "very unfavourable", "value": ""},
            ("median_pay_increase", 2024): {"value": "2.0", "qual_value": ""},
            ("median_pay_increase", 2025): {"value": "4.0", "qual_value": ""},
        }
        colormap = compute_cell_colors(saved, ANNUAL_VARIABLES, [2024, 2025, 2026])
        # Very favourable -> High / Orange (249, 115, 22)
        self.assertIn("rgba(249, 115, 22", colormap[("bargaining_climate", 2024)])
        # Neutral -> Slate (148, 163, 184)
        self.assertIn("rgba(148, 163, 184", colormap[("bargaining_climate", 2025)])
        # Very unfavourable -> Low / Blue (37, 99, 235)
        self.assertIn("rgba(37, 99, 235", colormap[("bargaining_climate", 2026)])
        # Numeric min (Blue) and max (Orange)
        self.assertIn("37", colormap[("median_pay_increase", 2024)])
        self.assertIn("249", colormap[("median_pay_increase", 2025)])

    def test_home_page_progress_bars_and_topbar(self):
        with self.client:
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
            res = self.client.get("/home")
            self.assertEqual(res.status_code, 200)
            html = res.get_data(as_text=True)
            self.assertIn("Input progress", html)
            # Verify no numbers like '/10' in the progress table
            self.assertNotIn("/10", html)
            # Verify topbar Logout mention with hover username
            self.assertIn("Logout", html)
            self.assertIn('title="admin"', html)

    def test_admin_home_org_sector_combinations(self):
        combos = get_all_org_sector_combinations()
        self.assertTrue(len(combos) > 0)
        with self.client:
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
            # One tab per sector group, in alphabetical order; the first group (Commerce) opens by default
            res = self.client.get("/admin")
            self.assertEqual(res.status_code, 200)
            html = res.get_data(as_text=True)
            self.assertIn('class="admin-sector-tabs"', html)
            self.assertIn("org=ABVV&amp;sector=commerce-food-retail", html)
            self.assertNotIn("org=ACV&amp;sector=", html)
            self.assertIn("org=TK-ORG&amp;sector=icts-telecom",
                          self.client.get("/admin?group=ICTS").get_data(as_text=True))
            html = self.client.get("/admin?group=Finance").get_data(as_text=True)
            self.assertIn("org=ACV&amp;sector=finance-banking", html)
            self.assertIn("org=ACV&amp;sector=finance-insurance", html)
            self.assertNotIn("org=ABVV&amp;sector=", html)
            self.assertIn("org=ABVV&amp;sector=commerce-food-retail",
                          self.client.get("/admin?group=Commerce").get_data(as_text=True))
            # Subsector filter within the group
            html = self.client.get("/admin?group=Finance&subsector=finance-insurance").get_data(as_text=True)
            self.assertIn("org=ACV&amp;sector=finance-insurance", html)
            self.assertNotIn("org=ACV&amp;sector=finance-banking", html)

    def test_exports_scoped_and_admin(self):
        # Save sample data
        save_annual_results("ACV", [{
            "variable": "collective_bargaining_coverage",
            "year": 2026,
            "value": "85.5",
            "qual_value": "",
            "row_mode": "num",
            "comment": "",
            "sector": "finance-banking"
        }], sector="finance-banking")

        export_all()

        with self.client:
            # Regular user export view
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            res = self.client.get("/export")
            self.assertEqual(res.status_code, 200)
            html = res.get_data(as_text=True)
            self.assertIn("ACV_finance-banking_annual_results.csv", html)

            # Regular user cannot download other files
            res_forbid = self.client.get("/export/download/ORG_commerce-food-retail_annual_results.csv")
            self.assertEqual(res_forbid.status_code, 403)

        with self.client:
            # Admin export view (shows scoped files matching active view_org/sector, same as viewing users)
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
            res_admin = self.client.get("/export?org=ACV&sector=finance-banking")
            self.assertEqual(res_admin.status_code, 200)
            html_admin = res_admin.get_data(as_text=True)
            self.assertIn("Viewing: <strong>ACV</strong>", html_admin)
            self.assertIn("ACV_finance-banking_annual_results.csv", html_admin)
            self.assertIn("Download all tables", html_admin)
            self.assertIn("Generate PDF report", html_admin)

    def test_set_sector_switching(self):
        with self.client:
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
            res = self.client.get("/set-context?sector=finance-insurance", follow_redirects=True)
            self.assertEqual(res.status_code, 200)
            with self.client.session_transaction() as sess:
                self.assertEqual(sess.get("sector"), "finance-insurance")

    def test_pages_render_without_template_errors(self):
        with self.client:
            # Login as regular user
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            for path in ("/home", "/annual-results", "/major-agreements", "/major-companies", "/export"):
                res = self.client.get(path)
                self.assertEqual(res.status_code, 200, f"Failed rendering {path} for regular user")

        with self.client:
            # Login as admin
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
            for path in ("/home", "/annual-results", "/major-agreements", "/major-companies", "/export", "/admin"):
                res = self.client.get(path)
                self.assertEqual(res.status_code, 200, f"Failed rendering {path} for admin")

    def test_admin_editing_affiliate_preserves_focus(self):
        with self.client:
            # Login as admin
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)

            # View annual results as affiliate
            res = self.client.get("/annual-results?org=ACV")
            self.assertEqual(res.status_code, 200)
            self.assertIn("Viewing: <strong>ACV</strong>", res.get_data(as_text=True))

            # Save annual results for affiliate
            post_res = self.client.post("/annual-results", data={
                "org": "ACV",
                "value_collective_bargaining_coverage_2026": "88",
            }, follow_redirects=False)
            self.assertEqual(post_res.status_code, 302)
            self.assertIn("org=ACV", post_res.headers.get("Location", ""))

            # Follow redirect and verify focus is preserved
            follow_res = self.client.get(post_res.headers["Location"])
            self.assertEqual(follow_res.status_code, 200)
            self.assertIn("Viewing: <strong>ACV</strong>", follow_res.get_data(as_text=True))

            # Save agreements for affiliate
            ag_post = self.client.post("/major-agreements", data={
                "org": "ACV",
                "year": "2026",
                "company_name_0": "Test CLA",
                "workers_affected_0": "500",
            }, follow_redirects=False)
            self.assertEqual(ag_post.status_code, 302)
            self.assertIn("org=ACV", ag_post.headers.get("Location", ""))

            # Save companies for affiliate
            co_post = self.client.post("/major-companies", data={
                "org": "ACV",
                "year": "2026",
                "company_name_0": "Test Company",
                "workers_0": "1000",
            }, follow_redirects=False)
            self.assertEqual(co_post.status_code, 302)
            self.assertIn("org=ACV", co_post.headers.get("Location", ""))

    def test_security_users_csv_cannot_be_downloaded(self):
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            res1 = self.client.get("/export/download/users.csv")
            self.assertIn(res1.status_code, [403, 404])
            res2 = self.client.get("/export/download/../users.csv")
            self.assertIn(res2.status_code, [403, 404, 400])
            res3 = self.client.get("/export/download/..%2Fusers.csv")
            self.assertIn(res3.status_code, [403, 404, 400])
            res4 = self.client.get("/export/download/unicompass.db")
            self.assertIn(res4.status_code, [403, 404])

    def test_admin_download_db_backup(self):
        save_annual_results("ACV", [{
            "variable": "collective_bargaining_coverage", "year": 2026, "value": "80",
            "qual_value": "", "row_mode": "num", "comment": "",
        }], sector="finance-banking")
        with self.client:
            # 1. Non-admin user is denied all 4 download routes
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            for path in ("/admin/download-db", "/admin/download-csv", "/admin/download-xlsx", "/admin/download-zip"):
                res_user = self.client.get(path)
                self.assertEqual(res_user.status_code, 302)

            # 2. Admin user receives timestamped database files (.db, .csv, .xlsx, .zip)
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
            
            # Check admin page has all 4 download buttons
            admin_page = self.client.get("/admin")
            self.assertEqual(admin_page.status_code, 200)
            admin_html = admin_page.get_data(as_text=True)
            self.assertIn("Download .db", admin_html)
            self.assertIn("Download .csv", admin_html)
            self.assertIn("Download .xlsx", admin_html)
            self.assertIn("Download all tables (.zip)", admin_html)
            self.assertIn("/admin/download-db", admin_html)
            self.assertIn("/admin/download-csv", admin_html)
            self.assertIn("/admin/download-xlsx", admin_html)
            self.assertIn("/admin/download-zip", admin_html)

            # Download the DB copy (.db)
            res_db = self.client.get("/admin/download-db")
            self.assertEqual(res_db.status_code, 200)
            self.assertEqual(res_db.mimetype, "application/x-sqlite3")
            self.assertIn("unicompass_", res_db.headers.get("Content-Disposition", ""))
            self.assertIn(".db", res_db.headers.get("Content-Disposition", ""))

            # Validate SQLite database integrity
            import tempfile
            import sqlite3
            with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
                tmp.write(res_db.data)
                tmp_path = tmp.name

            try:
                conn = sqlite3.connect(tmp_path)
                cur = conn.cursor()
                cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
                tables = [r[0] for r in cur.fetchall()]
                conn.close()
                self.assertNotIn("users", tables)
                self.assertIn("annual_results", tables)
                self.assertIn("agreements", tables)
                self.assertIn("companies", tables)
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)

            # Download the CSV ZIP (.zip)
            res_csv = self.client.get("/admin/download-csv")
            self.assertEqual(res_csv.status_code, 200)
            self.assertEqual(res_csv.mimetype, "application/zip")
            self.assertIn("unicompass_csv_", res_csv.headers.get("Content-Disposition", ""))
            self.assertIn(".zip", res_csv.headers.get("Content-Disposition", ""))
            
            from zipfile import ZipFile
            from io import BytesIO
            with ZipFile(BytesIO(res_csv.data), "r") as zf:
                names = zf.namelist()
                self.assertIn("annual_results.csv", names)
                self.assertIn("agreements.csv", names)
                self.assertIn("companies.csv", names)

            # Download the Excel workbook (.xlsx)
            res_xlsx = self.client.get("/admin/download-xlsx")
            self.assertEqual(res_xlsx.status_code, 200)
            self.assertEqual(res_xlsx.mimetype, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            self.assertIn("unicompass_", res_xlsx.headers.get("Content-Disposition", ""))
            self.assertIn(".xlsx", res_xlsx.headers.get("Content-Disposition", ""))
            
            from openpyxl import load_workbook
            wb = load_workbook(BytesIO(res_xlsx.data))
            self.assertIn("annual_results", wb.sheetnames)
            self.assertIn("agreements", wb.sheetnames)
            self.assertIn("companies", wb.sheetnames)
            self.assertNotIn("users", wb.sheetnames)

            # Download the all tables ZIP (.zip)
            res_all_zip = self.client.get("/admin/download-zip")
            self.assertEqual(res_all_zip.status_code, 200)
            self.assertEqual(res_all_zip.mimetype, "application/zip")
            self.assertIn("unicompass_all_tables_", res_all_zip.headers.get("Content-Disposition", ""))
            self.assertIn(".zip", res_all_zip.headers.get("Content-Disposition", ""))

            with ZipFile(BytesIO(res_all_zip.data), "r") as zf:
                all_names = zf.namelist()
                self.assertIn("annual_results.csv", all_names)
                self.assertIn("unicompass.xlsx", all_names)
                self.assertTrue(any("ACV" in name for name in all_names))

    def test_admin_viewing_affiliate_progress_consistency(self):
        with self.client:
            # Login as admin
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
            
            # Switch to TK-ORG and Commerce
            res = self.client.get("/home?org=TK-ORG", follow_redirects=True)
            self.assertEqual(res.status_code, 200)
            self.assertIn("Viewing: <strong>TK-ORG</strong>", res.get_data(as_text=True))
            
            # Progress table should compute for TK-ORG (0 completed), not UNI Europe
            res_turkey_home = self.client.get("/home")
            self.assertEqual(res_turkey_home.status_code, 200)
            self.assertIn("Viewing: <strong>TK-ORG</strong>", res_turkey_home.get_data(as_text=True))

    def test_pdf_report_generation_and_export(self):
        # 1. Direct model PDF generation
        from models import generate_pdf_report, save_agreements, save_companies
        
        # Save agreement and company with multi-line comment & other_changes
        save_agreements("ACV", 2026, [
            {
                "company_name": "BelgBank SA",
                "level": "Single-employer",
                "date_of_agreement": "15-06-26",
                "duration": "2 years",
                "workers_affected": 4200,
                "wage_increase": "4.2%",
                "lump_sum": "500 €",
                "other_changes": "Training & working time\nDetailed breakdown: 35h week and 5 days training.",
                "comment": "Major breakthrough\nNegotiations lasted 6 months but settled amicably."
            }
        ], sector="finance-banking")
        
        save_companies("ACV", 2026, [
            {
                "company_name": "BelgBank SA",
                "workers": 4500,
                "mnc": "Yes",
                "agreement": "Single-employer CLA",
                "number_of_unions": 3,
                "union_density": "75-89%",
                "worker_representation": "Yes",
                "ewc_presence": "Yes",
                "comment": "Strong union presence\nWorks council meets bi-monthly."
            }
        ], sector="finance-banking")

        pdf_bytes = generate_pdf_report(organisation="ACV", sector="finance-banking", year=2026)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        self.assertGreater(len(pdf_bytes), 1000)

        # 2. Regular user: one report per year with data, offered latest first
        from models import get_report_years
        report_years = get_report_years("ACV", "finance-banking")
        self.assertIn(2026, report_years)
        self.assertEqual(report_years, sorted(report_years, reverse=True))
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)

            # Export page: the PDF button opens a menu with the years that have data
            html = self.client.get("/export").get_data(as_text=True)
            self.assertIn("Generate PDF report", html)
            self.assertIn("ACV_finance-banking_annual_results.csv", html)
            self.assertNotIn("_report_2026.pdf", html)
            links = [f'/export/pdf?year={y}"' for y in report_years]
            positions = [html.index(link) for link in links]
            self.assertEqual(positions, sorted(positions))  # latest year first

            res_pdf = self.client.get("/export/pdf?year=2026")
            self.assertEqual(res_pdf.status_code, 200)
            self.assertEqual(res_pdf.mimetype, "application/pdf")
            self.assertIn("ACV_finance-banking_report_2026.pdf", res_pdf.headers.get("Content-Disposition", ""))
            self.assertTrue(res_pdf.data.startswith(b"%PDF-"))
            res_pdf.close()

            # No year, a year outside YEARS or a year without data: no report
            for query in ("", "?year=2030", "?year=abc"):
                res_none = self.client.get(f"/export/pdf{query}")
                self.assertEqual(res_none.status_code, 404, query)
                res_none.close()

            # Download all tables: one report per year with data, rebuilt (no stale report without a year)
            from config import EXPORT_DIR
            os.makedirs(EXPORT_DIR, exist_ok=True)
            with open(os.path.join(EXPORT_DIR, "ACV_finance-banking_report.pdf"), "wb") as f:
                f.write(pdf_bytes)
            res_zip = self.client.get("/export/download-all")
            self.assertEqual(res_zip.status_code, 200)
            from zipfile import ZipFile
            from io import BytesIO
            with ZipFile(BytesIO(res_zip.data), "r") as zf:
                pdf_entries = sorted(name for name in zf.namelist() if name.endswith(".pdf"))
            res_zip.close()
            self.assertEqual(pdf_entries, sorted(f"ACV_finance-banking_report_{y}.pdf" for y in report_years))

            # The stored report can be downloaded; another affiliate's cannot
            res_dl = self.client.get("/export/download/ACV_finance-banking_report_2026.pdf")
            self.assertEqual(res_dl.status_code, 200)
            self.assertTrue(res_dl.data.startswith(b"%PDF-"))
            res_dl.close()
            res_forbidden = self.client.get("/export/download/ORG_commerce-food-retail_report_2026.pdf")
            self.assertEqual(res_forbidden.status_code, 403)
            res_forbidden.close()

        # 3. Admin: report of the organisation and sector in the query; none for an organisation without data
        with self.client:
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
            res_admin_pdf = self.client.get("/export/pdf?org=ACV&sector=finance-banking&year=2026")
            self.assertEqual(res_admin_pdf.status_code, 200)
            self.assertEqual(res_admin_pdf.mimetype, "application/pdf")
            self.assertIn("ACV_finance-banking_report_2026.pdf", res_admin_pdf.headers.get("Content-Disposition", ""))
            res_admin_pdf.close()
            res_admin_none = self.client.get("/export/pdf?org=No-data-org&sector=commerce-food-retail&year=2026")
            self.assertEqual(res_admin_none.status_code, 404)
            res_admin_none.close()

    def test_pdf_report_is_for_one_year(self):
        """Title and headings name the year; annual results span year-2 to year+1; agreements and
        companies only of that year; report years are the years with data, latest first."""
        from models import generate_pdf_report, get_report_years, save_annual_results, save_agreements, \
            save_companies
        from pypdf import PdfReader
        import io
        org, sec = "TEK-FI", "finance-banking"
        self.assertEqual(get_report_years(org, sec), [])
        self.addCleanup(save_companies, org, 2026, [], sector=sec)
        self.addCleanup(save_agreements, org, 2025, [], sector=sec)
        self.addCleanup(save_annual_results, org, [{"variable": "lump_sum", "year": y} for y in (2024, 2026)],
                        sector=sec)
        save_annual_results(org, [{"variable": "lump_sum", "year": 2024, "value": "300", "row_mode": "num"},
                                  {"variable": "lump_sum", "year": 2026, "value": "450", "row_mode": "num"}],
                            sector=sec)
        save_agreements(org, 2025, [{"company_name": "Deal of 2025"}], sector=sec)
        save_companies(org, 2026, [{"company_name": "Company of 2026"}], sector=sec)
        self.assertEqual(get_report_years(org, sec), [2026, 2025, 2024])

        def text(year):
            return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(
                generate_pdf_report(organisation=org, sector=sec, year=year))).pages)

        t2026 = text(2026)
        self.assertIn("UNI Compass — Collective Bargaining Report 2026", t2026)
        self.assertIn("1. Annual results 2024–2027", t2026)
        self.assertIn("2. Major agreements in 2026", t2026)
        self.assertIn("3. Major companies in 2026", t2026)
        self.assertIn("Company of 2026", t2026)
        self.assertNotIn("Deal of 2025", t2026)
        self.assertIn("€ 300", t2026)

        # 2025 report: annual results 2023-2026 (2023 is outside YEARS: empty column)
        t2025 = text(2025)
        self.assertIn("1. Annual results 2023–2026", t2025)
        self.assertIn("Deal of 2025", t2025)
        self.assertNotIn("Company of 2026", t2025)

    def test_autosave_ajax_and_title_content_separation(self):
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)

            # 1. AJAX auto-save on Annual results with distinct title and content
            res_ann = self.client.post(
                "/annual-results",
                data={
                    "value_bargaining_climate_2026": "",
                    "qual_bargaining_climate_2026": "rather favourable",
                    "title_outcome_reporting_2026": "Pensions and wage framework",
                    "content_outcome_reporting_2026": "A breakthrough was reached after multi-month tripartite discussions.",
                },
                headers={"X-Requested-With": "XMLHttpRequest"}
            )
            self.assertEqual(res_ann.status_code, 200)
            self.assertEqual(res_ann.json.get("status"), "ok")

            # Verify in GET request that title and content are distinct
            res_get = self.client.get("/annual-results")
            html = res_get.get_data(as_text=True)
            self.assertIn('value="Pensions and wage framework"', html)
            self.assertIn('A breakthrough was reached after multi-month tripartite discussions.', html)

            # 2. AJAX auto-save on Major agreements
            res_agr = self.client.post(
                "/major-agreements",
                data={
                    "year": "2026",
                    "company_name_0": "FinanceCorp SA",
                    "workers_affected_0": "3200",
                    "wage_increase_0": "3.8%",
                    "comment_title_0": "Stable deal",
                    "comment_content_0": "Concluded with high union satisfaction.",
                },
                headers={"X-Requested-With": "XMLHttpRequest"}
            )
            self.assertEqual(res_agr.status_code, 200)
            self.assertEqual(res_agr.json.get("status"), "ok")

            # 3. AJAX auto-save on Major companies
            res_comp = self.client.post(
                "/major-companies",
                data={
                    "year": "2026",
                    "company_name_0": "GlobalBank Ltd",
                    "workers_0": "5000",
                    "comment_title_0": "EWC meeting scheduled",
                    "comment_content_0": "Annual plenary scheduled for November.",
                },
                headers={"X-Requested-With": "XMLHttpRequest"}
            )
            self.assertEqual(res_comp.status_code, 200)
            self.assertEqual(res_comp.json.get("status"), "ok")

    def test_five_strikes_lockout_and_9999_pincode_blocked(self):
        test_user = "test-al-banking-1"
        orig_pin = "1234"
        try:
            # Ensure starting state
            set_user_pincode(test_user, orig_pin)
            clear_login_attempts(test_user)

            # 1. Pincode 9999 is always blocked
            res_9999 = self.client.post("/login", data={"user": test_user, "pincode": "9999"}, follow_redirects=True)
            self.assertIn("Invalid username or pincode", res_9999.get_data(as_text=True))
            clear_login_attempts(test_user)

            # 2. Attempt 4 failed logins with wrong pincode
            for i in range(4):
                res = self.client.post("/login", data={"user": test_user, "pincode": "0001"}, follow_redirects=True)
                self.assertIn("Invalid username or pincode", res.get_data(as_text=True))
                user_info = get_user(test_user)
                self.assertEqual(user_info["pincode"], orig_pin)

            # 3. Fifth failed attempt triggers lockout and sets pincode to 9999
            res_5 = self.client.post("/login", data={"user": test_user, "pincode": "0001"}, follow_redirects=True)
            html_5 = res_5.get_data(as_text=True)
            self.assertIn("contact the administrator for a new pincode", html_5)

            # Verify in users.csv that pincode is now 9999
            user_info = get_user(test_user)
            self.assertEqual(user_info["pincode"], "9999")
            self.assertTrue(is_user_blocked(test_user))

            # 4. Subsequent login attempt (even with original pin or 9999) is blocked with administrator contact message
            res_locked = self.client.post("/login", data={"user": test_user, "pincode": orig_pin}, follow_redirects=True)
            html_locked = res_locked.get_data(as_text=True)
            self.assertIn("contact the administrator for a new pincode", html_locked)

            # 5. Admin resets user pincode
            set_user_pincode(test_user, "4321")
            clear_login_attempts(test_user)
            res_restored = self.client.post("/login", data={"user": test_user, "pincode": "4321"}, follow_redirects=True)
            self.assertIn(f"Welcome, {test_user}!", res_restored.get_data(as_text=True))

        finally:
            # Restore original pin in users.csv
            set_user_pincode(test_user, orig_pin)
            clear_login_attempts(test_user)

    def test_survey_workflow_and_persistence(self):
        """Test survey saving, retrieving, and updating inputs without duplicating rows."""
        user = "BE-ACV"
        survey_id = "2026"

        # 1. Initial submission via direct model
        save_survey_response(
            survey_id=survey_id,
            username=user,
            organisation="ACV",
            country="Belgium",
            sector="finance-banking",
            q1_rating=5,
            q2_rating=4,
            q3_rating=5,
            q4_text="Initial feedback on navigation and ease-of-use.",
            hide_org=0,
            hide_sector=0,
            hide_country=0
        )

        resp = get_user_survey_response(survey_id, user)
        self.assertIsNotNone(resp)
        self.assertEqual(resp["q1_rating"], 5)
        self.assertEqual(resp["q2_rating"], 4)
        self.assertEqual(resp["q3_rating"], 5)
        self.assertEqual(resp["q4_text"], "Initial feedback on navigation and ease-of-use.")
        self.assertEqual(resp["country"], "Belgium")
        self.assertEqual(resp["sector"], "finance-banking")

        # 2. Update submission: changing ratings and text (must update existing record)
        save_survey_response(
            survey_id=survey_id,
            username=user,
            organisation="ACV",
            country="Belgium",
            sector="finance-banking",
            q1_rating=4,
            q2_rating=5,
            q3_rating=5,
            q4_text="Updated feedback with more detail.",
            hide_org=1,
            hide_sector=0,
            hide_country=0
        )

        resp2 = get_user_survey_response(survey_id, user)
        self.assertEqual(resp2["q1_rating"], 4)
        self.assertEqual(resp2["q2_rating"], 5)
        self.assertEqual(resp2["q4_text"], "Updated feedback with more detail.")
        self.assertEqual(resp2["hide_org"], 1)

        # Ensure only 1 record exists for this user and survey in the database
        from models import get_db
        with get_db() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM survey_responses WHERE survey_id = ? AND LOWER(TRIM(user)) = LOWER(TRIM(?))",
                (survey_id, user)
            ).fetchone()[0]
            self.assertEqual(count, 1)

    def test_survey_http_endpoints_and_ajax_autosave(self):
        """Test GET and POST on /survey including AJAX response with live summary."""
        with self.client:
            # Login as regular user
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)

            # GET /survey
            res_get = self.client.get("/survey")
            self.assertEqual(res_get.status_code, 200)
            html = res_get.get_data(as_text=True)
            self.assertIn("Ad hoc survey 2026", html)
            self.assertIn("Rate the accessibility of UNI-COMPASS", html)
            self.assertIn("Results", html)
            self.assertIn("Show organisation", html)
            self.assertIn("Show user", html)
            self.assertIn("Organisation", html)

            # POST /survey via AJAX
            res_post = self.client.post(
                "/survey?id=2026",
                data={
                    "q1_rating": "5",
                    "q2_rating": "5",
                    "q3_rating": "4",
                    "q4_text": "Live AJAX test comment from Belgium Finance.",
                    "show_org": "1",
                    "show_sector": "1",
                    "show_country": "1",
                },
                headers={"X-Requested-With": "XMLHttpRequest"}
            )
            self.assertEqual(res_post.status_code, 200)
            data = res_post.get_json()
            self.assertEqual(data.get("status"), "ok")
            self.assertIn("summary", data)
            summary = data["summary"]
            self.assertGreaterEqual(summary["total_responses"], 1)
            self.assertGreaterEqual(summary["avg_q1"], 1.0)
            self.assertTrue(any("Live AJAX test comment" in c["text"] for c in summary["comments"]))

    def test_survey_privacy_options_filtering(self):
        """Test that privacy checkboxes cleanly hide metadata in get_survey_feedback_summary."""
        survey_id = "2026"
        user1 = "test-be-finance-1"
        user2 = "test-be-finance-2"
        user3 = "test-be-finance-3"

        try:
            # User 1: Show all (hide_org=0, hide_sector=0, hide_country=0, hide_user=0)
            save_survey_response(
                survey_id=survey_id, username=user1, organisation="Test BE Banking 1", country="Belgium", sector="finance-banking",
                q1_rating=5, q4_text="All visible comment.", hide_org=0, hide_sector=0, hide_country=0, hide_user=0
            )

            # User 2: Hide organisation and user
            save_survey_response(
                survey_id=survey_id, username=user2, organisation="Test BE Banking 2", country="Belgium", sector="finance-banking",
                q1_rating=4, q4_text="Secret org comment.", hide_org=1, hide_sector=0, hide_country=0, hide_user=1
            )

            # User 3: Hide all (fully anonymous)
            save_survey_response(
                survey_id=survey_id, username=user3, organisation="Test BE Banking 3", country="Belgium", sector="finance-banking",
                q1_rating=3, q4_text="Fully private comment.", hide_org=1, hide_sector=1, hide_country=1, hide_user=1
            )

            summary = get_survey_feedback_summary(survey_id)
            comments_by_text = {c["text"]: c for c in summary["comments"]}

            # Check User 1
            c1 = comments_by_text.get("All visible comment.")
            self.assertIsNotNone(c1)
            self.assertEqual(c1["organisation"], "Test BE Banking 1")
            self.assertEqual(c1["sector"], "Banking (Finance)")
            self.assertEqual(c1["country"], "Belgium")
            self.assertEqual(c1["user"], "test-be-finance-1")
            self.assertFalse(c1["is_anonymous"])

            # Check User 2
            c2 = comments_by_text.get("Secret org comment.")
            self.assertIsNotNone(c2)
            self.assertEqual(c2["organisation"], "")  # masked
            self.assertEqual(c2["sector"], "Banking (Finance)")
            self.assertEqual(c2["country"], "Belgium")
            self.assertEqual(c2["user"], "")  # masked
            self.assertFalse(c2["is_anonymous"])

            # Check User 3
            c3 = comments_by_text.get("Fully private comment.")
            self.assertIsNotNone(c3)
            self.assertEqual(c3["organisation"], "")
            self.assertEqual(c3["sector"], "")
            self.assertEqual(c3["country"], "")
            self.assertEqual(c3["user"], "")
            self.assertTrue(c3["is_anonymous"])
        finally:
            from models import get_db
            with get_db() as db:
                db.execute("DELETE FROM survey_responses WHERE user IN (?, ?, ?)", (user1, user2, user3))
                db.commit()

    def test_survey_admin_table_backups(self):
        """Test that survey_responses is exported together with the tables from the admin page."""
        backup_user = "test-be-finance-1"
        try:
            # Ensure at least one response exists
            save_survey_response(
                survey_id="2026", username=backup_user, organisation="Test BE Banking 1", country="Belgium", sector="finance-banking",
                q1_rating=5, q2_rating=4, q3_rating=5, q4_text="Backup test comment."
            )
            export_all()

            with self.client:
                # 1. Regular user on /export should NOT see survey_responses.csv in their files list
                self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
                res_user = self.client.get("/export")
                self.assertEqual(res_user.status_code, 200)
                self.assertNotIn("survey_responses.csv", res_user.get_data(as_text=True))

                # Regular user cannot download survey_responses.csv directly
                res_forbidden = self.client.get("/export/download/survey_responses.csv")
                self.assertEqual(res_forbidden.status_code, 403)

            with self.client:
                # 2. Admin downloads CSV backup ZIP: survey_responses.csv must be included
                self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
                res_csv = self.client.get("/admin/download-csv")
                self.assertEqual(res_csv.status_code, 200)
                from zipfile import ZipFile
                from io import BytesIO
                with ZipFile(BytesIO(res_csv.data), "r") as zf:
                    self.assertIn("survey_responses.csv", zf.namelist())

                # 3. Admin downloads XLSX backup: survey_responses worksheet must be included
                res_xlsx = self.client.get("/admin/download-xlsx")
                self.assertEqual(res_xlsx.status_code, 200)
                from openpyxl import load_workbook
                wb = load_workbook(BytesIO(res_xlsx.data))
                self.assertIn("survey_responses", wb.sheetnames)

                # 4. Admin downloads all tables ZIP: survey_responses.csv must be included
                res_zip = self.client.get("/admin/download-zip")
                self.assertEqual(res_zip.status_code, 200)
                with ZipFile(BytesIO(res_zip.data), "r") as zf:
                    self.assertIn("survey_responses.csv", zf.namelist())
        finally:
            from models import get_db
            with get_db() as db:
                db.execute("DELETE FROM survey_responses WHERE user = ?", (backup_user,))
                db.commit()

    def test_survey_feature_toggle(self):
        """Test that setting ENABLE_SURVEY=False disables the route and hides the tab."""
        import app as app_module
        orig_val = app_module.ENABLE_SURVEY
        try:
            app_module.ENABLE_SURVEY = False
            with self.client:
                self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)

                # Navigation should not show 'Ad hoc survey'
                home_res = self.client.get("/home")
                self.assertNotIn("Ad hoc survey", home_res.get_data(as_text=True))

                # Visiting /survey should redirect to home
                survey_res = self.client.get("/survey", follow_redirects=False)
                self.assertEqual(survey_res.status_code, 302)
                self.assertIn("/home", survey_res.headers.get("Location", ""))
        finally:
            app_module.ENABLE_SURVEY = orig_val

    def test_global_save_button_and_banner_toggle(self):
        """Test that ENABLE_SAVE_BUTTON controls visibility of save buttons and flash banners across all pages."""
        import app as app_module
        orig_val = app_module.ENABLE_SAVE_BUTTON
        try:
            # 1. By default (toggle off), save buttons and flash banners are suppressed across all pages
            app_module.ENABLE_SAVE_BUTTON = False
            with self.client:
                self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)

                # Survey page
                res = self.client.get("/survey")
                self.assertNotIn('class="row-btn row-btn-save"', res.get_data(as_text=True))
                post_res = self.client.post("/survey?id=2026", data={"q1_rating": "4"}, follow_redirects=True)
                self.assertNotIn("Your survey response has been saved.", post_res.get_data(as_text=True))

                # Annual results page
                res_ann = self.client.get("/annual-results")
                self.assertNotIn('<button type="submit" class="row-btn row-btn-save">Save</button>', res_ann.get_data(as_text=True))
                post_ann = self.client.post("/annual-results", data={}, follow_redirects=True)
                self.assertNotIn("Annual results saved for", post_ann.get_data(as_text=True))

                # Major agreements page
                res_ag = self.client.get("/major-agreements")
                self.assertNotIn('<button type="submit" class="row-btn row-btn-save">Save</button>', res_ag.get_data(as_text=True))
                post_ag = self.client.post("/major-agreements", data={"year": "2026"}, follow_redirects=True)
                self.assertNotIn("Major agreements saved for", post_ag.get_data(as_text=True))

                # Major companies page
                res_co = self.client.get("/major-companies")
                self.assertNotIn('<button type="submit" class="row-btn row-btn-save">Save</button>', res_co.get_data(as_text=True))
                post_co = self.client.post("/major-companies", data={"year": "2026"}, follow_redirects=True)
                self.assertNotIn("Major companies saved for", post_co.get_data(as_text=True))

            # 2. When toggle is on, save buttons are shown without banners or explanation text
            app_module.ENABLE_SAVE_BUTTON = True
            with self.client:
                self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)

                # Survey page: save button present, no reassurance explanation, no flash banner on save
                res = self.client.get("/survey")
                self.assertIn('class="row-btn row-btn-save"', res.get_data(as_text=True))
                self.assertNotIn("Inputs are saved to your account", res.get_data(as_text=True))
                post_res = self.client.post("/survey?id=2026", data={"q1_rating": "5"}, follow_redirects=True)
                self.assertNotIn("Your survey response has been saved.", post_res.get_data(as_text=True))

                # Annual results page: save button present, no flash banner on save
                res_ann = self.client.get("/annual-results")
                self.assertIn('<button type="submit" class="row-btn row-btn-save">Save</button>', res_ann.get_data(as_text=True))
                post_ann = self.client.post("/annual-results", data={}, follow_redirects=True)
                self.assertNotIn("Annual results saved for", post_ann.get_data(as_text=True))
        finally:
            app_module.ENABLE_SAVE_BUTTON = orig_val

    def test_home_logos_and_conditional_survey_link(self):
        """Test that logos are served and survey link appears conditionally on home page."""
        # 1. Verify logos endpoints serve actual images
        res_hiva = self.client.get("/logos/HIVA_RGB_LOGO_ENG.png")
        self.assertEqual(res_hiva.status_code, 200)
        self.assertIn("image/png", res_hiva.mimetype)

        res_uni = self.client.get("/logos/Uni-Global-Europa-Logo-LANDSCAPE-CMYK-297x300.jpg")
        self.assertEqual(res_uni.status_code, 200)
        self.assertIn("image/jpeg", res_uni.mimetype)

        # 2. When logged in and ENABLE_SURVEY=True: logos and survey link are both present
        import app as app_module
        orig_val = app_module.ENABLE_SURVEY
        try:
            app_module.ENABLE_SURVEY = True
            with self.client:
                self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
                home_res = self.client.get("/home")
                self.assertEqual(home_res.status_code, 200)
                html = home_res.get_data(as_text=True)
                self.assertIn("HIVA_RGB_LOGO_ENG.png", html)
                self.assertIn("Uni-Global-Europa-Logo-LANDSCAPE-CMYK-297x300.jpg", html)
                self.assertIn("To provide general feedback", html)
                self.assertIn('href="/survey"', html)

            # 3. When ENABLE_SURVEY=False: logos remain, but survey link and sentence are hidden
            app_module.ENABLE_SURVEY = False
            with self.client:
                self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
                home_res2 = self.client.get("/home")
                self.assertEqual(home_res2.status_code, 200)
                html2 = home_res2.get_data(as_text=True)
                self.assertIn("HIVA_RGB_LOGO_ENG.png", html2)
                self.assertIn("Uni-Global-Europa-Logo-LANDSCAPE-CMYK-297x300.jpg", html2)
                self.assertNotIn("To provide general feedback", html2)
                self.assertNotIn('href="/survey"', html2)
        finally:
            app_module.ENABLE_SURVEY = orig_val

    def test_triple_test_users_auth_and_session(self):
        """Verify that test triplets for countries and sectors authenticate with pincode 1234.
        The former Finance test accounts are now banking and insurances accounts."""
        from auth import authenticate, load_countries

        # 1. Verify countries.csv loading
        countries = load_countries()
        self.assertGreaterEqual(len(countries), 44)
        country_dict = {c["code"].lower(): c["country"] for c in countries}
        self.assertIn("at", country_dict)
        self.assertEqual(country_dict["at"], "Austria")
        self.assertIn("be", country_dict)
        self.assertEqual(country_dict["be"], "Belgium")

        # 2. Check representative triplets requested by user:
        sample_users = [
            ("test-at-banking-1", "Austria", "finance-banking", "finance-banking"),
            ("test-at-insurances-2", "Austria", "finance-insurance", "finance-insurance"),
            ("test-at-banking-3", "Austria", "finance-banking", "finance-banking"),
            ("test-at-commerce-1", "Austria", "commerce-food-retail", "commerce-food-retail"),
            ("test-at-ict-1", "Austria", "icts-telecom", "icts-telecom"),
            ("test-be-banking-1", "Belgium", "finance-banking", "finance-banking"),
            ("test-be-commerce-1", "Belgium", "commerce-food-retail", "commerce-food-retail"),
            ("test-be-ict-1", "Belgium", "icts-telecom", "icts-telecom"),
            ("test-de-insurances-1", "Germany", "finance-insurance", "finance-insurance"),
            ("test-fr-commerce-1", "France", "commerce-food-retail", "commerce-food-retail"),
            ("test-uk-banking-1", "United Kingdom", "finance-banking", "finance-banking"),
        ]

        for uname, expected_country, expected_sector, expected_session_sector in sample_users:
            user_dict = authenticate(uname, "1234")
            self.assertIsNotNone(user_dict, f"Failed to authenticate {uname}")
            self.assertEqual(user_dict["pincode"], "1234")
            self.assertEqual(user_dict["country"], expected_country)
            self.assertEqual(user_dict["sector"], expected_sector)
            self.assertFalse(user_dict["is_admin"])

            # Test login via web client
            with self.client:
                res = self.client.post("/login", data={"user": uname, "pincode": "1234"}, follow_redirects=True)
                self.assertEqual(res.status_code, 200)
                from flask import session
                self.assertEqual(session.get("user"), uname)
                self.assertEqual(session.get("country"), expected_country)
                self.assertEqual(session.get("sector"), expected_session_sector)

    def test_volume_and_local_data_resolution(self):
        """Verify local data resolution, CaaS deployment marker behavior, and automatic volume seeding."""
        import tempfile
        import shutil
        from config import _resolve_data_dir, is_caas_deployment, BASE_DIR
        from auth import _ensure_users_csv, _ensure_countries_csv
        import auth as auth_module

        # Clean env
        env_keys = ["CAAS_DEPLOYED", "CAAS_ENV", "DEPLOYMENT_ENV", "USE_CAAS_VOLUME", "CAAS_VOLUME_PATH", "DATA_DIR"]
        orig_env = {k: os.environ.get(k) for k in env_keys}

        try:
            for k in env_keys:
                if k in os.environ:
                    del os.environ[k]

            # 1. Without CaaS deployment marker (e.g. running in Anaconda or standalone container):
            # Must strictly use the local data directory
            self.assertFalse(is_caas_deployment())
            self.assertEqual(_resolve_data_dir(), os.path.join(BASE_DIR, "data"))

            # Even if DATA_DIR is set, without CaaS marker it stays in local directory
            os.environ["DATA_DIR"] = "/tmp/should_be_ignored_without_marker"
            self.assertFalse(is_caas_deployment())
            self.assertEqual(_resolve_data_dir(), os.path.join(BASE_DIR, "data"))

            # 2. When CaaS deployment marker is present via environment variable:
            temp_volume = tempfile.mkdtemp(prefix="unicompass_caas_vol_")
            try:
                os.environ["CAAS_DEPLOYED"] = "1"
                os.environ["DATA_DIR"] = temp_volume
                self.assertTrue(is_caas_deployment())
                self.assertEqual(_resolve_data_dir(), os.path.abspath(temp_volume))

                # 3. Test volume seed copying when CaaS volume is initially empty
                orig_users_csv = auth_module.USERS_CSV
                orig_countries_csv = auth_module.COUNTRIES_CSV
                orig_data_dir = auth_module.DATA_DIR
                try:
                    auth_module.DATA_DIR = temp_volume
                    auth_module.USERS_CSV = os.path.join(temp_volume, "users.csv")
                    auth_module.COUNTRIES_CSV = os.path.join(temp_volume, "countries.csv")
                    self.assertFalse(os.path.exists(auth_module.USERS_CSV))
                    self.assertFalse(os.path.exists(auth_module.COUNTRIES_CSV))

                    # Seeding should automatically copy from BASE_DIR/data
                    resolved_users_csv = _ensure_users_csv()
                    resolved_countries_csv = _ensure_countries_csv()
                    self.assertTrue(os.path.exists(resolved_users_csv))
                    self.assertTrue(os.path.exists(resolved_countries_csv))

                    # Confirm the seeded users.csv has the expected columns
                    with open(resolved_users_csv, "r", encoding="utf-8") as f:
                        self.assertEqual(f.readline().strip(), "user,pincode,organisation,is_admin,country,sector")

                    # Confirm seeded countries include Austria and Belgium
                    with open(resolved_countries_csv, "r", encoding="utf-8") as f:
                        content = f.read()
                        self.assertIn("Austria,AT", content)
                        self.assertIn("Belgium,BE", content)
                finally:
                    auth_module.USERS_CSV = orig_users_csv
                    auth_module.COUNTRIES_CSV = orig_countries_csv
                    auth_module.DATA_DIR = orig_data_dir
            finally:
                shutil.rmtree(temp_volume, ignore_errors=True)

            # 4. When CaaS deployment marker is present via marker file:
            del os.environ["CAAS_DEPLOYED"]
            if "DATA_DIR" in os.environ:
                del os.environ["DATA_DIR"]
            marker_file = os.path.join(BASE_DIR, ".caas_marker")
            try:
                with open(marker_file, "w") as f:
                    f.write("deployed")
                self.assertTrue(is_caas_deployment())
            finally:
                if os.path.exists(marker_file):
                    os.remove(marker_file)
        finally:
            for k, v in orig_env.items():
                if v is not None:
                    os.environ[k] = v
                elif k in os.environ:
                    del os.environ[k]


    def test_sectors_and_countries_filtering_and_database_integrity(self):
        """Verify sectors are restricted to the nine subsectors, countries match countries.csv, and DB has no unlinked data."""
        from auth import get_all_sectors, load_users, load_countries, authenticate, get_all_org_sector_combinations, parse_sectors
        from config import ALLOWED_SECTORS
        import sqlite3
        from config import DATABASE

        # 1. Allowed sectors
        self.assertEqual(get_all_sectors(), ["commerce-fast-fashion", "commerce-food-retail", "finance-banking", "finance-insurance", "icts-telecom"])
        self.assertEqual(ALLOWED_SECTORS, ["commerce-fast-fashion", "commerce-food-retail", "finance-banking", "finance-insurance", "icts-telecom"])

        # 2. Users validation
        countries = {c["country"] for c in load_countries()} | {"Europe"}
        users = load_users()
        valid_orgs = {u["organisation"] for u in users}
        valid_users = {u["user"] for u in users}

        for u in users:
            self.assertIn(u["country"], countries, f"User {u['user']} has invalid country {u['country']}")
            if u["is_admin"] or u["sector"].lower() in ("all", "uni"):
                pass
            else:
                self.assertTrue(parse_sectors(u["sector"]), f"User {u['user']} has no allowed sector in {u['sector']}")

        # 3. Authenticate sector assignment
        admin_auth = authenticate("admin", "1984")
        self.assertIsNotNone(admin_auth)
        self.assertEqual(admin_auth["sectors"], ["UNI"] + ["commerce-fast-fashion", "commerce-food-retail", "finance-banking", "finance-insurance", "icts-telecom"])

        user_auth = authenticate("BE-ACV", "1234")
        self.assertIsNotNone(user_auth)
        self.assertEqual(user_auth["sectors"], ["finance-banking", "finance-insurance"])

        # 4. Combinations
        combos = get_all_org_sector_combinations()
        for c in combos:
            self.assertIn(c["sector"], ALLOWED_SECTORS + ["UNI"])  # UNI: testers' fictional sector
            self.assertIn(c["organisation"], valid_orgs)

        # 5. Database data links (read-only: never modify the live database from a test)
        conn = sqlite3.connect(DATABASE)
        cursor = conn.cursor()
        for table in ["agreements", "companies", "annual_results"]:
            rows = cursor.execute(f"SELECT organisation, sector FROM {table}").fetchall()
            for org, sec in rows:
                self.assertIn(org, valid_orgs, f"Unlinked organisation {org} in {table}")
                self.assertIn(sec, ALLOWED_SECTORS + ["UNI", ""], f"Invalid sector {sec} in {table}")

        survey_rows = cursor.execute("SELECT user, organisation, country, sector FROM survey_responses").fetchall()
        for u, org, cnt, sec in survey_rows:
            self.assertIn(u, valid_users)
            self.assertIn(org, valid_orgs | {""})
            self.assertIn(sec, ALLOWED_SECTORS + ["UNI", ""])
            self.assertIn(cnt, countries | {""})

        conn.close()

    def test_survey_table_alignment_and_background(self):
        """Verify survey table styles specify top-left alignment and transparent background."""
        from config import BASE_DIR
        css_path = os.path.join(BASE_DIR, "static", "css", "survey.css")
        self.assertTrue(os.path.exists(css_path))
        with open(css_path, "r", encoding="utf-8") as f:
            css_text = f.read()

        # Check alignment and transparent background rules
        self.assertIn("text-align: left !important;", css_text)
        self.assertIn("vertical-align: top !important;", css_text)
        self.assertIn("background: transparent !important;", css_text)
        self.assertIn("background: transparent;", css_text)

        # Render survey page
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            res = self.client.get("/survey")
            self.assertEqual(res.status_code, 200)
            html = res.get_data(as_text=True)
            self.assertIn('survey-table', html)
            self.assertIn('class="q-content-cell"', html)
            self.assertIn('class="q-result-cell"', html)

    def test_dual_top_bars_and_cascading_context(self):
        """Verify two top bars layout, user vs admin dropdowns, and cascading context resolution."""
        # 1. Affiliate with two sectors (BE-ACV: Belgium, ACV, Banking and Insurances)
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            res = self.client.get("/home")
            self.assertEqual(res.status_code, 200)
            html = res.get_data(as_text=True)

            # Check Upper bar (.topbar-identity) and Lower bar (.nav)
            self.assertIn('class="topbar-identity"', html)
            self.assertIn('class="topbar-brand">UNI-COMPASS</a>', html)
            self.assertIn('class="nav"', html)
            self.assertIn('class="nav-inner"', html)

            # Standard user has single country, sector, organisation -> rendered as pills, not dropdowns
            self.assertIn('class="topbar-pill"', html)
            self.assertIn('BE-ACV', html)
            self.assertIn('ACV', html)
            self.assertIn('Belgium', html)
            # BE-ACV has two rows (Banking, Insurances), so the sector is a dropdown with both
            self.assertIn('id="sectorMenu"', html)
            self.assertIn('finance-banking', html)
            self.assertIn('finance-insurance', html)
            # Account button: type "Affiliate"; menu with the handle and logout, no act-as list
            self.assertIn('>Affiliate</span>', html)
            self.assertIn('id="accountMenu"', html)
            self.assertNotIn('class="account-list"', html)
            self.assertNotIn('class="topbar-auth-link"', html)

        # 2. Admin user (all countries, sectors, organisations)
        with self.client:
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)
            res_admin = self.client.get("/home")
            self.assertEqual(res_admin.status_code, 200)
            html_admin = res_admin.get_data(as_text=True)

            # Account button: type "Admin", with the act-as list in its menu
            self.assertIn('>Admin</span>', html_admin)
            self.assertIn('class="account-list"', html_admin)

            # Developper login check
            self.client.get("/logout", follow_redirects=True)
            self.client.post("/login", data={"user": "developper", "pincode": "1984"}, follow_redirects=True)
            res_dev = self.client.get("/home")
            self.assertEqual(res_dev.status_code, 200)
            html_dev = res_dev.get_data(as_text=True)
            self.assertIn('developper <span class="account-type">admin</span>', html_dev)

            # Re-login as admin for next assertions
            self.client.get("/logout", follow_redirects=True)
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)

            # Country and Sector should be dropdowns
            self.assertIn('id="countryMenu"', html_admin)
            self.assertIn('id="sectorMenu"', html_admin)
            self.assertIn('HIVA KU Leuven', html_admin)

            # 3. Cascading context switching
            # Switch country to Belgium (which has multiple organizations)
            res_be = self.client.get("/set-context?country=Belgium", follow_redirects=True)
            self.assertEqual(res_be.status_code, 200)
            with self.client.session_transaction() as sess:
                self.assertEqual(sess.get("country"), "Belgium")
                from auth import organisation_country
                self.assertEqual(organisation_country(sess.get("org") or sess.get("view_org")), "Belgium")

            # Verify in page HTML that organisation is now a dropdown and only Belgian Commerce organisations appear
            html_be = res_be.get_data(as_text=True)
            self.assertIn('id="orgMenu"', html_be)
            self.assertIn("Test BE Commerce 1", html_be)
            # French or Italian orgs should NOT appear in the Belgian org dropdown
            self.assertNotIn(">Test FR Commerce 1<", html_be)
            self.assertNotIn(">Test IT Commerce 1<", html_be)

            # Switch sector to Banking while in Belgium
            res_be_fin = self.client.get("/set-context?sector=finance-banking", follow_redirects=True)
            self.assertEqual(res_be_fin.status_code, 200)
            html_be_fin = res_be_fin.get_data(as_text=True)
            # ACV covers Banking and Insurances in Belgium, so it must now appear in the org dropdown
            self.assertIn("ACV", html_be_fin)
            self.assertNotIn(">Test FR Banking 1<", html_be_fin)

    def test_admin_survey_post_as_affiliate_and_unaffiliated(self):
        with self.client:
            # Login as admin
            self.client.post("/login", data={"user": "admin", "pincode": "1984"}, follow_redirects=True)

            # 1. Admin's own organisation (HIVA KU Leuven) is always in available_orgs even in Belgium / Banking
            res_ctx = self.client.get("/set-context?country=Belgium&sector=finance-banking", follow_redirects=True)
            self.assertEqual(res_ctx.status_code, 200)
            html_ctx = res_ctx.get_data(as_text=True)
            self.assertIn("HIVA KU Leuven", html_ctx)
            # "Europe" and "UNI" should be present in menus for admin
            self.assertIn(">Europe<", html_ctx)
            self.assertIn(">UNI<", html_ctx)
            # Organisation menu has None for unaffiliated
            self.assertIn(">None<", html_ctx)

            # 2. Act as the affiliate BE-ACV and answer the survey as that account
            self.client.get("/act-as?user=BE-ACV&next=/survey", follow_redirects=True)
            post_survey = self.client.post("/survey?id=2026", data={
                "q1_rating": "5", "q2_rating": "4", "q3_rating": "5",
                "q4_text": "Saved by admin for ACV",
                "show_org": "1", "show_sector": "1", "show_country": "1", "show_user": "1",
            }, follow_redirects=True)
            self.assertEqual(post_survey.status_code, 200)
            resp = get_user_survey_response("2026", "BE-ACV")
            self.assertIsNotNone(resp)
            self.assertEqual(resp["organisation"], "ACV")
            self.assertEqual(resp["q4_text"], "Saved by admin for ACV")

            # 3. Back to the admin account: the admin answers as itself (own organisation, Europe, UNI)
            self.client.get("/act-as?user=admin", follow_redirects=True)
            with self.client.session_transaction() as sess:
                self.assertTrue(sess.get("is_admin"))
                self.assertEqual(sess.get("user"), "admin")
                self.assertEqual(sess.get("organisation"), "HIVA KU Leuven")
                self.assertEqual(sess.get("country"), "Europe")
                self.assertEqual(sess.get("sector"), "UNI")
            self.client.get("/set-context?org=ACV", follow_redirects=True)  # viewing another org does not matter
            post_admin = self.client.post("/survey?id=2026", data={
                "q1_rating": "3", "q2_rating": "3", "q3_rating": "3",
                "q4_text": "Admin survey note",
                "show_org": "1", "show_sector": "1", "show_country": "1", "show_user": "1",
            }, follow_redirects=True)
            self.assertEqual(post_admin.status_code, 200)
            resp_admin = get_user_survey_response("2026", "admin")
            self.assertEqual(resp_admin["q4_text"], "Admin survey note")
            self.assertEqual(resp_admin["organisation"], "HIVA KU Leuven")
            self.assertEqual(resp_admin["country"], "Europe")
            self.assertEqual(resp_admin["sector"], "UNI")
            resp_aff = get_user_survey_response("2026", "BE-ACV")
            self.assertEqual(resp_aff["q4_text"], "Saved by admin for ACV")

            # 6. Unaffiliated admin (Organisation: None, Country: None, Sector: None)
            res_none = self.client.get("/set-context?org=None", follow_redirects=True)
            self.assertEqual(res_none.status_code, 200)
            res_survey_none = self.client.get("/survey")
            self.assertIn("Viewing as: <strong>Unaffiliated (Admin)</strong>", res_survey_none.get_data(as_text=True))

            post_none = self.client.post("/survey?id=2026", data={
                "q1_rating": "4",
                "q2_rating": "4",
                "q3_rating": "4",
                "q4_text": "Unaffiliated admin note",
                "show_org": "1",
                "show_user": "1",
            }, follow_redirects=True)
            self.assertEqual(post_none.status_code, 200)

            resp_none = get_user_survey_response("2026", "admin")
            self.assertEqual(resp_none["q4_text"], "Unaffiliated admin note")
            self.assertEqual(resp_none["organisation"], "")

            # 7. When affiliate logs in, they see the response saved for them
            self.client.get("/logout", follow_redirects=True)
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            res_aff_survey = self.client.get("/survey")
            html_aff_survey = res_aff_survey.get_data(as_text=True)
            self.assertIn("Saved by admin for ACV", html_aff_survey)

    # ------------------------------------------------------------------
    # Pilot follow-up (December 2026): definitions, sectors, help pop-up
    # ------------------------------------------------------------------

    def test_parse_sectors_single_value_no_aliases(self):
        from auth import parse_sectors
        self.assertEqual(parse_sectors("Finance-Insurance"), ["finance-insurance"])
        self.assertEqual(parse_sectors("Insurances"), [])
        self.assertEqual(parse_sectors("Finance"), [])
        self.assertEqual(parse_sectors("commerce-food-retail,finance-insurance"), [])
        self.assertEqual(parse_sectors("UNI"), [])

    def test_cleared_annual_cell_is_missing_and_zero_is_kept(self):
        """Zero means a zero amount; clearing a cell stores a missing value."""
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            self.client.post("/annual-results", data={
                "value_lump_sum_2025": "0",
                "value_median_monthly_wage_2025": "3100",
            }, headers={"X-Requested-With": "XMLHttpRequest"})
            saved = get_annual_results("ACV", [2025], sector="finance-banking")
            self.assertEqual(saved[("lump_sum", 2025)]["value"], 0)
            self.assertEqual(saved[("median_monthly_wage", 2025)]["value"], 3100)

            # Clear the wage; the lump sum is not in this request and must stay untouched
            self.client.post("/annual-results", data={"value_median_monthly_wage_2025": ""},
                             headers={"X-Requested-With": "XMLHttpRequest"})
            saved = get_annual_results("ACV", [2025], sector="finance-banking")
            self.assertNotIn(("median_monthly_wage", 2025), saved)
            self.assertEqual(saved[("lump_sum", 2025)]["value"], 0)

    def test_agreement_duration_in_years(self):
        from app import parse_duration
        from models import format_duration
        self.assertEqual(parse_duration("2"), 2)
        self.assertEqual(parse_duration("1,5"), 1.5)
        self.assertIsNone(parse_duration("3-5 years"))
        self.assertIsNone(parse_duration(""))
        self.assertEqual(format_duration("1"), "1 year")
        self.assertEqual(format_duration("4"), "4 years")
        self.assertEqual(format_duration("1.5"), "1.5 years")
        self.assertEqual(format_duration("+5 years"), "")
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            self.client.post("/major-agreements", data={
                "year": "2024", "company_name_0": "Duration test", "duration_0": "4",
            }, headers={"X-Requested-With": "XMLHttpRequest"})
            rows = get_agreements("ACV", 2024, sector="finance-banking")
            self.assertEqual([r["duration"] for r in rows if r["company_name"] == "Duration test"], [4])

    def test_year_timeline_and_combination_option(self):
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            save_companies("ACV", 2025, [{"company_name": "Timeline Co", "agreement": "Combination"}], sector="finance-banking")
            html = self.client.get("/major-companies?year=2026").get_data(as_text=True)
            self.assertIn('value="Combination"', html)
            self.assertIn('year-pill active', html)
            self.assertIn('aria-current="true"', html)
            # 2025 holds an entry, so its pill carries the data marker
            self.assertRegex(html, r'class="year-pill has-data"\s+title="Entries saved for 2025"')
            html_ag = self.client.get("/major-agreements?year=2025").get_data(as_text=True)
            self.assertIn('name="duration_0"', html_ag)

    def test_assistance_popup_and_documents(self):
        import app as app_module
        from config import DOCUMENTS_DIR
        doc_path = os.path.join(DOCUMENTS_DIR, "unicompass_ai_prompt.txt")
        existed = os.path.exists(doc_path)
        try:
            if not existed:
                with open(doc_path, "w", encoding="utf-8") as f:
                    f.write("prompt")
            with self.client:
                self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
                html = self.client.get("/home").get_data(as_text=True)
                self.assertIn('id="assistanceBackdrop"', html)
                self.assertIn('class="topbar-help-btn"', html)
                self.assertIn("/documents/unicompass_ai_prompt.txt", html)
                self.assertIn(app_module.SUPPORT_EMAIL, html)
                res_doc = self.client.get("/documents/unicompass_ai_prompt.txt")
                self.assertEqual(res_doc.status_code, 200)
                res_doc.close()
                # Bundled documents in documents/ of the repository are served too
                res_q = self.client.get("/documents/unicompass_questionnaire.pdf")
                self.assertEqual(res_q.status_code, 200)
                res_q.close()
                # Only listed help documents are served
                self.assertEqual(self.client.get("/documents/users.csv").status_code, 404)
                self.assertEqual(self.client.get("/documents/..%2Fusers.csv").status_code, 404)
            # Logged out: no access
            self.client.get("/logout")
            self.assertEqual(self.client.get("/documents/unicompass_ai_prompt.txt").status_code, 302)
        finally:
            if not existed and os.path.exists(doc_path):
                os.remove(doc_path)

    def test_median_labels_in_pages_and_pdf(self):
        from models import generate_pdf_report, ANNUAL_VARIABLES_EXPORT
        self.assertIn(("median_monthly_wage", "Median full-time monthly wage"), ANNUAL_VARIABLES_EXPORT)
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            html = self.client.get("/annual-results").get_data(as_text=True)
            self.assertIn("Median full-time monthly wage", html)
            self.assertIn('name="value_median_pay_increase_2026"', html)
            self.assertNotIn("avg_monthly_wage", html)
        self.assertTrue(generate_pdf_report(organisation="ACV", sector="finance-banking", year=2026).startswith(b"%PDF-"))

    def test_years_start_in_2024_and_example_tab_removed(self):
        from config import YEARS
        self.assertEqual(YEARS, [2024, 2025, 2026, 2027])
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            html = self.client.get("/annual-results").get_data(as_text=True)
            self.assertIn('name="value_median_pay_increase_2024"', html)
            self.assertNotIn("_2023", html)
            self.assertNotIn(">Example<", html)
            self.assertEqual(self.client.get("/example").status_code, 404)

    def test_notes_shared_across_pages_and_word_limits(self):
        from models import get_notes, limit_words
        self.assertEqual(limit_words("a b  c\nd e", 3), "a b  c")
        self.assertEqual(limit_words("a b", 5), "a b")
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            ajax = {"X-Requested-With": "XMLHttpRequest"}
            # Notes posted with a data page are stored per organisation and sector and shown on every page
            self.client.post("/major-companies", data={"year": "2026", "notes": "Shared note"}, headers=ajax)
            self.assertEqual(get_notes("ACV", "finance-banking"), "Shared note")
            self.assertNotIn('id="notesPanel"', self.client.get("/survey").get_data(as_text=True))
            for path in ("/home", "/annual-results", "/major-agreements", "/major-companies"):
                html = self.client.get(path).get_data(as_text=True)
                self.assertIn('id="notesPanel"', html, path)
                self.assertIn("Shared note</textarea>", html, path)
                self.assertIn("Notes are visible to the administrators", html, path)
                self.assertIn('class="row-btn notes-toggle"', html, path)
            # The home page saves through /notes; 1000 words at most
            self.client.post("/notes", data={"notes": " ".join(["w"] * 1200)}, headers=ajax)
            self.assertEqual(len(get_notes("ACV", "finance-banking").split()), 1000)
            # A post without the notes field leaves the notes alone; an empty field deletes them
            self.client.post("/annual-results", data={"value_lump_sum_2025": "1"}, headers=ajax)
            self.assertEqual(len(get_notes("ACV", "finance-banking").split()), 1000)
            self.client.post("/notes", data={"notes": ""}, headers=ajax)
            self.assertEqual(get_notes("ACV", "finance-banking"), "")
            # Other free-text fields: 100 words
            self.client.post("/major-agreements", data={
                "year": "2026", "company_name_0": "Limit test",
                "comment_title_0": "T", "comment_content_0": " ".join(["c"] * 150),
            }, headers=ajax)
            row = [r for r in get_agreements("ACV", 2026, sector="finance-banking") if r["company_name"] == "Limit test"][0]
            self.assertEqual(len(row["comment"].split("\n", 1)[1].split()), 100)
            self.client.post("/annual-results", data={"comment_lump_sum_2025": " ".join(["x"] * 150)}, headers=ajax)
            saved = get_annual_results("ACV", [2025], sector="finance-banking")
            self.assertEqual(len(saved[("lump_sum", 2025)]["comment"].split()), 100)

    def test_survey_post_without_answers_creates_no_response(self):
        with self.client:
            self.client.post("/login", data={"user": "TK-ORG-ICT", "pincode": "1234"}, follow_redirects=True)
            self.client.post("/survey?id=2026", data={"show_org": "1"}, headers={"X-Requested-With": "XMLHttpRequest"})
            self.assertIsNone(get_user_survey_response("2026", "TK-ORG-ICT"))

    def test_figures_are_stored_as_numbers_and_zero_is_kept(self):
        import sqlite3
        from config import DATABASE
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            ajax = {"X-Requested-With": "XMLHttpRequest"}
            self.client.post("/annual-results", data={
                "value_median_monthly_wage_2024": "2.500", "value_lump_sum_2024": "0",
                "value_median_pay_increase_2024": "3,25", "value_multi_employer_agreements_2024": "0",
                "value_collective_bargaining_coverage_2024": "140", "value_inflation_rate_2024": "-0.5",
            }, headers=ajax)
            saved = get_annual_results("ACV", [2024], sector="finance-banking")
            self.assertEqual(saved[("median_monthly_wage", 2024)]["value"], 2500)  # thousands separator
            self.assertEqual(saved[("lump_sum", 2024)]["value"], 0)
            self.assertEqual(saved[("median_pay_increase", 2024)]["value"], 3.25)
            self.assertEqual(saved[("multi_employer_agreements", 2024)]["value"], 0)
            self.assertEqual(saved[("inflation_rate", 2024)]["value"], -0.5)
            self.assertNotIn(("collective_bargaining_coverage", 2024), saved)  # above 100%: not stored
            self.client.post("/major-agreements", data={
                "year": "2024", "company_name_0": "Numeric test", "workers_affected_0": "1.200",
                "lump_sum_0": "1.500", "wage_increase_0": "0", "duration_0": "2",
            }, headers=ajax)
            self.client.post("/major-companies", data={
                "year": "2024", "company_name_0": "Numeric co", "workers_0": "0", "number_of_unions_0": "0",
            }, headers=ajax)
            html = self.client.get("/annual-results").get_data(as_text=True)
            self.assertIn('name="value_lump_sum_2024" value="0"', html)
        conn = sqlite3.connect(DATABASE)
        try:
            types = dict(conn.execute(
                "SELECT variable, typeof(value) FROM annual_results WHERE organisation='ACV' AND sector='finance-banking' AND year=2024"
            ).fetchall())
            self.assertEqual(types["median_monthly_wage"], "integer")
            self.assertEqual(types["median_pay_increase"], "real")
            self.assertEqual(types["lump_sum"], "integer")
            ag = conn.execute("SELECT typeof(duration), workers_affected, lump_sum, wage_increase FROM agreements "
                              "WHERE company_name='Numeric test'").fetchone()
            self.assertEqual(ag, ("integer", 1200, 1500.0, 0.0))
            co = conn.execute("SELECT workers, number_of_unions FROM companies WHERE company_name='Numeric co'").fetchone()
            self.assertEqual(co, (0, 0))
        finally:
            conn.close()
        from models import generate_pdf_report
        from pypdf import PdfReader
        import io
        text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(
            generate_pdf_report(organisation="ACV", sector="finance-banking", year=2024))).pages)
        self.assertIn("Numeric co", text)  # a company row with only zeros still counts

    def test_test_users_only_see_the_fictional_sector_uni(self):
        from auth import authenticate, get_user_scope
        from auth import account_type
        # The institutional testers in users.csv are testers (their PIN is not checked here)
        for name in ("OECD-Test", "AIAS-Test", "ETUI-Wouter", "ETUI-Torsten"):
            self.assertEqual(account_type(get_user(name)), "tester", name)
            self.assertEqual({s for (_, s, _) in get_user_scope(name)}, {"UNI"}, name)
        user = authenticate("TEST-Tester-1", "5151")
        self.assertEqual(user["sectors"], ["UNI"])
        self.assertFalse(user["is_admin"])
        for name in ("admin", "UNI-Stan", "UNI-Andoni", "HIVA-Sem", "HIVA-Karolien"):
            self.assertTrue(get_user(name)["is_admin"], name)
        with self.client:
            self.client.post("/login", data={"user": "TEST-Tester-1", "pincode": "5151"}, follow_redirects=True)
            html = self.client.get("/home").get_data(as_text=True)
            self.assertNotIn("set-context?sector=commerce-food-retail", html)
            self.client.get("/set-context?sector=commerce-food-retail&next=/home")
            self.client.post("/annual-results", data={"value_lump_sum_2025": "7"},
                             headers={"X-Requested-With": "XMLHttpRequest"})
            self.assertEqual(get_annual_results("UNI-Europe", [2025], sector="UNI")[("lump_sum", 2025)]["value"], 7)
            self.assertEqual(get_annual_results("OECD", [2025], sector="UNI"), {})  # not under the label

    def test_account_types_scopes_and_acting_as(self):
        """Affiliates: own org, country and sectors. Testers: UNI and Europe. Admins: everything, and acting
        as an account gives exactly that account's view."""
        import re
        from auth import user_sectors, account_type, get_user_scope

        def controls(html):
            return html.split('class="identity-controls">', 1)[1].split('class="identity-auth">', 1)[0]

        def options(html, menu):
            part = html.split(f'id="{menu}"', 1)
            return re.findall(r'>([^<>]+)</a>', part[1].split("</div>\n          </div>", 1)[0]) if len(part) > 1 else None

        # Long format: one row per organisation, country and sector
        from auth import get_user
        multi = get_user("MULTI-Union")
        self.assertEqual(len(multi["rows"]), 3)
        self.assertEqual(account_type(multi), "affiliate")
        self.assertEqual(user_sectors(multi), ["commerce-food-retail", "finance-banking"])  # ALLOWED_SECTORS order
        self.assertEqual(get_user_scope(multi), [("Austria", "commerce-food-retail", "Union M AT"), ("Germany", "commerce-food-retail", "Union M DE"),
                                                 ("Germany", "finance-banking", "Union M DE")])
        tester = {"user": "T", "organisation": "OECD", "country": "France", "sector": "UNI", "is_admin": False}
        self.assertEqual(get_user_scope(tester), [("Europe", "UNI", "UNI-Europe")])  # UNI data of UNI-Europe

        ajax = {"X-Requested-With": "XMLHttpRequest"}
        # 1. Affiliate: only Belgium, ACV, Banking and Insurances, whatever is requested
        with app.test_client() as c:
            c.post("/login", data={"user": "BE-ACV", "pincode": "1234"})
            for probe in ("/set-context?sector=UNI", "/set-context?sector=commerce-food-retail", "/set-context?org=ABVV",
                          "/set-context?country=France", "/home?sector=icts-telecom&org=ABVV&country=France"):
                c.get(probe)
                with c.session_transaction() as sess:
                    self.assertEqual((sess["country"], sess["organisation"]), ("Belgium", "ACV"), probe)
                    self.assertIn(sess["sector"], ("finance-banking", "finance-insurance"), probe)
            self.assertEqual(c.get("/act-as?user=OECD-Test").status_code, 403)
            html = c.get("/home").get_data(as_text=True)
            self.assertEqual(options(html, "sectorMenu"), ["Banking (Finance)", "Insurances (Finance)"])
            self.assertNotIn('id="countryMenu"', html)
            self.assertNotIn('id="orgMenu"', html)
            user_controls = controls(html)

        # 2. Tester: only Europe, UNI and its own organisation
        with app.test_client() as c:
            c.post("/login", data={"user": "TEST-Tester-1", "pincode": "5151"})
            c.get("/set-context?sector=commerce-food-retail")
            c.get("/set-context?country=Belgium")
            with c.session_transaction() as sess:
                self.assertEqual((sess["country"], sess["sector"], sess["organisation"]), ("Europe", "UNI", "UNI-Europe"))
            html = c.get("/home").get_data(as_text=True)
            self.assertIn(">Tester</span>", html)
            self.assertNotIn('id="sectorMenu"', html)

        # 3. Admin acting as an affiliate: the same top bar options as the affiliate, no admin pages
        with app.test_client() as c:
            c.post("/login", data={"user": "admin", "pincode": "1984"})
            html = c.get("/home").get_data(as_text=True)
            self.assertIn('id="countryMenu"', html)
            self.assertIn(">Admin</span>", html)
            self.assertIn("act-as?user=test-al-commerce-1", html)
            res = c.get("/act-as?user=BE-ACV&next=/home", follow_redirects=True)
            html = res.get_data(as_text=True)
            self.assertIn("Acting as affiliate", html)
            self.assertEqual(controls(html), user_controls)
            self.assertNotIn('href="/admin"', html)
            self.assertEqual(c.get("/admin").status_code, 302)
            with c.session_transaction() as sess:
                self.assertFalse(sess["is_admin"])
                self.assertEqual(sess["login_user"], "admin")
            # Data entered while acting lands in the account's own organisation and sector
            c.post("/annual-results", data={"value_lump_sum_2026": "11"}, headers=ajax)
            self.assertEqual(get_annual_results("ACV", [2026], sector="finance-banking")[("lump_sum", 2026)]["value"], 11)
            # Acting as test-al-commerce-1: only its country, sector and organisation
            c.get("/act-as?user=test-al-commerce-1")
            c.get("/set-context?sector=finance-banking")
            with c.session_transaction() as sess:
                self.assertEqual(sess["sector"], "commerce-food-retail")
                self.assertEqual(sess["country"], "Albania")
            html = c.get("/home").get_data(as_text=True)
            self.assertNotIn('id="sectorMenu"', html)
            self.assertNotIn('id="countryMenu"', html)
            # An admin account cannot be acted as; back to the own account restores full access
            c.get("/act-as?user=HIVA-Sem")
            with c.session_transaction() as sess:
                self.assertEqual(sess["user"], "test-al-commerce-1")
            c.get("/act-as?user=admin")
            with c.session_transaction() as sess:
                self.assertTrue(sess["is_admin"])
                self.assertEqual(sess["user"], "admin")
            self.assertEqual(c.get("/admin").status_code, 200)

    def test_long_format_accounts_testers_share_data_and_lockout(self):
        from auth import set_user_pincode, get_user, is_user_blocked
        ajax = {"X-Requested-With": "XMLHttpRequest"}
        # Any PIN of the account's rows logs in; menus cascade country > organisation > sector
        for pin in ("4321", "4322"):
            with app.test_client() as c:
                c.post("/login", data={"user": "MULTI-Union", "pincode": pin})
                with c.session_transaction() as sess:
                    self.assertEqual(sess.get("user"), "MULTI-Union", pin)
        with app.test_client() as c:
            c.post("/login", data={"user": "MULTI-Union", "pincode": "4321"})
            with c.session_transaction() as sess:
                self.assertEqual((sess["country"], sess["organisation"], sess["sector"]), ("Austria", "Union M AT", "commerce-food-retail"))
            html = c.get("/home").get_data(as_text=True)
            self.assertIn('id="countryMenu"', html)
            self.assertNotIn('id="sectorMenu"', html)  # Austria: Commerce only
            c.get("/set-context?country=Germany")
            c.get("/set-context?sector=finance-banking")
            with c.session_transaction() as sess:
                self.assertEqual((sess["country"], sess["organisation"], sess["sector"]), ("Germany", "Union M DE", "finance-banking"))
            c.post("/annual-results", data={"value_lump_sum_2026": "21"}, headers=ajax)
            self.assertEqual(get_annual_results("Union M DE", [2026], sector="finance-banking")[("lump_sum", 2026)]["value"], 21)
            c.get("/set-context?country=Austria")
            with c.session_transaction() as sess:
                self.assertEqual((sess["organisation"], sess["sector"]), ("Union M AT", "commerce-food-retail"))

        # Testers all work on the same data: what one enters, the other sees
        with app.test_client() as c:
            c.post("/login", data={"user": "TEST-Tester-1", "pincode": "5151"})
            c.post("/annual-results", data={"value_inflation_rate_2025": "2.2"}, headers=ajax)
            html = c.get("/home").get_data(as_text=True)
            self.assertIn('<span class="topbar-val">Tester org 1</span>', html)  # own organisation as label
        with app.test_client() as c:
            c.post("/login", data={"user": "TEST-Tester-2", "pincode": "5252"})
            html = c.get("/annual-results").get_data(as_text=True)
            self.assertIn('name="value_inflation_rate_2025" value="2.2"', html)
        # It is UNI-Europe's UNI data: an admin opening UNI-Europe in sector UNI sees the same input
        with app.test_client() as c:
            c.post("/login", data={"user": "admin", "pincode": "1984"})
            c.get("/set-context?org=UNI-Europe")
            c.get("/set-context?sector=UNI")
            html = c.get("/annual-results").get_data(as_text=True)
            self.assertIn('name="value_inflation_rate_2025" value="2.2"', html)

        # Lockout: every row of the handle gets 9999
        set_user_pincode("MULTI-Union", "9999")
        self.assertTrue(all(p == "9999" for p in get_user("MULTI-Union")["pincodes"]))
        self.assertTrue(is_user_blocked("MULTI-Union"))
        with app.test_client() as c:
            c.post("/login", data={"user": "MULTI-Union", "pincode": "4321"})
            self.assertEqual(c.get("/home").status_code, 302)
        set_user_pincode("MULTI-Union", "4321")

    def test_sector_in_intro_and_green_selector(self):
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            box = 'title="Sector you are completing">Banking (Finance)</span>'
            for path in ("/annual-results", "/major-agreements", "/major-companies", "/export"):
                html = self.client.get(path).get_data(as_text=True)
                intro = html.split('class="page-intro"', 1)[1].split("</div>", 1)[0]
                self.assertIn(box, intro, path)
                self.assertIn("topbar-sector", html, path)
            # Home: the sector box sits in the Input progress title, not in the intro
            html = self.client.get("/home").get_data(as_text=True)
            self.assertIn(box, html.split('class="progress-title"', 1)[1].split("</div>", 1)[0])
            self.assertNotIn(box, html.split('class="page-intro"', 1)[1].split("</div>", 1)[0])

    def test_pdf_report_escapes_text_and_shows_notes(self):
        from models import generate_pdf_report, save_notes
        save_companies("ACV", 2026, [{"company_name": "A & B <Ltd>", "union_density": "< 10%",
                                      "comment": "T\nUses < and & signs"}], sector="finance-banking")
        save_notes("ACV", "finance-banking", "Note with <tags> & ampersands")
        pdf = generate_pdf_report(organisation="ACV", sector="finance-banking", year=2026)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        save_notes("ACV", "finance-banking", "")

    def test_sector_coverage_bar_and_pdf_country(self):
        """Home sector bar marks sectors covered or not covered; the PDF shows the country, keeps names as entered."""
        from models import generate_pdf_report, get_sector_coverage, save_sector_coverage
        from pypdf import PdfReader
        import io
        with self.client:
            self.client.post("/login", data={"user": "BE-ACV", "pincode": "1234"}, follow_redirects=True)
            html = self.client.get("/home").get_data(as_text=True)
            self.assertIn('class="sector-bar"', html)
            self.assertIn(">Banking</a>", html)
            self.assertIn(">Insurances</a>", html)
            # Mark insurances as not covered: greyed out in the bar, the menu and the panel intro
            self.client.post("/sector-coverage", data={"sector": "finance-insurance", "covered": "0"})
            self.assertFalse(get_sector_coverage("ACV")["finance-insurance"])
            html = self.client.get("/set-context?sector=finance-insurance&next=/annual-results",
                                   follow_redirects=True).get_data(as_text=True)
            self.assertIn("sector-notice not-covered", html)
            menu = html.split('id="sectorMenu"', 1)[1].split("</div>\n          </div>", 1)[0]
            self.assertIn('not-covered"', menu)
            # A sector the organisation does not have cannot be marked
            res = self.client.post("/sector-coverage", data={"sector": "icts-telecom", "covered": "0"})
            self.assertEqual(res.status_code, 403)
            self.client.post("/sector-coverage", data={"sector": "finance-insurance", "covered": "1"})
            self.assertTrue(get_sector_coverage("ACV")["finance-insurance"])
        save_sector_coverage("ACV", "finance-insurance", True)

        save_companies("ACV", 2026, [{"company_name": "lower case bank", "mnc": "yes"}], sector="finance-banking")
        text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(
            generate_pdf_report(organisation="ACV", sector="finance-banking", year=2026))).pages)
        self.assertIn("ACV (Belgium)", text)
        self.assertIn("Banking (Finance)", text)
        self.assertIn("lower case bank", text)  # name fields keep the case of the input
        self.assertIn("\n Yes\n", text)          # other text cells start with a capital ("yes" -> "Yes")
        save_companies("ACV", 2026, [], sector="finance-banking")


if __name__ == "__main__":
    unittest.main()


