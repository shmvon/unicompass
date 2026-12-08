import os
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

def is_caas_deployment():
    """
    Check if the container is deployed on CaaS (Container-as-a-Service).
    Detection markers:
    1. Environment variable marker:
       - CAAS_DEPLOYED ("1", "true", "yes")
       - CAAS_ENV ("1", "true", "yes", "production")
       - DEPLOYMENT_ENV ("caas")
       - USE_CAAS_VOLUME ("1", "true", "yes")
    2. File markers (e.g. marker file placed inside the CaaS volume or in container):
       - .caas_marker, .caas_volume, or caas.marker in volume mount points or BASE_DIR
    """
    for var in ("CAAS_DEPLOYED", "CAAS_ENV", "USE_CAAS_VOLUME"):
        if os.environ.get(var, "").strip().lower() in ("1", "true", "yes", "production"):
            return True
    if os.environ.get("DEPLOYMENT_ENV", "").strip().lower() == "caas":
        return True

    marker_candidates = [
        os.path.join(BASE_DIR, ".caas_marker"),
        os.path.join(BASE_DIR, ".caas_volume"),
        os.path.join(BASE_DIR, ".caas_deployed"),
        "/app/data/.caas_marker",
        "/app/data/.caas_volume",
        "/app/data/caas.marker",
        "/app/.caas_marker",
        "/app/.caas_deployed",
        "/volume/.caas_marker",
        "/volume/.caas_volume",
    ]
    for marker in marker_candidates:
        if os.path.exists(marker):
            return True

    return False


def _resolve_data_dir():
    """
    Determine the active data directory:
    1. If CAAS_VOLUME_PATH or DATA_DIR is explicitly set in environment: use it.
    2. If running in a container with /volume mounted and accessible: use /volume.
    3. If deployed to CaaS (marker detected): use /app/data.
    4. Default: os.path.join(BASE_DIR, 'data') (which resolves to /app/data inside the container).
    """
    if is_caas_deployment():
        if os.environ.get("CAAS_VOLUME_PATH"):
            return os.path.abspath(os.environ["CAAS_VOLUME_PATH"])
        if os.environ.get("DATA_DIR"):
            return os.path.abspath(os.environ["DATA_DIR"])
        if os.path.isdir("/volume") and os.access("/volume", os.W_OK):
            return "/volume"
        return "/app/data"

    return os.path.abspath(os.path.join(BASE_DIR, "data"))


DATA_DIR = _resolve_data_dir()
DATABASE = os.path.join(DATA_DIR, "unicompass.db")
USERS_CSV = os.path.join(DATA_DIR, "users.csv")
COUNTRIES_CSV = os.path.join(DATA_DIR, "countries.csv")
EXPORT_DIR = os.path.join(DATA_DIR, "exports")
# Assistance documents (AI prompt, questionnaire): bundled in documents/ of the repository;
# a file with the same name in documents/ of the data volume takes precedence, so a
# document can be replaced over FTP without rebuilding the site.
DOCUMENTS_DIR = os.path.join(DATA_DIR, "documents")
BUNDLED_DOCUMENTS_DIR = os.path.join(BASE_DIR, "documents")

# Ensure required directories exist
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(EXPORT_DIR, exist_ok=True)
os.makedirs(DOCUMENTS_DIR, exist_ok=True)


def _resolve_secret_key():
    """
    Use SECRET_KEY from the environment if it is a real value. Otherwise generate a random
    key once and keep it in the data volume, so sessions survive restarts and the
    placeholder keys can never be used to forge a login.
    """
    key = os.environ.get("SECRET_KEY", "").strip()
    if key and not key.startswith(("change-me", "replace-with")):
        return key
    path = os.path.join(DATA_DIR, ".secret_key")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    with open(path) as f:
        return f.read().strip()


SECRET_KEY = _resolve_secret_key()

ENABLE_SURVEY = os.environ.get("ENABLE_SURVEY", "true").lower() in ("1", "true", "yes")
ENABLE_SAVE_BUTTON = os.environ.get("ENABLE_SAVE_BUTTON", "true").lower() in ("1", "true", "yes")
LOGOS_DIR = os.environ.get("LOGOS_DIR", os.path.join(BASE_DIR, "logos"))
# Sectors: (reference in users.csv and the database, label shown on the site, sector group).
# The reference stays plain (lower case, hyphens); only the label is shown to users.
# Groups in alphabetical order (Commerce, Finance, ICTS); this order is used in every menu and overview.
SUBSECTORS = [
    ("commerce-e-commerce", "E-Commerce (Commerce)", "Commerce"),
    ("commerce-omnichannel", "Omnichannel (Commerce)", "Commerce"),
    ("commerce-fast-fashion", "Fast fashion (Commerce)", "Commerce"),
    ("commerce-groceries", "Groceries (Commerce)", "Commerce"),
    ("finance-banking", "Banking (Finance)", "Finance"),
    ("finance-insurance", "Insurances (Finance)", "Finance"),
    ("icts-callcenters-business-services", "Call Centers & Business Services (ICTS)", "ICTS"),
    ("icts-tech-video", "Tech & Video (ICTS)", "ICTS"),
    ("icts-telecom", "Telecom (ICTS)", "ICTS"),
]
ALLOWED_SECTORS = [ref for ref, _, _ in SUBSECTORS]
SECTOR_LABELS = {ref: label for ref, label, _ in SUBSECTORS}
SECTOR_GROUPS = {ref: group for ref, _, group in SUBSECTORS}


def sector_label(sector):
    """Label of a sector reference ('icts-telecom' -> 'Telecom (ICTS)'); other values (UNI) unchanged."""
    return SECTOR_LABELS.get(sector, sector or "")


def sector_short_label(sector):
    """Label without the group in brackets ('Telecom (ICTS)' -> 'Telecom')."""
    return sector_label(sector).rsplit(" (", 1)[0]
# UNI: the fictional sector of UNI Europa (organisation UNI-Europe). Institutional testers work on
# the UNI data of UNI-Europe; a tester's own organisation (OECD, ETUI, ...) is only a label.
TEST_SECTOR = "UNI"
UNI_ORGANISATION = "UNI-Europe"

# Support contacts shown on the home page and in the assistance pop-up
SUPPORT_EMAIL = "uni-compass@kuleuven.be"
# Outlook "book with me" page for a 20-minute support call (the current link expires on 7 December 2026)
BOOKING_URL = os.environ.get(
    "BOOKING_URL",
    "https://outlook.office.com/bookwithme/user/bee024f6b7344753b0c3a8bdfba35d5a@kuleuven.be/meetingtype/bd_TlSEOkkid3VSJZDSC-g2?bookingcode=bef8105f-b85c-4cf1-b9d3-27675a0e88aa&anonymous&ismsaljsauthenabled&ep=mcard",
)

# Help documents offered in the assistance pop-up: (label, [file names in DOCUMENTS_DIR]).
# Only files that exist are shown.
ASSISTANCE_DOCUMENTS = [
    ("AI prompt", ["unicompass_ai_prompt.md", "unicompass_ai_prompt.txt"]),
    ("Questionnaire", ["unicompass_questionnaire.pdf", "unicompass_questionnaire.pptx"]),
    ("Sample export", ["unicompass_sample_report.pdf"]),
]

# Reporting years shown in the tables, the progress overview and the PDF report,
# and the year opened by default. Update both before a new round.
YEARS = list(range(2024, 2028))
DEFAULT_YEAR = 2026

# Word limits: the notes field under each table, and every other free-text field
NOTES_MAX_WORDS = 1000
TEXT_MAX_WORDS = 100

