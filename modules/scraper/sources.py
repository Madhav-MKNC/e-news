import uuid
from urllib.parse import urlsplit

from config import CATEGORIES, DATA_DIR, STATES
from modules.store import read_json, write_json

SOURCES_FILE = DATA_DIR / "sources.json"


def load_sources():
    sources = read_json(SOURCES_FILE, [])
    if not isinstance(sources, list):
        raise ValueError("Source configuration must be a JSON list.")
    for source in sources:
        source.setdefault("source_type", "rss")
        source.setdefault("url", source.get("feed_url", ""))
        source.setdefault("active", True)
    return sources


def save_sources(sources):
    write_json(SOURCES_FILE, sources)


def validate_source(name, feed_url, category, state, source_type="rss"):
    name, feed_url = name.strip(), feed_url.strip()
    if not name:
        raise ValueError("Source name is required.")
    parts = urlsplit(feed_url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ValueError("Use a valid public HTTP or HTTPS source URL without login credentials.")
    if source_type not in {"rss", "website"}:
        raise ValueError("Choose RSS or website.")
    if category not in CATEGORIES:
        raise ValueError("Choose a valid news category.")
    if category == "local" and state not in STATES:
        raise ValueError("Local sources must be assigned to one state.")
    return {"id": uuid.uuid4().hex, "name": name, "url": feed_url, "feed_url": feed_url,
            "source_type": source_type, "category": category,
            "state": state if category == "local" else "ALL", "active": True}
