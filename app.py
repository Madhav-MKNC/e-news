from flask import Flask, render_template, request, redirect, url_for, flash, send_file, jsonify
from pathlib import Path
from datetime import date, timedelta
from werkzeug.utils import secure_filename
import json
import shutil
import uuid

BASE = Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
TEMP_DIR = BASE / "storage"
UPLOAD_DIR = TEMP_DIR / "uploads"
OUTPUT_DIR = TEMP_DIR / "output"
for folder in (DATA_DIR, UPLOAD_DIR, OUTPUT_DIR):
    folder.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = "replace-this-with-a-random-secret"

STATES = {
    "KA": {"name": "Karnataka", "language": "Kannada"},
    "KL": {"name": "Kerala", "language": "Malayalam"},
    "TN": {"name": "Tamil Nadu", "language": "Tamil"},
    "TS": {"name": "Telangana", "language": "Telugu"},
    "AP": {"name": "Andhra Pradesh", "language": "Telugu"},
}
STAGES = [
    ("fetch", "Fetch news"),
    ("classify", "Classify news"),
    ("process", "Clean and structure"),
    ("translate", "Translate editions"),
    ("arrange", "Arrange content"),
    ("generate", "Generate newspapers"),
]

def read_json(path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default

def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

def previous_week(today=None):
    today = today or date.today()
    this_monday = today - timedelta(days=today.weekday())
    end = this_monday - timedelta(days=1)
    start = end - timedelta(days=6)
    return start.isoformat(), end.isoformat()

def edition_path(start, end):
    return DATA_DIR / f"edition_{start}_{end}.json"

def get_edition(start=None, end=None):
    if not start or not end:
        start, end = previous_week()
    path = edition_path(start, end)
    data = read_json(path, {
        "period_start": start,
        "period_end": end,
        "stories": [],
        "manual_items": [],
        "stage_status": {key: "Not run" for key, _ in STAGES},
        "editions": {code: {"status": "Not generated", "file": None} for code in STATES},
        "logs": [],
    })
    return path, data

@app.route("/")
def dashboard():
    start, end = previous_week()
    selected_start = request.args.get("start", start)
    selected_end = request.args.get("end", end)
    _, edition = get_edition(selected_start, selected_end)
    return render_template("dashboard.html", states=STATES, stages=STAGES,
                           edition=edition, start=selected_start, end=selected_end)

@app.post("/edition/select")
def select_edition():
    start, end = request.form["start"], request.form["end"]
    get_edition(start, end)  # creates the JSON edition record on first access
    return redirect(url_for("dashboard", start=start, end=end))

@app.post("/manual/add")
def add_manual_item():
    start, end = request.form["start"], request.form["end"]
    path, edition = get_edition(start, end)
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").strip()
    category = request.form.get("category", "local")
    state = request.form.get("state", "KA")
    if not title or not body:
        flash("Title and content are required.", "error")
        return redirect(url_for("dashboard", start=start, end=end))
    item = {
        "id": str(uuid.uuid4()),
        "title": title,
        "body": body,
        "category": category,
        "state": state if category == "local" else "ALL",
        "image": None,
        "source": "manual",
    }
    image = request.files.get("image")
    if image and image.filename:
        safe = secure_filename(image.filename)
        filename = f"{item['id']}_{safe}"
        image.save(UPLOAD_DIR / filename)
        item["image"] = filename
    edition["manual_items"].append(item)
    write_json(path, edition)
    flash("Manual content added to this edition.", "success")
    return redirect(url_for("dashboard", start=start, end=end))

@app.post("/stage/<stage>")
def run_stage(stage):
    start, end = request.form["start"], request.form["end"]
    path, edition = get_edition(start, end)
    valid = {key for key, _ in STAGES}
    if stage not in valid:
        return jsonify(error="Unknown stage"), 404

    # Stage handlers are intentionally explicit placeholders. Connect real
    # scraping/AI/layout implementations here; never mark an unimplemented
    # stage as successful.
    messages = {
        "fetch": "Connect the scraper module to collect articles for this date range.",
        "classify": "Connect state relevance and category classification.",
        "process": "Connect deduplication, validation, summarization and editorial cleanup.",
        "translate": "Connect Kannada, Malayalam, Tamil and Telugu translation.",
        "arrange": "Connect story ranking and template layout selection.",
        "generate": "Connect HTML-to-PDF rendering for each state edition.",
    }
    edition["stage_status"][stage] = "Not implemented"
    edition["logs"].append({
        "stage": stage,
        "status": "Not implemented",
        "message": messages[stage],
    })
    write_json(path, edition)
    flash(messages[stage], "info")
    return redirect(url_for("dashboard", start=start, end=end))

@app.route("/health")
def health():
    return {"status": "ok"}

@app.post("/reset-temporary")
def reset_temporary():
    for folder in (UPLOAD_DIR, OUTPUT_DIR):
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True, exist_ok=True)
    flash("Temporary uploads and generated outputs cleared. Edition JSON data was kept.", "success")
    return redirect(url_for("dashboard"))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
