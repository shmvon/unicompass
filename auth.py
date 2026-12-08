import csv
import re
import os
import shutil
from config import USERS_CSV, COUNTRIES_CSV, BASE_DIR, DATA_DIR, ALLOWED_SECTORS, TEST_SECTOR, UNI_ORGANISATION


BLOCKED_PINCODE = "9999"


def parse_sectors(sector_field):
    """
    Return [sector] for a users.csv sector value that names one allowed sector (case ignored), else [].
    users.csv is in long format: one row per combination of account, organisation, country and sector.
    """
    name = (sector_field or "").strip().lower()
    return [s for s in ALLOWED_SECTORS if s.lower() == name]


def _ensure_users_csv():
    """
    Ensure USERS_CSV exists in DATA_DIR. If running on a newly mounted persistent volume
    (where DATA_DIR has no users.csv yet), seed it from the protected seeds directory
    or repository/bundled template.
    """
    if os.path.exists(USERS_CSV):
        return USERS_CSV

    os.makedirs(DATA_DIR, exist_ok=True)
    candidate_seeds = [
        os.path.join(BASE_DIR, "seeds", "users.csv"),
        "/app/seeds/users.csv",
        os.path.join(BASE_DIR, "data", "users.csv"),
        os.path.join(BASE_DIR, "users.csv"),
    ]
    for seed in candidate_seeds:
        if os.path.exists(seed) and os.path.abspath(seed) != os.path.abspath(USERS_CSV):
            try:
                shutil.copyfile(seed, USERS_CSV)
                return USERS_CSV
            except Exception:
                return seed
    return USERS_CSV


def _ensure_countries_csv():
    """
    Ensure COUNTRIES_CSV exists in DATA_DIR. If running on a newly mounted persistent volume
    (where DATA_DIR has no countries.csv yet), seed it from the protected seeds directory
    or repository template.
    """
    if os.path.exists(COUNTRIES_CSV):
        return COUNTRIES_CSV

    os.makedirs(DATA_DIR, exist_ok=True)
    candidate_seeds = [
        os.path.join(BASE_DIR, "seeds", "countries.csv"),
        "/app/seeds/countries.csv",
        os.path.join(BASE_DIR, "data", "countries.csv"),
        os.path.join(BASE_DIR, "countries.csv"),
    ]
    for seed in candidate_seeds:
        if os.path.exists(seed) and os.path.abspath(seed) != os.path.abspath(COUNTRIES_CSV):
            try:
                shutil.copyfile(seed, COUNTRIES_CSV)
                return COUNTRIES_CSV
            except Exception:
                return seed
    return COUNTRIES_CSV


def load_countries():
    """Read all countries and their 2-character ISO codes from countries.csv."""
    _ensure_countries_csv()
    countries = []
    if os.path.exists(COUNTRIES_CSV):
        try:
            with open(COUNTRIES_CSV, newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    cname = (row.get("country") or "").strip()
                    code = (row.get("code") or "").strip()
                    if cname:
                        countries.append({"country": cname, "code": code})
        except Exception:
            pass
    return countries


def load_users():
    """
    Read all users from the CSV file and return a list of dicts.
    Expected CSV columns: user, pincode, organisation, is_admin, country, sector
    """
    users = []
    csv_path = _ensure_users_csv()

    try:
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                uname = (row.get("user") or "").strip()
                if not uname:
                    continue
                row["user"] = uname
                row["pincode"] = (row.get("pincode") or "").strip()
                row["is_admin"] = row.get("is_admin", "0").strip().lower() in ("1", "true", "yes")
                row["organisation"] = row.get("organisation", "").strip()
                row["country"] = row.get("country", "").strip()
                row["sector"] = row.get("sector", "").strip() or "UNI"
                users.append(row)
    except FileNotFoundError:
        pass
    return users


def load_accounts():
    """
    Group the users.csv rows by handle (long format: one row per organisation, country and sector).
    Each account keeps the fields of its first row (user, organisation, country, sector, pincode)
    and adds: rows (all its rows), pincodes (all its PINs) and is_admin (any row flagged admin).
    """
    accounts = {}
    for row in load_users():
        key = row["user"].lower()
        account = accounts.get(key)
        if account is None:
            account = dict(row)
            account["rows"], account["pincodes"] = [], []
            accounts[key] = account
        account["rows"].append(row)
        account["is_admin"] = bool(account["is_admin"] or row["is_admin"])
        if row["pincode"] and row["pincode"] not in account["pincodes"]:
            account["pincodes"].append(row["pincode"])
    return accounts


def get_user(username):
    """Return the account (all its rows grouped) for a handle, case ignored; None if unknown."""
    return load_accounts().get((username or "").strip().lower())


# Account types:
# - admin:     a row with is_admin = 1; sees everything and can act as any tester or affiliate
# - tester:    institutional test account, rows with sector UNI; works in the fictional sector UNI, Europe,
#              on the UNI data of UNI-Europe (UNI_ORGANISATION), like UNI Europa staff; its own organisation is a label
# - affiliate: a union; one row per organisation, country and sector it covers


def account_triplets(user):
    """
    (country, sector, data organisation) combinations of a tester or affiliate, from its own rows, in order.
    Rows with a sector that is neither an allowed sector nor UNI are ignored.
    """
    triplets = []
    for row in (user or {}).get("rows") or ([user] if user else []):
        sector = (row.get("sector") or "").strip()
        if sector.upper() == TEST_SECTOR:
            triplet = ("Europe", TEST_SECTOR, UNI_ORGANISATION)
        elif parse_sectors(sector):
            triplet = ((row.get("country") or "").strip() or "Europe", parse_sectors(sector)[0],
                       (row.get("organisation") or "").strip())
        else:
            continue
        if triplet not in triplets:
            triplets.append(triplet)
    return triplets


def user_sectors(user):
    """Sectors an account can open: admins all (UNI first), others the sectors of their rows."""
    if not user:
        return []
    if user.get("is_admin"):
        return [TEST_SECTOR] + list(ALLOWED_SECTORS)
    present = {s for (_, s, _) in account_triplets(user)}
    return ([TEST_SECTOR] if TEST_SECTOR in present else []) + [s for s in ALLOWED_SECTORS if s in present]


def account_type(user):
    """'admin', 'tester' or 'affiliate'; None for no user or an account without a valid row."""
    if not user:
        return None
    if user.get("is_admin"):
        return "admin"
    sectors = user_sectors(user)
    if not sectors:
        return None
    return "tester" if sectors == [TEST_SECTOR] else "affiliate"


def user_country(user):
    """Country the account opens in: its first valid row's country (Europe for testers and admins)."""
    triplets = account_triplets(user) if user and not user.get("is_admin") else []
    return triplets[0][0] if triplets else ((user or {}).get("country") or "Europe")


def data_organisation(user):
    """Organisation the account's input is stored under when it opens: UNI-Europe for testers."""
    triplets = account_triplets(user) if user and not user.get("is_admin") else []
    return triplets[0][2] if triplets else (user or {}).get("organisation", "")


def list_act_as_accounts():
    """Accounts an admin can act as: every tester and affiliate, testers first, then by handle."""
    accounts = []
    for u in load_accounts().values():
        kind = account_type(u)
        if kind not in ("tester", "affiliate"):
            continue
        rows = account_triplets(u)
        accounts.append({
            "user": u["user"],
            "type": kind,
            "organisation": u.get("organisation", ""),
            "search": " ".join([u["user"], kind] + [" ".join(t) for t in rows]
                               + [r.get("organisation", "") for r in u["rows"]]).lower(),
        })
    return sorted(accounts, key=lambda a: (a["type"] != "tester", a["user"].lower()))


def is_user_blocked(username):
    """True when every PIN of the account is 9999 (five failed logins block all rows of a handle)."""
    user = get_user(username)
    if not user or not user["pincodes"]:
        return False
    return all(p == BLOCKED_PINCODE for p in user["pincodes"])


def set_user_pincode(username, new_pincode):
    """
    Update the pincode for a user in USERS_CSV and sync to SQLite DB.
    Returns True if user was found and updated, False otherwise.
    """
    csv_path = _ensure_users_csv()
    users = []
    fieldnames = ["user", "pincode", "organisation", "is_admin", "country", "sector"]
    found = False
    uname = username.strip().lower()

    if os.path.exists(csv_path):
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames:
                fieldnames = reader.fieldnames
            for row in reader:
                if (row.get("user") or "").strip().lower() == uname:
                    row["pincode"] = str(new_pincode)
                    found = True
                users.append(row)

    if found:
        temp_csv = csv_path + ".tmp"
        with open(temp_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(users)
        os.replace(temp_csv, csv_path)

    return found


def get_valid_countries():
    """Return list of valid country names from countries.csv plus 'Europe'."""
    countries = [c["country"] for c in load_countries()]
    if "Europe" not in countries:
        countries.append("Europe")
    return countries


def get_all_sectors():
    """Return the list of all allowed sectors (see config.ALLOWED_SECTORS)."""
    return list(ALLOWED_SECTORS)


def authenticate(username, pincode):
    """
    Verify a handle and PIN against users.csv. Any PIN of the account's rows is accepted, except 9999.
    Returns the account with 'sectors' and 'account_type', or None (also for an account without a valid row).
    """
    pcode = (pincode or "").strip()
    if pcode == BLOCKED_PINCODE:
        return None
    user = get_user(username)
    if not user or pcode not in user["pincodes"]:
        return None
    user["account_type"] = account_type(user)
    if user["account_type"] is None:
        return None
    user["sectors"] = user_sectors(user)
    return user


def organisation_country(organisation):
    """Country of an organisation: the country of its first row in users.csv ('' if unknown)."""
    name = (organisation or "").strip().lower()
    for row in load_users():
        if row["organisation"].lower() == name:
            return row["country"]
    return ""


def get_all_organisations():
    """Return sorted list of distinct organisation names from the CSV."""
    orgs = set()
    for user in load_users():
        org = user.get("organisation", "").strip()
        if org:
            orgs.add(org)
    return sorted(orgs)


def get_all_org_sector_combinations():
    """
    Every (organisation, sector) combination in users.csv, with its country and accounts, for the admin
    overview. Admins' own organisations get every allowed sector; testers work on UNI-Europe's UNI data.
    """
    combos = {}
    for user in load_accounts().values():
        if user["is_admin"]:
            entries = [(r.get("country") or "Europe", s, r["organisation"])
                       for r in user["rows"] if r.get("organisation") for s in ALLOWED_SECTORS]
        else:
            entries = account_triplets(user)
        for country, sector, org in entries:
            combo = combos.setdefault((org, sector), {
                "organisation": org, "sector": sector, "country": country, "users": [],
                "is_admin": user["is_admin"],
            })
            if user["user"] not in combo["users"]:
                combo["users"].append(user["user"])
    return sorted(combos.values(), key=lambda x: (x["organisation"].lower(), x["sector"].lower()))


def get_all_context_triplets():
    """Every (country, sector, organisation) combination: admins' organisations in all sectors, plus all accounts' rows."""
    triplets = set()
    for user in load_accounts().values():
        if user["is_admin"]:
            for r in user["rows"]:
                if r.get("organisation"):
                    for s in [TEST_SECTOR] + list(ALLOWED_SECTORS):
                        triplets.add(((r.get("country") or "Europe"), s, r["organisation"]))
        else:
            triplets.update(account_triplets(user))
    return sorted(triplets, key=lambda x: (x[0].lower(), x[1].lower(), x[2].lower()))


def get_user_scope(user_dict_or_name, is_admin=False):
    """
    The (country, sector, organisation) combinations an account may open. Admins: all of them.
    Testers and affiliates: only their own rows (testers: Europe, UNI, UNI-Europe).
    """
    if is_admin:
        return get_all_context_triplets()
    user = user_dict_or_name if isinstance(user_dict_or_name, dict) else get_user(str(user_dict_or_name or ""))
    if not user:
        return []
    if user.get("is_admin"):
        return get_all_context_triplets()
    if "rows" not in user:
        user = dict(user, rows=[user])
    return account_triplets(user)


def _sectors_in(triplets):
    """Sectors present in (country, sector, organisation) triplets: UNI first, then ALLOWED_SECTORS order."""
    present = {s for (c, s, o) in triplets}
    return ([TEST_SECTOR] if TEST_SECTOR in present else []) + [s for s in ALLOWED_SECTORS if s in present]


def resolve_cascading_context(scope, country=None, sector=None, org=None, is_admin=False, home_org=None):
    """
    Given a user's scope of (country, sector, organisation) triplets and optional
    current selections, resolve consistent (active_country, active_sector, active_org)
    and return available options for all three dimensions.

    Cascading rules:
    - If org is chosen: country becomes that org's country, and sectors are restricted
      to sectors where that org is present.
    - If country is chosen: organisations are restricted to that country.
    - If sector is chosen: options are filtered to those where the sector is active.
    - For admin users:
      * Their own organisation (home_org) is always available in available_orgs.
      * "None" is available as an option across Country, Sector, and Organisation.
    """
    if not scope:
        if not is_admin:
            # Never fall back to all organisations for a non-admin: only the test sector of its own organisation
            scope = [("Europe", TEST_SECTOR, home_org or org or "")]
        else:
            all_trips = get_all_context_triplets()
            scope = all_trips if all_trips else [("Europe", ALLOWED_SECTORS[0], "UNI Europe")]

    # 1. Resolve active organisation if specified
    active_org = None
    if org:
        if org == "None" and is_admin:
            active_org = "None"
        elif home_org and org.strip().lower() == home_org.strip().lower():
            active_org = home_org
        else:
            matching_orgs = [o for (c, s, o) in scope if o.lower() == org.strip().lower()]
            if matching_orgs:
                active_org = matching_orgs[0]

    # 2. Resolve active country
    active_country = None
    if active_org and active_org != "None":
        org_countries = [c for (c, s, o) in scope if o == active_org]
        if org_countries:
            active_country = org_countries[0]
    elif country:
        if country == "None" and is_admin:
            active_country = "None"
        elif country.lower() == "europe":
            active_country = "Europe"
        else:
            matching_countries = [c for (c, s, o) in scope if c.lower() == country.strip().lower()]
            if matching_countries:
                active_country = matching_countries[0]

    if not active_country and (not is_admin or country != "None"):
        active_country = "Europe" if is_admin else scope[0][0]

    # 3. Filter scope by active country (Europe represents all European scope)
    if active_country and active_country not in ("None", "Europe"):
        country_scope = [t for t in scope if t[0] == active_country]
        if not country_scope:
            country_scope = scope
            active_country = scope[0][0]
    else:
        country_scope = scope

    # 4. Resolve active sector (UNI represents cross-sectoral scope)
    active_sector = None
    if sector and sector.upper() == "UNI":
        active_sector = "UNI"
    elif sector == "None" and is_admin:
        active_sector = "None"
    elif active_org and active_org != "None":
        org_sectors = [s for (c, s, o) in country_scope if o == active_org]
        if sector and sector in org_sectors:
            active_sector = sector
        elif "UNI" in org_sectors and (not sector or sector == "UNI"):
            active_sector = "UNI"
        elif org_sectors:
            active_sector = org_sectors[0]

    if not active_sector and sector and sector not in ("None",):
        country_sectors = [s for (c, s, o) in country_scope if s == sector]
        if country_sectors:
            active_sector = country_sectors[0]

    if not active_sector and (not is_admin or sector != "None"):
        active_sector = "UNI" if is_admin else country_scope[0][1]

    # 5. Resolve active organisation if not yet set
    if not active_org and (not is_admin or org != "None"):
        orgs_in_country = [o for (c, s, o) in country_scope]
        if home_org and (home_org in orgs_in_country or active_country in ("None", "Europe")):
            active_org = home_org
        else:
            cs_orgs = [o for (c, s, o) in country_scope if s == active_sector]
            if cs_orgs:
                active_org = cs_orgs[0]
            elif country_scope:
                active_org = country_scope[0][2]
            else:
                active_org = home_org

    # Re-verify organisation's country and sector consistency when active_org is not "None"
    if active_org and active_org != "None":
        org_countries = [c for (c, s, o) in scope if o == active_org]
        if org_countries and active_country not in org_countries and active_country not in ("None", "Europe"):
            if org:
                active_country = org_countries[0]
                country_scope = [t for t in scope if t[0] == active_country]
            else:
                cs_orgs = [o for (c, s, o) in country_scope if s == active_sector]
                if cs_orgs:
                    active_org = cs_orgs[0]
                elif country_scope:
                    active_org = country_scope[0][2]

        org_sectors = [s for (c, s, o) in country_scope if o == active_org]
        if org_sectors and active_sector not in org_sectors and active_sector not in ("None", "UNI"):
            active_sector = org_sectors[0]

    # 6. Compute available options for each dimension based on cascading rules
    available_countries = sorted(list({c for (c, s, o) in scope if c != "Europe"}), key=lambda x: x.lower())
    if "Europe" in {c for (c, s, o) in scope}:
        available_countries.insert(0, "Europe")

    if active_country and active_country not in ("None", "Europe"):
        if active_sector and active_sector not in ("None", "UNI"):
            orgs_in_country_and_sector = sorted(list({o for (c, s, o) in country_scope if s == active_sector}), key=lambda x: x.lower())
        else:
            orgs_in_country_and_sector = sorted(list({o for (c, s, o) in country_scope}), key=lambda x: x.lower())
        if orgs_in_country_and_sector:
            available_orgs = orgs_in_country_and_sector
        else:
            available_orgs = sorted(list({o for (c, s, o) in country_scope}), key=lambda x: x.lower())
        available_sectors = _sectors_in(t for t in country_scope if t[0] == active_country)
    else:
        if active_sector and active_sector not in ("None", "UNI"):
            available_orgs = sorted(list({o for (c, s, o) in scope if s == active_sector}), key=lambda x: x.lower())
        else:
            available_orgs = sorted(list({o for (c, s, o) in scope}), key=lambda x: x.lower())
        available_sectors = list(ALLOWED_SECTORS) if is_admin else _sectors_in(scope)

    if not available_sectors:
        available_sectors = list(ALLOWED_SECTORS)

    if is_admin:
        # 1. Admin's own organisation should always be an option you can select, regardless of country and sector
        if home_org and home_org != "None" and home_org not in available_orgs:
            available_orgs.append(home_org)
        if "None" not in available_orgs:
            available_orgs.insert(0, "None")
        # 2. Replace All and None for sectors to UNI
        if "UNI" not in available_sectors:
            available_sectors.insert(0, "UNI")
        available_sectors = [s for s in available_sectors if s != "None"]
        # 3. Replace All and None for countries to Europe
        if "Europe" in available_countries:
            available_countries.remove("Europe")
        available_countries.insert(0, "Europe")
        available_countries = [c for c in available_countries if c != "None"]

    if not is_admin:
        # Guard: a tester or affiliate only ever gets a combination from its own rows, whatever was requested.
        # Menus cascade: country, then organisation in that country, then sector of that organisation.
        if (active_country, active_sector, active_org) not in scope:
            preferences = (
                lambda t: t[0] == active_country and t[2] == active_org,
                lambda t: t[0] == active_country and t[1] == active_sector,
                lambda t: t[0] == active_country,
                lambda t: t[1] == active_sector,
                lambda t: True,
            )
            for matches in preferences:
                found = [t for t in scope if matches(t)]
                if found:
                    active_country, active_sector, active_org = found[0]
                    break
        available_countries = sorted({c for (c, s, o) in scope}, key=lambda x: x.lower())
        available_orgs = sorted({o for (c, s, o) in scope if c == active_country}, key=lambda x: x.lower())
        available_sectors = _sectors_in(t for t in scope if t[0] == active_country and t[2] == active_org)

    return {
        "active_country": active_country,
        "active_sector": active_sector,
        "active_org": active_org,
        "available_countries": available_countries,
        "available_sectors": available_sectors,
        "available_orgs": available_orgs,
        "has_multiple_countries": len(available_countries) > 1,
        "has_multiple_sectors": len(available_sectors) > 1,
        "has_multiple_orgs": len(available_orgs) > 1,
    }
