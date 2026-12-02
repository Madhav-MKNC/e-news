"""Edition records and atomic UTF-8 JSON storage."""
from contextlib import contextmanager
from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
import uuid

from config import DATA_DIR, STAGES, STATES, now

STORE_LOCK = RLock()


def read_json(path, default):
    path = Path(path)
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read {path.name}. Restore or repair the file before continuing.") from exc


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def previous_week(today=None):
    today = today or now().date()
    monday = today - timedelta(days=today.weekday())
    return (monday - timedelta(days=7)).isoformat(), (monday - timedelta(days=1)).isoformat()


def validate_period(start, end):
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError) as exc:
        raise ValueError("Choose valid coverage dates.") from exc
    if last < first:
        raise ValueError("Coverage end must be on or after coverage start.")
    return first.isoformat(), last.isoformat()


def edition_path(start, end):
    start, end = validate_period(start, end)
    return DATA_DIR / f"edition_{start}_{end}.json"


def normalize_story(story):
    story.setdefault("id", uuid.uuid4().hex)
    manual = story.get("source") == "manual" or story.get("content_origin") == "manual"
    story.setdefault("content_origin", "manual" if manual else "scraped")
    story.setdefault("original_title", story.get("title", ""))
    story.setdefault("original_body", story.get("body", ""))
    story.setdefault("title", story["original_title"])
    story.setdefault("body", story["original_body"])
    story.setdefault("source_name", "Manual submission" if manual else story.get("source", ""))
    story.setdefault("url", "")
    story.setdefault("source_category", story.get("category", "national"))
    story.setdefault("source_state", story.get("state", "ALL"))
    story.setdefault("category", "national")
    story.setdefault("state", "ALL")
    story.setdefault("published_date", None)
    story.setdefault("fetched_at", now().isoformat())
    story.setdefault("image", None)
    story.setdefault("image_url", None)
    story.setdefault("image_caption", "")
    story.setdefault("image_credit", "")
    story.setdefault("processed_title", "")
    story.setdefault("processed_body", "")
    story.setdefault("summary", "")
    story.setdefault("translations", {})
    story.setdefault("references", [{"name": story["source_name"], "url": story["url"]}] if story["url"] else [])
    story.setdefault("editorial_status", "pending")
    story.setdefault("review_reason", "")
    story.setdefault("classification_edited", manual)
    story.setdefault("copy_edited", False)
    story.setdefault("priority", 0)
    return story


def get_edition(start=None, end=None):
    if start is None and end is None:
        start, end = previous_week()
    start, end = validate_period(start, end)
    path = edition_path(start, end)
    edition = read_json(path, {"period_start": start, "period_end": end, "stories": [],
                               "stage_status": {}, "stage_scope": {}, "editions": {}, "logs": []})
    if not isinstance(edition, dict) or not isinstance(edition.get("stories", []), list):
        raise ValueError(f"Invalid edition record: {path.name}.")
    edition.setdefault("stories", [])
    # Preserve manual submissions from the original dashboard schema.
    manual_items = edition.pop("manual_items", [])
    known = {story.get("id") for story in edition["stories"]}
    for item in manual_items:
        if item.get("id") not in known:
            item["content_origin"] = "manual"
            edition["stories"].append(item)
    for story in edition["stories"]:
        normalize_story(story)
    statuses = edition.setdefault("stage_status", {})
    for key, _ in STAGES:
        statuses.setdefault(key, "Not run")
        if statuses[key] == "Not implemented":
            statuses[key] = "Not run"
    edition.setdefault("stage_scope", {})
    edition.setdefault("logs", [])
    editions = edition.setdefault("editions", {})
    for code, info in STATES.items():
        item = editions.setdefault(code, {})
        for key, value in {"status": "Not generated", "file": None, "preview_file": None,
                           "template": "classic", "masthead": info["masthead"], "story_ids": [],
                           "banner_title": "SA News", "banner_note": "Advertise with SA News - reach readers across the state.",
                           "banner_image": None}.items():
            item.setdefault(key, value)
    return path, edition


@contextmanager
def edit_edition(start, end):
    # Synchronous stages share one lock; run one server worker with JSON storage.
    with STORE_LOCK:
        path, edition = get_edition(start, end)
        try:
            yield path, edition
        finally:
            write_json(path, edition)


def fingerprint(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def invalidate(edition, stage="validate", codes=None):
    keys = [key for key, _ in STAGES]
    selected = set(codes or STATES)
    for key in keys[keys.index(stage):]:
        remaining = set(edition["stage_scope"].get(key, [])) - selected
        if codes is not None and key in {"translate", "arrange", "generate"} and remaining:
            edition["stage_scope"][key] = sorted(remaining)
            edition["stage_status"][key] = "Completed"
        else:
            edition["stage_status"][key] = "Not run"
            edition["stage_scope"].pop(key, None)
    for code in selected:
        item = edition["editions"][code]
        item.update(status="Needs generation", file=None, preview_file=None)
        if keys.index(stage) <= keys.index("arrange"):
            item["story_ids"] = []


def eligible_stories(edition, code=None):
    first, last = validate_period(edition["period_start"], edition["period_end"])
    return [story for story in edition["stories"]
            if story.get("editorial_status") == "included"
            and first <= (story.get("published_date") or "") <= last
            and (code is None or story.get("category") != "local" or story.get("state") == code)]


def stage_done(edition, stage, codes=None):
    if codes is not None and stage in {"translate", "arrange", "generate"}:
        return set(codes).issubset(edition.get("stage_scope", {}).get(stage, []))
    return edition["stage_status"].get(stage, "").startswith("Completed")
