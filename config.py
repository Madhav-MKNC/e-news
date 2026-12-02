from datetime import datetime
import io
import os
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent


def _load_env():
    """Load .env whether it is saved as UTF-8 or Windows UTF-16."""
    path = BASE / ".env"
    if not path.is_file():
        return
    raw = path.read_bytes()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")
    from dotenv import dotenv_values
    for key, value in dotenv_values(stream=io.StringIO(text)).items():
        if value is not None:
            os.environ.setdefault(key, value)


_load_env()

TIMEZONE = ZoneInfo("Asia/Kolkata")

DATA_DIR = BASE / "data"
UPLOAD_DIR = BASE / "storage" / "uploads"
IMAGE_DIR = BASE / "storage" / "images"
OUTPUT_DIR = BASE / "storage" / "output"
FONT_DIR = BASE / "static" / "fonts"

STATES = {
    "KA": {"name": "Karnataka", "language": "Kannada", "language_code": "kn", "masthead": "ವಾರದ ಸುದ್ದಿ"},
    "KL": {"name": "Kerala", "language": "Malayalam", "language_code": "ml", "masthead": "വാരവാർത്ത"},
    "TN": {"name": "Tamil Nadu", "language": "Tamil", "language_code": "ta", "masthead": "வாரச் செய்திகள்"},
    "TS": {"name": "Telangana", "language": "Telugu", "language_code": "te", "masthead": "వార్తా వారపత్రిక"},
    "AP": {"name": "Andhra Pradesh", "language": "Telugu", "language_code": "te", "masthead": "వార్తా వారపత్రిక"},
}
STAGES = [
    ("fetch", "Fetch news"),
    ("validate", "Validate dates and duplicates"),
    ("classify", "Classify news"),
    ("process", "Clean and structure"),
    ("translate", "Translate editions"),
    ("arrange", "Arrange content"),
    ("generate", "Generate newspapers"),
]
CATEGORIES = ("local", "national", "international")
# Change this when longer editions are needed; the layout paginates up to this limit.
NEWSPAPER_MAX_PAGES = 2


def now():
    return datetime.now(TIMEZONE)


for _folder in (DATA_DIR, UPLOAD_DIR, IMAGE_DIR, OUTPUT_DIR):
    _folder.mkdir(parents=True, exist_ok=True)
